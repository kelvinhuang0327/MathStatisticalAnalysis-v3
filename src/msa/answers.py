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


class GroupLevel(BaseModel):
    groups: int
    strategies: int
    baseline: float
    expected: float | None
    structure_gain: float | None
    code: str | None
    title: str | None
    note: str | None = None


class LevelsPage(BaseModel):
    category: str
    periods: int
    levels: list[GroupLevel]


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
    luck_chance: float | None
    distinct_groups: float | None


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
    beyond_luck: int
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
    about: str | None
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
    origin: str | None  # 事前固定或事後重算；挑選期是空的


class RecordsPage(BaseModel):
    records: list[PeriodRecord]
    more: bool


class GroupCount(BaseModel):
    groups: int
    strategies: int


class ProposedStrategy(BaseModel):
    code: str
    title: str
    reason: str | None = None


class ProposedGroups(BaseModel):
    title: str
    code: str | None  # 不屬於任何策略時是空的
    groups: int
    expected: float
    baseline: float
    structure_gain: float
    numbers: list[list[int]]
    seconds: list[int] | None = None  # P638 的第二區；其他類別是空的
    strategies: list[ProposedStrategy] = []


class NextPage(BaseModel):
    category: str
    source: str | None  # 空的代表還沒有固定
    period: int | None = None
    closes_at: datetime | None = None  # 截止時間（那一期日期的晚上 8 點）
    fixed_at: datetime | None = None  # 固定的時間
    seen_until: int | None = None  # 只用到第幾期以前的資料
    expired: bool = False
    groups: int | None = None
    sizes: list[GroupCount] = []
    skipped: dict[str, int] = {}
    proposals: list[ProposedGroups] = []


class DrawNumber(BaseModel):
    period: int
    date: str
    numbers: list[int]
    second: int | None = None


class HistoryPage(BaseModel):
    category: str
    records: list[DrawNumber]
    more: bool
    found: bool | None = None
    message: str | None = None


class ResultStrategy(BaseModel):
    code: str
    title: str
    groups: int


class PreviousResultPage(BaseModel):
    category: str
    period: int | None
    date: str | None
    numbers: list[int]
    second: int | None
    groups: int | None
    sizes: list[GroupCount]
    strategies: int
    successes: int
    rate: float | None
    expected: float | None
    fixed: int
    missing: int
    missing_reasons: dict[str, int]
    winners: list[ResultStrategy]
    message: str | None


class CategoryStatus(BaseModel):
    category: str
    periods: int
    last: int | None
    last_date: date | None
    strategies: int
    scored: int
    missing: int
    next_period: int | None  # 手動輸入時預填的期號
    ahead: int  # 下一期已經事前固定的策略
    waiting: int  # 現在還來得及固定、還沒固定的策略


class BackfillStatus(BaseModel):
    """最近一次補算。還沒開始計算時 total 是空的。"""

    running: bool
    stopping: bool
    done: int
    total: int | None
    problems: list[str]
    error: str | None


class PeriodContent(BaseModel):
    """一期的內容，也是手動輸入與選擇時送來的格式。"""

    category: str
    period: int
    date: str
    numbers: list[int]
    second: int | None = None


class ConflictOption(PeriodContent):
    source: str


class ConflictStatus(BaseModel):
    category: str
    period: int
    fixed: bool  # 挑選期的資料不能改
    options: list[ConflictOption]


class IntakeStatus(BaseModel):
    """最近一次更新的結果。"""

    added: dict[str, int]
    gaps: dict[str, int]  # 缺少的期號，後面的先不加入
    conflicts: list[ConflictStatus]
    problems: list[str]


class WorkStatus(BaseModel):
    title: str
    running: bool


class BackupStatus(BaseModel):
    time: datetime
    size: int
    overdue: bool
    count: int
    oldest: datetime


class NightlyStatus(BaseModel):
    """上次自動更新。"""

    result: str
    at: datetime | None
    reason: str
    overdue: bool  # 超過 26 小時沒有更新
    copy_result: str = "沒有另存"
    copy_result_at: datetime | None = None
    copy_last_success_at: datetime | None = None
    copy_overdue: bool = False


class TrackingStatus(BaseModel):
    """切換後的追蹤。還沒有成績時三個比率是空的。"""

    category: str
    periods: int
    fixed: int  # 其中有事前固定成績的期數
    rate: float | None
    expected: float | None
    difference: float | None


class SystemStatus(BaseModel):
    version: str
    free_bytes: int
    database_bytes: int
    database_changed_at: datetime
    backup: BackupStatus | None
    backup_unavailable: bool
    parallel_day: int
    nightly: NightlyStatus
    tracking: list[TrackingStatus]
    categories: list[CategoryStatus]
    work: list[WorkStatus]
    backfill: BackfillStatus
    intake: IntakeStatus | None
