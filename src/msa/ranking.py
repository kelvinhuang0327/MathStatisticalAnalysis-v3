"""唯一的排行函式。所有畫面都用這裡的結果，不另外計算。

- 期數由系統指定：同一張排行的每個策略，都用完全相同的一份期號清單。
- 組數是策略身分的一部分：一次只排一種組數。
- 缺任何一期就不給名次，並說明原因；不縮小分母，也不把缺的當成未達標。
- 參數用到未來資料的策略保留成績，但不給名次，也不影響其他策略的名次。
- 只用挑選期，不讀之後的期次。
"""

import hashlib
import math
from collections import Counter
from collections.abc import Iterable, Sequence
from enum import StrEnum
from fractions import Fraction
from typing import NamedTuple

from msa.chance import OUTCOMES, luck_chance, random_chance
from msa.periods import Phase
from msa.store import State, Store
from msa.strategies.lookahead import no_rank_reason


class Window(StrEnum):
    RECENT_750 = "近 750 期"
    RECENT_300 = "近 300 期"
    RECENT_50 = "近 50 期"
    FULL = "全期"


SIZES = {Window.RECENT_750: 750, Window.RECENT_300: 300, Window.RECENT_50: 50}
FULL_SKIPS = 150
"""「全期」不含最前面 150 期。多數策略要先累積歷史，從第 1 期算起就沒有策略是完整的。

依舊正式庫的實際分布決定：略過 150 期時，B649 有 119 個策略完整、P638 73 個、T539 93 個；
再往後略過，也只多出幾個。
"""
BEYOND_LUCK_THRESHOLD = 0.05
"""修正後的機率低於這個數字，才標示「超過運氣範圍」。"""


class RankingError(Exception):
    """排行的前提不成立，整張不輸出。"""


class Row(NamedTuple):
    code: str
    name: str
    rank: int | None
    reason: str | None  # 沒有名次的原因
    evaluated: int
    missing: int
    successes: int | None = None
    rate: Fraction | None = None
    difference: Fraction | None = None  # 達標率 − 基準
    expected: Fraction | None = None  # 這些組合自己的精確期望達標率
    structure_gain: Fraction | None = None  # 精確期望 − 基準
    prediction_gain: Fraction | None = None  # 達標率 − 精確期望
    same_as: str | None = None  # 每一期的組合都和這個策略相同
    luck_chance: float | None = None  # 修正後的運氣機率：1 − (1 − p)^m
    distinct_groups: Fraction | None = None  # 有組合資料的期次中，每期不同組合數的平均


class Ranking(NamedTuple):
    category: str
    groups: int
    window: Window
    periods: tuple[int, ...]
    fingerprint: str  # 期號清單與實際結果的指紋；相同才可以互相比較
    baseline: Fraction
    margin: float
    rows: tuple[Row, ...]
    beyond_luck: int = 0  # 超過運氣範圍的策略數（組合互不相同）


def margin(rate: Fraction, periods: int) -> float:
    """純粹因為運氣，達標率大約會上下浮動多少（95% 的情況）。"""
    return 1.96 * math.sqrt(rate * (1 - rate) / periods)


def _adjust_luck(chance: float, count: int) -> float:
    """同時比較 count 個不同策略時，至少一個純靠運氣達到這個成績的機率：1 − (1 − p)^m。"""
    if chance <= 0.0:
        return 0.0
    if chance >= 1.0:
        return 1.0
    return min(1.0, max(0.0, -math.expm1(count * math.log1p(-chance))))


def periods_of(store: Store, category: str, window: Window) -> list[tuple[int, str, str]]:
    """這個期間的（期號、規則、指紋），由舊到新。"""
    rows = store.db.execute(
        "SELECT period,rule,fingerprint FROM period WHERE category=? AND phase=? ORDER BY period",
        (category, Phase.SELECTION),
    ).fetchall()
    size = SIZES.get(window, len(rows) - FULL_SKIPS)
    if not 0 < size <= len(rows):
        raise RankingError(f"{category} 的挑選期只有 {len(rows)} 期，不足以計算「{window}」")
    return rows[-size:]


def baseline_of(rules: Iterable[str], groups: int) -> Fraction:
    """隨機選同樣組數時的達標率。期間內規則改變時，依各規則的期數平均。"""
    times = Counter(rules)
    total = sum((random_chance(rule, groups) * count for rule, count in times.items()), Fraction())
    return total / times.total()


def rank(store: Store, category: str, groups: int, window: Window) -> Ranking:
    chosen = periods_of(store, category, window)
    numbers = tuple(period for period, _, _ in chosen)
    baseline = baseline_of((rule for _, rule, _ in chosen), groups)

    complete: list[tuple[Row, str, list[int]]] = []
    unranked: list[Row] = []
    strategies = store.db.execute(
        "SELECT s.code,s.name,v.id FROM strategy s JOIN version v ON v.strategy=s.id "
        "WHERE v.active=1 AND s.category=? AND s.groups=? ORDER BY s.code",
        (category, groups),
    ).fetchall()
    for code, name, version in strategies:
        row, played, ways = _summarize(store, category, code, name, version, numbers, baseline)
        if played is None or ways is None:
            unranked.append(row)
        else:
            complete.append((row, played, ways))
    ranked, beyond_luck = _assign_ranks(complete, category)
    for row in ranked:
        if row.evaluated != len(chosen):
            raise RankingError(f"{row.code} 的評估期數和期號清單不同，整張排行不輸出")
    # 期次的指紋是一期接一期算的，所以最後一期的指紋已包含整份清單的內容。
    fingerprint = hashlib.sha256(f"{numbers[0]}|{chosen[-1][2]}".encode())
    return Ranking(
        category, groups, window, numbers, fingerprint.hexdigest(), baseline,
        margin(baseline, len(chosen)),
        (*ranked, *unranked),
        beyond_luck,
    )  # fmt: skip


