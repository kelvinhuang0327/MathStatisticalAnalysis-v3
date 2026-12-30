"""單一策略的詳情：累積走勢、各段期數的狀態、相關策略、逐期紀錄。成績的算法都在 msa.ranking。"""

from fractions import Fraction
from itertools import accumulate
from typing import NamedTuple

import numpy as np

from msa.chance import random_chance
from msa.groups import unpack
from msa.naming import method
from msa.periods import BOUNDARIES, SEALED, Phase
from msa.rules import mark
from msa.store import State, Store, decode

CURVE_POINTS = 120
CURVE_SKIPS = 50
"""累積走勢不畫最前面 50 期。期數太少時，達標率會大幅跳動，沒有參考價值。"""


class DetailError(Exception):
    """沒有這個策略。"""


class Strategy(NamedTuple):
    code: str
    category: str
    name: str
    groups: int
    version: int
    parent: int | None


class Point(NamedTuple):
    period: int
    evaluated: int  # 到這一期為止，有成績的期數
    rate: Fraction
    baseline: Fraction


class Segment(NamedTuple):
    phase: Phase
    first: int
    last: int | None
    note: str


class Group(NamedTuple):
    numbers: tuple[int, ...]
    second: int | None
    hits: int
    second_hit: bool
    success: bool


class Record(NamedTuple):
    period: int
    date: str
    numbers: tuple[int, ...]
    second: int | None
    state: State
    success: bool | None
    groups: tuple[Group, ...]
    recomputed: bool  # 事後重算：實際結果出來之後才算的。挑選期全部都是，不另外標


_ACTIVE = (
    "SELECT s.code,s.category,s.name,s.groups,v.id,v.parent "
    "FROM strategy s JOIN version v ON v.strategy=s.id WHERE v.active=1"
)


def find(store: Store, code: str) -> Strategy:
    found = store.db.execute(f"{_ACTIVE} AND s.code=?", (code,)).fetchone()
    if not found:
        raise DetailError(f"沒有策略 {code}")
    return Strategy(*found)


def curve(store: Store, strategy: Strategy) -> list[Point]:
    """挑選期內，每多一期之後的累積達標率與基準。只算有成績的期數。"""
    rows = store.db.execute(
        "SELECT c.period,c.rule,c.success FROM score c JOIN period p "
        "ON p.category=? AND p.period=c.period WHERE c.version=? AND p.phase=? ORDER BY c.period",
        (strategy.category, strategy.version, Phase.SELECTION),
    ).fetchall()
    if len(rows) <= CURVE_SKIPS:
        return []
    chances = {rule: random_chance(rule, strategy.groups) for rule in {row[1] for row in rows}}
    successes = list(accumulate(row[2] for row in rows))
    expected = list(accumulate(chances[row[1]] for row in rows))
    last = len(rows) - 1
    steps = min(CURVE_POINTS, len(rows) - CURVE_SKIPS)
    picks = sorted(
        {last - round(i * (last - CURVE_SKIPS + 1) / max(steps - 1, 1)) for i in range(steps)}
    )
    return [
        Point(rows[i][0], i + 1, Fraction(successes[i], i + 1), expected[i] / (i + 1))
        for i in picks
    ]


def segments(store: Store, strategy: Strategy) -> list[Segment]:
    bounds = BOUNDARIES[strategy.category]
    after = _states(store, strategy, Phase.AFTER)
    recent = "還沒有結果"
    if after:
        (reached,) = store.db.execute(
            "SELECT coalesce(sum(c.success),0) FROM score c JOIN period p "
            "ON p.category=? AND p.period=c.period WHERE c.version=? AND p.phase=?",
            (strategy.category, strategy.version, Phase.AFTER),
        ).fetchone()
        recent = f"事後重算：{_counts(after)}，其中達標 {reached:,} 期。不列入排行"
    selection = _counts(_states(store, strategy, Phase.SELECTION)) or "還沒有結果"
    return [
        Segment(Phase.SELECTION, bounds.first, bounds.selection_end, selection),
        Segment(Phase.HOLDOUT, bounds.selection_end + 1, bounds.holdout_end, "封存中，不顯示成績"),
        Segment(Phase.GAP, bounds.holdout_end + 1, bounds.gap_end, "不計算成績"),
        Segment(Phase.AFTER, bounds.gap_end + 1, None, recent),
    ]


def _states(store: Store, strategy: Strategy, phase: Phase) -> dict[str, int]:
    if phase in SEALED:
        raise DetailError(f"{phase}不讀取成績")
    return dict(
        store.db.execute(
            "SELECT r.state,count(*) FROM result r JOIN period p "
            "ON p.category=? AND p.period=r.period WHERE r.version=? AND p.phase=? "
            "GROUP BY r.state",
            (strategy.category, strategy.version, phase),
        ).fetchall()
    )


def _counts(states: dict[str, int]) -> str:
    return "、".join(f"{state} {states[state]:,} 期" for state in State if state in states)


def related(store: Store, strategy: Strategy) -> list[tuple[str, Strategy]]:
    """（關係、策略）：同一個方法的不同組數，以及只有號碼分組方式不同的版本。"""
    same = method(strategy.name)
    found: list[tuple[str, Strategy]] = []
    for row in store.db.execute(
        f"{_ACTIVE} AND s.category=? AND s.code<>? ORDER BY s.groups,s.code",
        (strategy.category, strategy.code),
    ):
        other = Strategy(*row)
        if other.version == strategy.parent:
            found.append(("原始版", other))
        elif other.parent == strategy.version:
            found.append(("結構版", other))
        elif other.groups != strategy.groups and method(other.name) == same:
            found.append(("不同組數", other))
    return found


def records(
    store: Store, strategy: Strategy, limit: int, before: int | None = None
) -> list[Record]:
    """逐期紀錄，由新到舊。保留期與空窗期不讀取。"""
    sealed = ",".join(f"'{phase}'" for phase in sorted(SEALED))
    rows = store.db.execute(
        "SELECT p.period,p.date,p.rule,p.outcome,r.state,r.groups,p.phase "
        "FROM result r JOIN period p "
        f"ON p.category=? AND p.period=r.period WHERE r.version=? AND p.phase NOT IN ({sealed}) "
        "AND (? IS NULL OR p.period<?) ORDER BY p.period DESC LIMIT ?",
        (strategy.category, strategy.version, before, before, limit),
    ).fetchall()
    return [_record(strategy, *row) for row in rows]


def _record(
    strategy: Strategy,
    period: int,
    date: str,
    rule: str,
    outcome: int,
    state: str,
    played: bytes,
    phase: str,
) -> Record:
    numbers, second = unpack(outcome)
    recomputed = phase == Phase.AFTER
    if state != State.COMPLETE:
        return Record(period, date, numbers, second, State(state), None, (), recomputed)
    groups = decode([played], strategy.groups)
    marks = mark(rule, groups, np.array([outcome], dtype=np.uint64))
    shown = tuple(
        Group(*unpack(group), hits, second_hit, success)
        for group, hits, second_hit, success in zip(
            groups[0].tolist(), marks.hits[0].tolist(), marks.second_hit[0].tolist(),
            marks.success[0].tolist(), strict=True,
        )
    )  # fmt: skip
    won = any(group.success for group in shown)
    return Record(period, date, numbers, second, State.COMPLETE, won, shown, recomputed)
