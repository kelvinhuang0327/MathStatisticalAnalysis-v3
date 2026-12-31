"""本機網頁服務：API 與編譯好的畫面。這裡只讀資料庫；補算交給 msa.backfill。"""

import re
import shutil
import sqlite3
import stat
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from msa import CATEGORIES, __version__, details, places, upcoming
from msa.answers import (
    BackfillStatus,
    BackupStatus,
    CategoryOption,
    CategoryStatus,
    ConflictOption,
    ConflictStatus,
    CurvePoint,
    GroupCount,
    GroupLevel,
    GroupsOption,
    Health,
    IntakeStatus,
    LevelsPage,
    Measured,
    NextPage,
    Options,
    PeriodContent,
    PeriodRecord,
    ProposedGroups,
    ProposedStrategy,
    RankingPage,
    RecordsPage,
    RelatedStrategy,
    SegmentInfo,
    StrategyPage,
    SystemStatus,
    WindowOption,
    WindowResult,
    WorkStatus,
)
from msa.backfill import BackfillError, Runner, ahead, missing
from msa.groups import unpack
from msa.intake import MANUAL, Conflict, Found, Intake, IntakeError, Updated, check
from msa.naming import title
from msa.periods import following
from msa.places import DATABASE, WORK, work_states
from msa.ranking import RankingError, Row, Window, measure, rank
from msa.store import Store, StoreError

WINDOWS = {
    "750": Window.RECENT_750,
    "300": Window.RECENT_300,
    "50": Window.RECENT_50,
    "all": Window.FULL,
}
RECORDS_PER_PAGE = 20
TAIWAN = timezone(timedelta(hours=8))
PARALLEL_START = date(2026, 12, 31)
BACKUP_NAME = re.compile(r"msa-[0-9]{8}-[0-9]{6}\.db\.gz\Z")


def _backup_status(now: datetime) -> tuple[BackupStatus | None, bool]:
    """檔名的時間是台灣時間；讀取失敗不影響其餘狀態。"""
    try:
        folder = places.backup_folder()
        found = []
        for path in folder.iterdir():
            if not BACKUP_NAME.fullmatch(path.name):
                continue
            try:
                stamp = datetime.strptime(path.name, "msa-%Y%m%d-%H%M%S.db.gz").replace(
                    tzinfo=TAIWAN
                )
            except ValueError:
                continue
            info = path.stat()
            if stat.S_ISREG(info.st_mode):
                found.append((stamp, info.st_size))
        if not found:
            return None, False
        stamp, size = max(found)
        return BackupStatus(time=stamp, size=size, overdue=now - stamp > timedelta(days=2)), False
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True


def _measured(row: Row) -> Measured:
    return Measured.model_validate(row._asdict() | {"title": title(row.name)})


def _windows(store: Store, strategy: details.Strategy) -> Iterator[WindowResult]:
    for key, window in WINDOWS.items():
        try:
            ranking = rank(store, strategy.category, strategy.groups, window)
        except RankingError:
            continue  # 期次還不夠這個期間
        yield WindowResult(
            window=key,
            label=window,
            periods=len(ranking.periods),
            baseline=float(ranking.baseline),
            margin=ranking.margin,
            ranked=sum(row.rank is not None and row.same_as is None for row in ranking.rows),
            result=next(_measured(row) for row in ranking.rows if row.code == strategy.code),
        )


def _related(
    store: Store, strategy: details.Strategy, windows: Sequence[WindowResult]
) -> list[RelatedStrategy]:
    if not windows:
        return []
    window = WINDOWS[windows[0].window]
    return [
        RelatedStrategy(
            relation=relation,
            groups=other.groups,
            result=_measured(measure(store, other.code, window)),
        )
        for relation, other in details.related(store, strategy)
    ]


def _proposed(entry: upcoming.Entry) -> ProposedGroups:
    return ProposedGroups(
        title=entry.title,
        code=entry.code,
        groups=entry.groups,
        expected=entry.expected,
        baseline=entry.baseline,
        structure_gain=entry.structure_gain,
        numbers=[list(group) for group in entry.numbers],
        seconds=list(entry.seconds) if entry.seconds is not None else None,
        strategies=[
            ProposedStrategy(code=item.code, title=item.title, reason=item.reason)
            for item in entry.strategies
        ],
    )


def _category_status(store: Store, category: str) -> CategoryStatus:
    periods, last, day = store.db.execute(
        "SELECT count(*),max(period),max(date) FROM period WHERE category=?", (category,)
    ).fetchone()
    strategies, scored = store.db.execute(
        "SELECT count(DISTINCT v.id),count(c.period) FROM strategy s JOIN version v "
        "ON v.strategy=s.id LEFT JOIN score c ON c.version=v.id WHERE v.active=1 AND s.category=?",
        (category,),
    ).fetchone()
    fixed = ahead(store, category)
    return CategoryStatus(
        category=category, periods=periods, last=last, last_date=day,
        strategies=strategies, scored=scored, missing=missing(store, category),
        next_period=following(category, last, day)[0] if last else None,
        ahead=fixed.fixed if fixed else 0, waiting=fixed.waiting if fixed else 0,
    )  # fmt: skip


