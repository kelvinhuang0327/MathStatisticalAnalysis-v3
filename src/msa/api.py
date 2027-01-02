"""本機網頁服務：API 與編譯好的畫面。這裡只讀資料庫；補算交給 msa.backfill。"""

import re
import shutil
import sqlite3
import stat
import threading
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, cast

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
    DrawNumber,
    GroupCount,
    GroupLevel,
    GroupsOption,
    Health,
    HistoryPage,
    IntakeStatus,
    LevelsPage,
    Measured,
    NextPage,
    NightlyStatus,
    Options,
    PeriodContent,
    PeriodRecord,
    PreviousResultPage,
    ProposedGroups,
    ProposedStrategy,
    RankingPage,
    RecordsPage,
    RelatedStrategy,
    ResultStrategy,
    SegmentInfo,
    StrategyPage,
    SystemStatus,
    TrackingStatus,
    WindowOption,
    WindowResult,
    WorkStatus,
)
from msa.backfill import BackfillError, Runner, ahead, missing
from msa.chance import OUTCOMES
from msa.groups import unpack
from msa.intake import MANUAL, Conflict, Found, Intake, IntakeError, Updated, check
from msa.naming import about, title
from msa.notify import NIGHTLY_REASONS as NIGHTLY_REASONS
from msa.notify import nightly_reason
from msa.periods import Phase, following
from msa.places import DATABASE, WORK, work_states
from msa.ranking import Ranking, RankingError, Row, Window, measure, rank
from msa.store import FIXED_AHEAD, Store, StoreError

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
NIGHTLY_MARK = re.compile(r"^== ([0-9-]{10} [0-9:]{8}) (?:開始|結束代碼 ([0-9]+))$", re.MULTILINE)
NIGHTLY_TAIL = 64 * 1024
NIGHTLY_COPY_TAIL = 16 * 1024 * 1024
NIGHTLY_COPY_CHUNK = 1024 * 1024
NIGHTLY_OVERDUE = timedelta(hours=26)
NIGHTLY_COPY_OVERDUE = timedelta(hours=48)


class _DatabaseCache:
    """用獨立連線偵測其他連線的提交；只保留有限數量的資料庫結果。"""

    def __init__(self, path: Path, limit: int = 64) -> None:
        self.path = path
        self.limit = limit
        self.lock = threading.RLock()
        self.connection: sqlite3.Connection | None = None
        self.identity: tuple[int, int] | None = None
        self.version: int | None = None
        self.items: OrderedDict[tuple[object, ...], object] = OrderedDict()

    def close(self) -> None:
        with self.lock:
            if self.connection is not None:
                self.connection.close()
            self.connection = None
            self.identity = None
            self.version = None
            self.items.clear()

    def _refresh(self) -> tuple[tuple[int, int], int]:
        info = self.path.stat()
        identity = (info.st_dev, info.st_ino)
        if self.connection is None or identity != self.identity:
            self.close()
            self.connection = sqlite3.connect(
                f"{self.path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False
            )
            self.identity = identity
        (version,) = self.connection.execute("PRAGMA data_version").fetchone()
        if version != self.version:
            self.items.clear()
            self.version = version
        return identity, version

    def get[T](self, key: tuple[object, ...], calculate: Callable[[], T]) -> T:
        with self.lock:
            before = self._refresh()
            if key in self.items:
                self.items.move_to_end(key)
                return cast(T, self.items[key])
            value = calculate()
            # 計算期間如果有其他連線提交，不要把舊結果放進新版快取。
            if self._refresh() == before:
                self.items[key] = value
                self.items.move_to_end(key)
                if len(self.items) > self.limit:
                    self.items.popitem(last=False)
            return value


