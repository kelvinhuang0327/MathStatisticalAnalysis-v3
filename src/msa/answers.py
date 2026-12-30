"""API 回答的資料格式。欄位名稱也照 msa.wording 的用語。"""

from datetime import date, datetime

from pydantic import BaseModel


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


class ProposedGroups(BaseModel):
    title: str
    code: str | None  # 不屬於任何策略時是空的
    groups: int
    expected: float
    baseline: float
    structure_gain: float
    numbers: list[list[int]]


class NextPage(BaseModel):
    category: str
    source: str | None  # 空的代表還沒有產生
    period: int | None = None
    scheduled_at: datetime | None = None
    produced_at: datetime | None = None
    seen_until: int | None = None
    expired: bool = False
    proposals: list[ProposedGroups] = []


class CategoryStatus(BaseModel):
    category: str
    periods: int
    last: int | None
    last_date: date | None
    strategies: int
    scored: int
    missing: int


class BackfillStatus(BaseModel):
    """最近一次補算。還沒開始計算時 total 是空的。"""

    running: bool
    stopping: bool
    done: int
    total: int | None
    problems: list[str]
    error: str | None


class WorkStatus(BaseModel):
    title: str
    running: bool


class SystemStatus(BaseModel):
    version: str
    free_bytes: int
    database_bytes: int
    database_changed_at: datetime
    categories: list[CategoryStatus]
    work: list[WorkStatus]
    backfill: BackfillStatus