def _conflict_status(conflict: Conflict) -> ConflictStatus:
    contents = [(item.content, item.source) for item in conflict.options]
    if conflict.stored:
        contents.insert(0, (conflict.stored, "目前使用的"))
    options = []
    for (day, outcome), source in contents:
        numbers, second = unpack(outcome)
        options.append(
            ConflictOption(
                category=conflict.category, period=conflict.period, date=day,
                numbers=list(numbers), second=second, source=source,
            )
        )  # fmt: skip
    return ConflictStatus(
        category=conflict.category,
        period=conflict.period,
        fixed=conflict.fixed,
        options=options,
    )


def _intake_status(updated: Updated) -> IntakeStatus:
    return IntakeStatus(
        added=updated.added,
        gaps=updated.gaps,
        conflicts=[_conflict_status(conflict) for conflict in updated.conflicts],
        problems=list(updated.problems),
    )


def _pending_conflicts(incoming: Intake) -> tuple[Conflict, ...]:
    """讀跨程序保存的衝突。"""
    return incoming.pending_conflicts()


def _current_intake_status(incoming: Intake) -> IntakeStatus | None:
    pending = _pending_conflicts(incoming)
    latest = incoming.latest
    if latest is None and not pending:
        return None
    return _intake_status(
        Updated(
            added=latest.added if latest else {},
            conflicts=pending,
            gaps=latest.gaps if latest else {},
            problems=latest.problems if latest else (),
        )
    )


def _require_no_pending_conflicts(incoming: Intake) -> None:
    if _pending_conflicts(incoming):
        raise HTTPException(409, "有期次內容尚待處理。請先在系統狀態頁檢查並選擇。")


def _backfill_status(runner: Runner) -> BackfillStatus:
    progress = runner.progress
    return BackfillStatus(
        running=runner.running,
        stopping=runner.stopping,
        done=progress.done if progress else 0,
        total=progress.total if progress else None,
        problems=list(progress.problems) if progress else [],
        error=runner.error,
    )