def _backup_status(now: datetime) -> tuple[BackupStatus | None, bool]:
    """檔名的時間是台灣時間；讀取失敗不影響其餘狀態。"""
    try:
        folder = places.backup_folder()
        for _ in range(3):
            found, vanished = [], False
            for path in folder.iterdir():
                if not BACKUP_NAME.fullmatch(path.name):
                    continue
                try:
                    stamp = datetime.strptime(path.name, "msa-%Y%m%d-%H%M%S.db.gz").replace(
                        tzinfo=TAIWAN
                    )
                    info = path.stat()
                except ValueError:
                    continue
                except FileNotFoundError:
                    vanished = True  # 新的備份剛放好、舊的剛刪掉，重新列一次
                    continue
                if stat.S_ISREG(info.st_mode):
                    found.append((stamp, info.st_size))
            if not vanished:
                break
        if not found:
            return None, vanished
        stamp, size = max(found)
        return BackupStatus(
            time=stamp,
            size=size,
            overdue=now - stamp > timedelta(days=2),
            count=len(found),
            oldest=min(found)[0],
        ), False
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True


def _nightly_status(log: Path | None, now: datetime) -> NightlyStatus:
    """自動更新沿用原本檔尾判讀；另存狀態只分析有限範圍內的完整更新。"""
    none = NightlyStatus(result="沒有紀錄", at=None, reason="還沒有自動更新的紀錄。", overdue=False)
    if log is None:
        return none
    try:
        with log.open("rb") as file:
            end = file.seek(0, 2)
            start = max(0, end - NIGHTLY_COPY_TAIL)
            cursor = end
            chunks: list[bytes] = []
            while cursor > start:
                previous = cursor
                cursor = max(start, previous - NIGHTLY_COPY_CHUNK)
                file.seek(cursor)
                chunks.insert(0, file.read(previous - cursor))
                if cursor == start:
                    break
                raw = b"".join(chunks)
                if _nightly_completed_count(raw.decode("utf-8", errors="replace")) >= 6:
                    break
            raw = b"".join(chunks)
    except FileNotFoundError:
        return none
    except OSError:
        return none.model_copy(update={"result": "無法讀取", "reason": "讀不到自動更新的紀錄。"})
    text = raw[-NIGHTLY_TAIL:].decode("utf-8", errors="replace")
    last, output, begin = None, "", 0
    for last in NIGHTLY_MARK.finditer(text):
        if last[2] is None:
            begin = last.end()
        else:
            output = text[begin : last.start()]
    if last is None:
        return none
    at = datetime.strptime(last[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TAIWAN)
    if last[2] is None:
        result, reason = "沒有跑完", "只有開始、沒有結束：可能還在更新，或中途被中斷。"
    elif last[2] == "0":
        result, reason = "成功", "更新、計算與備份都完成了。"
    else:
        result, reason = "失敗", nightly_reason(output, int(last[2]))
    copy_result, copy_result_at, copy_last_success_at, copy_overdue = _nightly_copy_status(
        raw.decode("utf-8", errors="replace"), now
    )
    return NightlyStatus(
        result=result,
        at=at,
        reason=reason,
        overdue=now - at > NIGHTLY_OVERDUE,
        copy_result=copy_result,
        copy_result_at=copy_result_at,
        copy_last_success_at=copy_last_success_at,
        copy_overdue=copy_overdue,
    )


def _nightly_completed_count(text: str) -> int:
    """計算有限範圍內完整的開始與結束紀錄。"""
    started = False
    completed = 0
    for mark in NIGHTLY_MARK.finditer(text):
        if mark[2] is None:
            started = True
        elif started:
            completed += 1
            started = False
    return completed


def _nightly_copy_status(
    text: str, now: datetime
) -> tuple[str, datetime | None, datetime | None, bool]:
    """找最近六次已結束更新中的另存結果，不回傳任何紀錄內容。"""
    runs: list[tuple[datetime, str]] = []
    started: int | None = None
    for mark in NIGHTLY_MARK.finditer(text):
        if mark[2] is None:
            started = mark.end()
        elif started is not None:
            at = datetime.strptime(mark[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TAIWAN)
            runs.append((at, text[started : mark.start()]))
            started = None

    events: list[tuple[str, datetime, bool]] = []
    for at, output in runs[-6:]:
        if "清理舊的另存備份失敗：" in output:
            events.append(("已另存並核對，但舊的另存沒有清掉", at, True))
        elif "另存失敗：" in output:
            events.append(("另存失敗", at, False))
        elif "已另存一份並核對內容。" in output:
            events.append(("已另存並核對", at, True))

    if not events:
        return "沒有另存", None, None, False

    result, result_at, _ = events[-1]
    last_success_at = next((at for _, at, success in reversed(events) if success), None)
    overdue = last_success_at is not None and now - last_success_at > NIGHTLY_COPY_OVERDUE
    return result, result_at, last_success_at, overdue


def _tracking(store: Store, category: str) -> TrackingStatus:
    """只看切換後的期次。先算每個啟用策略自己的比率，再取平均。"""
    after = (category, Phase.AFTER)
    active = (
        "FROM period p CROSS JOIN strategy s ON s.category=p.category "
        "JOIN version v ON v.strategy=s.id AND v.active=1 "
    )
    where = "WHERE p.category=? AND p.phase=?"
    (periods,) = store.db.execute(f"SELECT count(*) FROM period p {where}", after).fetchone()
    (fixed,) = store.db.execute(
        f"SELECT count(DISTINCT p.period) {active}"
        f"JOIN result r ON r.version=v.id AND r.period=p.period {where} AND {FIXED_AHEAD}",
        after,
    ).fetchone()
    rate, ways = store.db.execute(
        "SELECT avg(rate),avg(ways) FROM (SELECT avg(c.success) AS rate,avg(c.ways) AS ways "
        f"{active}JOIN score c ON c.version=v.id AND c.period=p.period {where} GROUP BY v.id)",
        after,
    ).fetchone()
    expected = None if ways is None else ways / OUTCOMES[category]
    return TrackingStatus(
        category=category, periods=periods, fixed=fixed, rate=rate, expected=expected,
        difference=None if expected is None else rate - expected,
    )  # fmt: skip


def _measured(category: str, row: Row) -> Measured:
    return Measured.model_validate(row._asdict() | {"title": title(category, row.name)})


def _windows(
    store: Store,
    strategy: details.Strategy,
    ranking_of: Callable[[Store, str, int, Window], Ranking] = rank,
) -> Iterator[WindowResult]:
    for key, window in WINDOWS.items():
        try:
            ranking = ranking_of(store, strategy.category, strategy.groups, window)
        except RankingError:
            continue  # 期次還不夠這個期間
        row = next(row for row in ranking.rows if row.code == strategy.code)
        yield WindowResult(
            window=key,
            label=window,
            periods=len(ranking.periods),
            baseline=float(ranking.baseline),
            margin=ranking.margin,
            ranked=sum(row.rank is not None and row.same_as is None for row in ranking.rows),
            result=_measured(strategy.category, row),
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
            result=_measured(strategy.category, measure(store, other.code, window)),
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


def _category_counts(
    store: Store, category: str
) -> tuple[int, int | None, str | None, int, int, int]:
    periods, last, day = store.db.execute(
        "SELECT count(*),max(period),max(date) FROM period WHERE category=?", (category,)
    ).fetchone()
    strategies, scored = store.db.execute(
        "SELECT count(*),coalesce(sum((SELECT count(*) FROM score c WHERE c.version=v.id)),0) "
        "FROM strategy s JOIN version v ON v.strategy=s.id WHERE v.active=1 AND s.category=?",
        (category,),
    ).fetchone()
    return periods, last, day, strategies, scored, missing(store, category)


def _category_status(
    store: Store, category: str, counts: tuple[int, int | None, str | None, int, int, int]
) -> CategoryStatus:
    periods, last, day, strategies, scored, absent = counts
    fixed = ahead(store, category)
    return CategoryStatus(
        category=category, periods=periods, last=last, last_date=day,
        strategies=strategies, scored=scored, missing=absent,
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
    runner: Runner | None = None,
    intake: Intake | None = None,
    log: Path | None = None,
) -> FastAPI:
    working = runner or Runner()
    incoming = intake if intake is not None else Intake(database=database)
    cache = _DatabaseCache(database)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        working.close()
        cache.close()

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
            raise HTTPException(404, "還沒有資料。請先從備份還原。")
        try:
            store = Store(database, read_only=True)
        except (StoreError, sqlite3.Error) as error:
            raise HTTPException(500, f"資料庫無法讀取：{error}") from error
        try:
            yield store
        finally:
            store.close()

    def ranking_of(store: Store, category: str, groups: int, window: Window) -> Ranking:
        return cache.get(
            ("rank", category, groups, window), lambda: rank(store, category, groups, window)
        )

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
                found = ranking_of(store, category, groups, WINDOWS[window])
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
            rows=[_measured(category, row) for row in found.rows],
        )

    @app.get("/api/levels")
    def group_levels(category: str) -> LevelsPage:
        if category not in CATEGORIES:
            raise HTTPException(404, "沒有這個類別")
        with reading() as store:
            try:
                found = cache.get(("levels", category), lambda: upcoming.levels(store, category))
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

            def calculate() -> StrategyPage:
                try:
                    found = details.find(store, code)
                except details.DetailError as error:
                    raise HTTPException(404, str(error)) from error
                windows = list(_windows(store, found, ranking_of))
                return StrategyPage(
                    code=found.code,
                    title=title(found.category, found.name),
                    about=about(found.category, found.name),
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

            return cache.get(("strategy", code), calculate)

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
                found = upcoming.plan(store, category, groups)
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
        )

    @app.get("/api/previous-result")
    def previous_result(
        category: str,
        groups: Annotated[int | None, Query(gt=0)] = None,
        period: Annotated[int | None, Query(gt=0)] = None,
    ) -> PreviousResultPage:
        if category not in CATEGORIES:
            raise HTTPException(404, "沒有這個類別")
        with reading() as store:
            try:
                found = upcoming.previous_result(store, category, groups, period=period)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
        return PreviousResultPage(
            category=found.category,
            period=found.period,
            date=found.date,
            numbers=list(found.numbers),
            second=found.second,
            groups=found.groups,
            sizes=[
                GroupCount(groups=size.groups, strategies=size.strategies) for size in found.sizes
            ],
            strategies=found.strategies,
            successes=found.successes,
            rate=found.rate,
            expected=found.expected,
            fixed=found.fixed,
            missing=found.missing,
            missing_reasons=found.missing_reasons,
            winners=[
                ResultStrategy(code=item.code, title=item.title, groups=item.groups)
                for item in found.winners
            ],
            message=found.message,
        )

    @app.get("/api/history")
    def history(
        category: str,
        before: Annotated[int | None, Query(gt=0)] = None,
        period: Annotated[int | None, Query(gt=0)] = None,
    ) -> HistoryPage:
        if category not in CATEGORIES:
            raise HTTPException(404, "沒有這個類別")
        with reading() as store:
            found = upcoming.history(store, category, before=before, period=period)
        return HistoryPage(
            category=found.category,
            records=[
                DrawNumber(
                    period=item.period,
                    date=item.date,
                    numbers=list(item.numbers),
                    second=item.second,
                )
                for item in found.records
            ],
            more=found.more,
            found=found.found,
            message=found.message,
        )

    def _current_intake() -> IntakeStatus | None:
        latest, pending = incoming.latest, incoming.pending()
        if latest is None and not pending:
            return None
        base = latest or Updated({}, (), {}, ())
        return _intake_status(base._replace(conflicts=pending))

    @app.get("/api/status")
    def status() -> SystemStatus:
        with reading() as store:
            categories = [
                _category_status(
                    store,
                    category,
                    cache.get(
                        ("counts", category),
                        lambda category=category: _category_counts(store, category),
                    ),
                )
                for category in CATEGORIES
            ]
            tracking = [
                cache.get(
                    ("tracking", category), lambda category=category: _tracking(store, category)
                )
                for category in CATEGORIES
            ]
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
            nightly=_nightly_status(log, now),
            tracking=tracking,
            categories=categories,
            work=[
                WorkStatus(title=WORK[purpose], running=running)
                for purpose, running in work_states().items()
            ],
            backfill=_backfill_status(working),
            intake=_current_intake(),
        )

    @app.post("/api/backfill", status_code=202)
    def start_backfill() -> BackfillStatus:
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
            resume = True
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
        return change(incoming.update)

    @app.post("/api/periods")
    def enter(content: PeriodContent) -> IntakeStatus:
        item = checked(content)
        return change(lambda: incoming.enter(item))

    @app.post("/api/choices")
    def choose(content: PeriodContent) -> IntakeStatus:
        item = checked(content)
        return change(lambda: incoming.choose(item.category, item.period, item.content))

    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
