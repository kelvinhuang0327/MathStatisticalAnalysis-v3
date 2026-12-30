"""本機網頁服務：API 與編譯好的畫面。這裡只讀資料庫，不計算成績。"""

import sqlite3
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from msa import CATEGORIES, __version__, details
from msa.naming import title
from msa.places import DATABASE
from msa.ranking import RankingError, Row, Window, measure, rank
from msa.store import Store, StoreError

WINDOWS = {
    "750": Window.RECENT_750,
    "300": Window.RECENT_300,
    "50": Window.RECENT_50,
    "all": Window.FULL,
}
RECORDS_PER_PAGE = 20


class Health(BaseModel):
    version: str
    categories: list[str]


class WindowOption(BaseModel):
    id: str
    label: str


class GroupsOption(BaseModel):
    groups: int
    strategies: int


class CategoryOption(BaseModel):
    category: str
    groups: list[GroupsOption]


class Options(BaseModel):
    windows: list[WindowOption]
    categories: list[CategoryOption]


class Measured(BaseModel):
    """達標率、基準與增益都是 0 到 1 的比例。沒有成績時是空的。"""

    code: str
    title: str
    rank: int | None
    reason: str | None
    evaluated: int
    missing: int
    successes: int | None
    rate: float | None
    difference: float | None
    expected: float | None
    structure_gain: float | None
    prediction_gain: float | None
    same_as: str | None


class RankingPage(BaseModel):
    category: str
    groups: int
    window: str
    periods: int
    first: int
    last: int
    baseline: float
    margin: float
    fingerprint: str
    rows: list[Measured]


class WindowResult(BaseModel):
    window: str
    label: str
    periods: int
    baseline: float
    margin: float
    ranked: int  # 這張排行有幾種不同的組合有名次
    result: Measured


class CurvePoint(BaseModel):
    period: int
    evaluated: int
    rate: float
    baseline: float


class SegmentInfo(BaseModel):
    phase: str
    first: int
    last: int | None
    note: str


class RelatedStrategy(BaseModel):
    relation: str
    groups: int
    result: Measured


class StrategyPage(BaseModel):
    code: str
    title: str
    category: str
    groups: int
    windows: list[WindowResult]
    curve: list[CurvePoint]
    segments: list[SegmentInfo]
    related: list[RelatedStrategy]


class PlayedGroup(BaseModel):
    numbers: list[int]
    second: int | None
    hits: int
    second_hit: bool
    success: bool


class PeriodRecord(BaseModel):
    period: int
    date: str
    numbers: list[int]
    second: int | None
    state: str
    success: bool | None
    groups: list[PlayedGroup]


class RecordsPage(BaseModel):
    records: list[PeriodRecord]
    more: bool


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


def create_app(dist: Path, database: Path = DATABASE) -> FastAPI:
    app = FastAPI(
        title="MSA",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    # 只接受本機網址，避免外部網頁借瀏覽器連進來。
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def always_fresh(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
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
            rows=[_measured(row) for row in found.rows],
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

    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