def create_app(
    dist: Path,
    database: Path = DATABASE,
    source: upcoming.Source = lambda _: None,
    runner: Runner | None = None,
    intake: Intake | None = None,
) -> FastAPI:
    working = runner or Runner()
    incoming = intake if intake is not None else Intake(database=database)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        working.close()

    app = FastAPI(
        title="MSA",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    # 只接受本機網址，避免外部網頁借瀏覽器連進來。
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def guarded(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # 會改變狀態的請求要帶這個標頭。別的網站沒有辦法讓瀏覽器代送。
        if request.method not in ("GET", "HEAD") and request.headers.get("x-msa") != "1":
            return JSONResponse({"detail": "只接受本機畫面送出的要求"}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @contextmanager
    def reading() -> Iterator[Store]:
        """每次請求各自開啟，只讀不寫。"""
        if not database.is_file():
            raise HTTPException(404, "還沒有資料。先轉入舊系統的結果。")
        try:
            store = Store(database, read_only=True)
        except (StoreError, sqlite3.Error) as error:
            raise HTTPException(500, f"資料庫無法讀取：{error}") from error
        try:
            yield store
        finally:
            store.close()

    @app.get("/api/health")
    def health() -> Health:
        return Health(version=__version__, categories=list(CATEGORIES))

    @app.get("/api/options")
    def options() -> Options:
        with reading() as store:
            found = store.db.execute(
                "SELECT s.category,s.groups,count(*) FROM strategy s JOIN version v "
                "ON v.strategy=s.id WHERE v.active=1 GROUP BY 1,2 ORDER BY 1,2"
            ).fetchall()
        return Options(
            windows=[WindowOption(id=key, label=window) for key, window in WINDOWS.items()],
            categories=[
                CategoryOption(
                    category=category,
                    groups=[
                        GroupsOption(groups=groups, strategies=count)
                        for name, groups, count in found if name == category
                    ],
                )
                for category in CATEGORIES
            ],
        )  # fmt: skip

    @app.get("/api/ranking")
    def ranking(category: str, groups: int, window: str) -> RankingPage:
        if category not in CATEGORIES or window not in WINDOWS:
            raise HTTPException(404, "沒有這個類別或期間")
        with reading() as store:
            try:
                found = rank(store, category, groups, WINDOWS[window])
            except RankingError as error:
                raise HTTPException(409, str(error)) from error
        if not found.rows:
            raise HTTPException(404, f"{category} 沒有 {groups} 組的策略")
        return RankingPage(
            category=category,
            groups=groups,
            window=window,
            periods=len(found.periods),
            first=found.periods[0],
            last=found.periods[-1],
            baseline=float(found.baseline),
            margin=found.margin,
            fingerprint=found.fingerprint,
            beyond_luck=found.beyond_luck,
            rows=[_measured(row) for row in found.rows],
        )

    @app.get("/api/levels")
    def group_levels(category: str) -> LevelsPage:
        if category not in CATEGORIES:
            raise HTTPException(404, "沒有這個類別")
        with reading() as store:
            try:
                found = upcoming.levels(store, category)
            except RankingError as error:
                raise HTTPException(409, str(error)) from error
        return LevelsPage(
            category=found.category,
            periods=found.periods,
            levels=[
                GroupLevel(
                    groups=item.groups,
                    strategies=item.strategies,
                    baseline=item.baseline,
                    expected=item.expected,
                    structure_gain=item.structure_gain,
                    code=item.code,
                    title=item.title,
                    note=item.note,
                )
                for item in found.levels
            ],
        )

    @app.get("/api/strategies/{code}")
    def strategy(code: str) -> StrategyPage:
        with reading() as store:
            try:
                found = details.find(store, code)
            except details.DetailError as error:
                raise HTTPException(404, str(error)) from error
            windows = list(_windows(store, found))
            return StrategyPage(
                code=found.code,
                title=title(found.name),
                category=found.category,
                groups=found.groups,
                windows=windows,
                curve=[
                    CurvePoint.model_validate(point._asdict())
                    for point in details.curve(store, found)
                ],
                segments=[
                    SegmentInfo.model_validate(segment._asdict())
                    for segment in details.segments(store, found)
                ],
                related=_related(store, found, windows),
            )

    @app.get("/api/strategies/{code}/periods")
    def records(code: str, before: Annotated[int | None, Query()] = None) -> RecordsPage:
        with reading() as store:
            try:
                found = details.find(store, code)
            except details.DetailError as error:
                raise HTTPException(404, str(error)) from error
            rows = details.records(store, found, RECORDS_PER_PAGE + 1, before)
        return RecordsPage(
            records=[
                PeriodRecord.model_validate(
                    row._asdict() | {"groups": [group._asdict() for group in row.groups]}
                )
                for row in rows[:RECORDS_PER_PAGE]
            ],
            more=len(rows) > RECORDS_PER_PAGE,
        )

    @app.get("/api/next")
    def next_period(category: str, groups: Annotated[int | None, Query()] = None) -> NextPage:
        if category not in CATEGORIES:
            raise HTTPException(404, "沒有這個類別")
        with reading() as store:
            try:
                found = upcoming.plan(store, category, groups, source)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error
        return NextPage(
            category=found.category,
            source="資料庫" if found.fixed_at else None,
            period=found.period,
            closes_at=found.closes_at,
            fixed_at=found.fixed_at,
            seen_until=found.seen_until,
            expired=found.expired,
            groups=found.groups,
            sizes=[GroupCount(groups=s.groups, strategies=s.strategies) for s in found.sizes],
            skipped=found.skipped,
            proposals=[_proposed(item) for item in found.entries],
            legacy=[_proposed(item) for item in found.legacy],
            legacy_note=found.legacy_note,
        )

    @app.get("/api/status")
    def status() -> SystemStatus:
        with reading() as store:
            categories = [_category_status(store, category) for category in CATEGORIES]
        file = database.stat()
        now = datetime.now(TAIWAN)
        backup, backup_unavailable = _backup_status(now)
        return SystemStatus(
            version=__version__,
            free_bytes=shutil.disk_usage(database.parent).free,
            database_bytes=file.st_size,
            database_changed_at=datetime.fromtimestamp(file.st_mtime, UTC),
            backup=backup,
            backup_unavailable=backup_unavailable,
            parallel_day=(now.date() - PARALLEL_START).days + 1,
            categories=categories,
            work=[
                WorkStatus(title=WORK[purpose], running=running)
                for purpose, running in work_states().items()
            ],
            backfill=_backfill_status(working),
            intake=_current_intake_status(incoming),
        )

    @app.post("/api/backfill", status_code=202)
    def start_backfill() -> BackfillStatus:
        _require_no_pending_conflicts(incoming)
        try:
            working.start()
        except BackfillError as error:
            raise HTTPException(409, str(error)) from error
        return _backfill_status(working)

    @app.delete("/api/backfill", status_code=202)
    def stop_backfill() -> BackfillStatus:
        working.stop()
        return _backfill_status(working)

    def change(action: Callable[[], Updated]) -> IntakeStatus:
        """寫入期次時先停下補算，寫完再接著補。沒有寫成時，原本在補算的也要接著補。"""
        resume = working.running
        working.close()
        try:
            updated = action()
            resume = not _pending_conflicts(incoming)
        except (IntakeError, StoreError, places.PlaceError) as error:
            raise HTTPException(409, str(error)) from error
        finally:
            if resume:
                working.start()
        return _intake_status(updated)

    def checked(content: PeriodContent) -> Found:
        try:
            return check(
                content.category, content.period, content.date, content.numbers, content.second,
                MANUAL,
            )  # fmt: skip
        except IntakeError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/update")
    def update() -> IntakeStatus:
        _require_no_pending_conflicts(incoming)
        return change(incoming.update)

    @app.post("/api/periods")
    def enter(content: PeriodContent) -> IntakeStatus:
        _require_no_pending_conflicts(incoming)
        item = checked(content)
        return change(lambda: incoming.enter(item))

    @app.post("/api/choices")
    def choose(content: PeriodContent) -> IntakeStatus:
        item = checked(content)
        return change(lambda: incoming.choose(item.category, item.period, item.content))

    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