def measure(store: Store, code: str, window: Window) -> Row:
    """單一策略在這個期間的成績，不排名次。不同組數的策略只能這樣各自和基準比。"""
    found = store.db.execute(
        "SELECT s.category,s.name,s.groups,v.id FROM strategy s JOIN version v ON v.strategy=s.id "
        "WHERE v.active=1 AND s.code=?",
        (code,),
    ).fetchone()
    if not found:
        raise RankingError(f"沒有策略 {code}")
    category, name, groups, version = found
    chosen = periods_of(store, category, window)
    baseline = baseline_of((rule for _, rule, _ in chosen), groups)
    numbers = [period for period, _, _ in chosen]
    return _summarize(store, category, code, name, version, numbers, baseline)[0]


def _distinct_group_count(played: bytes) -> int:
    """每組存成完整 8 位元組；P638 的第二區也在這個值裡。"""
    return len({played[offset : offset + 8] for offset in range(0, len(played), 8)})


def _summarize(
    store: Store, category: str, code: str, name: str, version: int,
    periods: Sequence[int], baseline: Fraction,
) -> tuple[Row, str | None, list[int] | None]:  # fmt: skip
    """一個策略在這份期號清單上的成績；可以排名時一併回傳全部組合的指紋與各期 ways。"""
    barred = no_rank_reason(category, name)
    found = store.db.execute(
        "SELECT r.period,r.state,r.groups,c.success,c.ways FROM result r "
        "LEFT JOIN score c ON c.version=r.version AND c.period=r.period "
        "WHERE r.version=? AND r.period BETWEEN ? AND ? ORDER BY r.period",
        (version, periods[0], periods[-1]),
    ).fetchall()
    scored = [
        (played, success, ways) for _, _, played, success, ways in found if success is not None
    ]
    total = len(periods)
    chosen = set(periods)
    groups_by_period = {
        period: played for period, _, played, _, _ in found if period in chosen and played
    }
    recorded_groups = [groups_by_period[period] for period in periods if period in groups_by_period]
    distinct_groups = (
        Fraction(
            sum(_distinct_group_count(played) for played in recorded_groups),
            len(recorded_groups),
        )
        if recorded_groups
        else None
    )
    if len(scored) < total:
        waiting = Counter(
            "尚未計分" if state == State.COMPLETE else state
            for _, state, _, success, _ in found if success is None
        )  # fmt: skip
        waiting["沒有結果"] = total - len(found)
        details = "、".join(f"{state} {count} 期" for state, count in waiting.items() if count)
        reason = f"期數不足 {len(scored)} / {total}（{details}）"
        return (
            Row(
                code,
                name,
                None,
                barred or reason,
                len(scored),
                total - len(scored),
                distinct_groups=distinct_groups,
            ),
            None,
            None,
        )

    successes = sum(success for _, success, _ in scored)
    rate = Fraction(successes, total)
    expected = Fraction(sum(ways for _, _, ways in scored), OUTCOMES[category] * total)
    row = Row(
        code, name, None, barred, total, 0, successes, rate,
        difference=rate - baseline, expected=expected,
        structure_gain=expected - baseline, prediction_gain=rate - expected,
        distinct_groups=distinct_groups,
    )  # fmt: skip
    if barred:
        return row, None, None
    digest = hashlib.sha256()
    for played, _, _ in scored:  # 組的先後不影響成績，排序後再比
        digest.update(b"".join(sorted(played[i : i + 8] for i in range(0, len(played), 8))))
    return row, digest.hexdigest(), [ways for _, _, ways in scored]


def _assign_ranks(
    complete: list[tuple[Row, str, list[int]]], category: str
) -> tuple[list[Row], int]:
    """達標期數多的在前，相同就並列。組合完全相同的策略只佔一個名次。"""
    first: dict[str, tuple[Row, list[int]]] = {}
    for row, played, ways in complete:
        first.setdefault(played, (row, ways))
    if not first:
        return [], 0
    if len(first) == 1:
        reason = "這個組數只有一種組合，沒有比較對象"
        first_code = next(iter(first.values()))[0].code
        return [
            row._replace(reason=reason, same_as=None if row.code == first_code else first_code)
            for row, _, _ in complete
        ], 0
    count = len(first)
    adjusted = {
        played: _adjust_luck(luck_chance(category, ways, row.successes or 0), count)
        for played, (row, ways) in first.items()
    }
    beyond_luck = sum(chance < BEYOND_LUCK_THRESHOLD for chance in adjusted.values())
    scores = [row.successes or 0 for row, _ in first.values()]
    ranked = [
        row._replace(
            rank=1 + sum(score > (row.successes or 0) for score in scores),
            same_as=None if first[played][0] is row else first[played][0].code,
            luck_chance=adjusted[played],
        )
        for row, played, _ in complete
    ]
    return sorted(ranked, key=lambda row: (row.rank, row.code)), beyond_luck
