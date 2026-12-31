"""下一期的組合：從資料庫讀取事前固定的組合，保留舊系統獨有組合的來源介面。"""

from collections.abc import Callable
from datetime import UTC, datetime
from fractions import Fraction
from typing import NamedTuple

from msa.chance import OUTCOMES, exact_ways, random_chance, shape_of
from msa.groups import unpack
from msa.naming import title
from msa.periods import closes_at
from msa.ranking import Window, baseline_of, periods_of
from msa.rules import rule_for
from msa.store import State, Store, decode
from msa.strategies.lookahead import no_rank_reason

DEFAULT_GROUPS = 5
_SKIPPED_ORDER = (State.FAILED, State.CLOSED, State.UNEVEN, State.WARMUP)


class ForecastError(Exception):
    """下期組合的來源不完整或格式不同，不顯示。"""


class Proposal(NamedTuple):
    label: str | None  # 不屬於任何策略時的名稱
    strategy: str | None  # 策略的原始名稱
    groups: tuple[int, ...]


class Forecast(NamedTuple):
    source: str
    period: int
    scheduled_at: datetime
    produced_at: datetime
    seen_until: int  # 產生時看過的最後一期
    proposals: tuple[Proposal, ...]


type Source = Callable[[str], Forecast | None]
"""傳入類別，回傳最近一期的組合；還沒有產生就是空的。"""


class StrategyEntry(NamedTuple):
    code: str
    title: str
    reason: str | None


class Entry(NamedTuple):
    title: str
    code: str | None
    groups: int
    expected: float
    baseline: float
    structure_gain: float
    numbers: tuple[tuple[int, ...], ...]
    seconds: tuple[int, ...] | None
    strategies: tuple[StrategyEntry, ...]


class SizeCount(NamedTuple):
    groups: int
    strategies: int


class GroupLevel(NamedTuple):
    groups: int
    strategies: int
    baseline: float
    expected: float | None
    structure_gain: float | None
    code: str | None
    title: str | None
    note: str | None


class Levels(NamedTuple):
    category: str
    periods: int
    levels: tuple[GroupLevel, ...]


class Plan(NamedTuple):
    category: str
    period: int | None
    closes_at: datetime | None
    seen_until: int | None
    fixed_at: datetime | None
    expired: bool
    sizes: tuple[SizeCount, ...]
    groups: int | None
    skipped: dict[str, int]
    entries: tuple[Entry, ...]
    legacy: tuple[Entry, ...]
    legacy_note: str | None


def levels(store: Store, category: str) -> Levels:
    """比較每種組數近 750 期完整策略的最高期望達標率。"""
    chosen = periods_of(store, category, Window.RECENT_750)
    periods = [period for period, _, _ in chosen]
    found = store.db.execute(
        "SELECT s.groups,s.code,s.name,count(c.period),coalesce(sum(c.ways),0) "
        "FROM strategy s JOIN version v ON v.strategy=s.id AND v.active=1 "
        "LEFT JOIN score c ON c.version=v.id AND c.period BETWEEN ? AND ? "
        "WHERE s.category=? GROUP BY s.id,v.id ORDER BY s.groups,s.code",
        (periods[0], periods[-1], category),
    ).fetchall()

    rules = tuple(rule for _, rule, _ in chosen)
    baselines: dict[int, Fraction] = {}
    candidates: dict[int, list[tuple[Fraction, str, str, str | None]]] = {}
    counts: dict[int, int] = {}
    total = len(periods) * OUTCOMES[category]
    for groups, code, name, scored, ways in found:
        size = int(groups)
        counts[size] = counts.get(size, 0) + 1
        if size not in baselines:
            baselines[size] = baseline_of(rules, size)
        if int(scored) != len(periods):
            continue
        expected = Fraction(int(ways), total)
        candidates.setdefault(size, []).append(
            (expected, str(code), title(category, str(name)), no_rank_reason(category, str(name)))
        )

    result = []
    for size in sorted(counts):
        baseline = baselines[size]
        complete = candidates.get(size, [])
        if complete:
            expected, code, shown, _ = min(
                complete, key=lambda row: (-row[0], row[3] is not None, row[1])
            )
            result.append(
                GroupLevel(
                    size,
                    counts[size],
                    float(baseline),
                    float(expected),
                    float(expected - baseline),
                    code,
                    shown,
                    None,
                )
            )
        else:
            result.append(
                GroupLevel(
                    size,
                    counts[size],
                    float(baseline),
                    None,
                    None,
                    None,
                    None,
                    "沒有完整的策略",
                )
            )
    return Levels(category, len(periods), tuple(result))


def chances(category: str, period: int, groups: tuple[int, ...]) -> tuple[float, float]:
    """（這些組合的精確期望達標率、隨機選同樣組數的基準）。"""
    rule = rule_for(category, period)
    expected = exact_ways(rule, groups) / OUTCOMES[category]
    return expected, float(random_chance(rule, len(groups)))


def _ways_by_shape(rule: str) -> Callable[[tuple[int, ...]], int]:
    """排法形狀相同的組合，精確期望值只需要算一次。"""
    seen: dict[tuple[object, ...], int] = {}

    def ways(groups: tuple[int, ...]) -> int:
        shape = shape_of(groups)
        if shape not in seen:
            seen[shape] = exact_ways(rule, groups)
        return seen[shape]

    return ways


def _unpack_groups(
    groups: tuple[int, ...],
) -> tuple[tuple[tuple[int, ...], ...], tuple[int, ...] | None]:
    decoded = [unpack(group) for group in groups]
    numbers = tuple(item[0] for item in decoded)
    seconds = tuple(item[1] for item in decoded if item[1] is not None)
    return numbers, seconds or None


def _read_legacy(
    category: str,
    period: int,
    selected: int | None,
    source: Source | None,
    rule: str,
    ways: Callable[[tuple[int, ...]], int],
) -> tuple[tuple[Entry, ...], str | None]:
    if source is None:
        return (), None
    try:
        found = source(category)
    except ForecastError as error:
        return (), str(error)
    if found is None:
        return (), None
    if found.period != period:
        return (), f"舊系統的組合是第 {found.period} 期，與目前第 {period} 期不同，未顯示。"
    entries: list[Entry] = []
    for proposal in found.proposals:
        if proposal.strategy is not None:
            continue
        size = len(proposal.groups)
        if selected is not None and size != selected:
            continue
        numbers, seconds = _unpack_groups(proposal.groups)
        expected = ways(proposal.groups) / OUTCOMES[category]
        baseline = float(random_chance(rule, size))
        entries.append(
            Entry(
                title=proposal.label or "舊系統組合",
                code=None,
                groups=size,
                expected=expected,
                baseline=baseline,
                structure_gain=expected - baseline,
                numbers=numbers,
                seconds=seconds,
                strategies=(),
            )
        )
    return tuple(entries), None


def plan(
    store: Store,
    category: str,
    groups: int | None = None,
    source: Source | None = None,
    *,
    now: datetime | None = None,
) -> Plan:
    """讀取下一期事前固定的組合。只算選到的那個組數，相同號碼合併成一列。"""
    awaited = store.awaited(category)
    if awaited is None:
        return Plan(category, None, None, None, None, False, (), None, {}, (), (), None)
    closing = closes_at(awaited.date)
    expired = (now or datetime.now(UTC)) >= closing
    seen_row = store.db.execute(
        "SELECT period FROM period WHERE category=? AND fingerprint=?",
        (category, awaited.basis),
    ).fetchone()
    seen_until = int(seen_row[0]) if seen_row else None

    counts = store.db.execute(
        "SELECT s.groups, a.state, count(*), max(a.made) "
        "FROM ahead a JOIN version v ON v.id=a.version JOIN strategy s ON s.id=v.strategy "
        "WHERE s.category=? AND v.active=1 AND a.period=? AND a.basis=? AND a.verified=1 "
        "GROUP BY 1, 2 ORDER BY 1, 2",
        (category, awaited.period, awaited.basis),
    ).fetchall()
    sizes = tuple(
        SizeCount(groups=int(size), strategies=int(count))
        for size, state, count, _ in counts
        if state == State.COMPLETE
    )
    skipped_raw: dict[str, int] = {}
    max_made: int | None = None
    for _, state, count, made in counts:
        if state != State.COMPLETE:
            skipped_raw[str(state)] = skipped_raw.get(str(state), 0) + int(count)
        if max_made is None or int(made) > max_made:
            max_made = int(made)
    skipped = {
        str(state): skipped_raw[str(state)]
        for state in _SKIPPED_ORDER
        if skipped_raw.get(str(state))
    }
    for state, count in sorted(skipped_raw.items()):
        skipped.setdefault(state, count)
    fixed_at = datetime.fromtimestamp(max_made, UTC) if max_made is not None else None

    available = [item.groups for item in sizes]
    if groups is not None:
        if groups <= 0 or (available and groups not in available):
            raise LookupError(f"{category} 沒有 {groups} 組的組合")
        selected = groups if available else None
    elif not available:
        selected = None
    else:
        selected = DEFAULT_GROUPS if DEFAULT_GROUPS in available else available[0]

    rule = rule_for(category, awaited.period)
    ways = _ways_by_shape(rule)

    entries: list[Entry] = []
    if selected is not None:
        rows = store.db.execute(
            "SELECT s.code, s.name, a.groups "
            "FROM ahead a JOIN version v ON v.id=a.version JOIN strategy s ON s.id=v.strategy "
            "WHERE s.category=? AND v.active=1 AND a.period=? AND a.basis=? AND a.verified=1 "
            "AND a.state=? AND s.groups=?",
            (category, awaited.period, awaited.basis, State.COMPLETE, selected),
        ).fetchall()
        grouped: dict[bytes, list[StrategyEntry]] = {}
        for code, name, blob in rows:
            grouped.setdefault(bytes(blob), []).append(
                StrategyEntry(
                    code=str(code),
                    title=title(category, str(name)),
                    reason=no_rank_reason(category, str(name)),
                )
            )
        baseline = float(random_chance(rule, selected))
        total = OUTCOMES[category]
        ranked: list[tuple[int, Entry]] = []
        for blob, members in grouped.items():
            members.sort(key=lambda item: (item.title, item.code))
            encoded = tuple(int(value) for value in decode([blob], selected)[0])
            expected_ways = ways(encoded)
            expected = expected_ways / total
            numbers, seconds = _unpack_groups(encoded)
            ranked.append(
                (
                    expected_ways,
                    Entry(
                        title=members[0].title,
                        code=members[0].code,
                        groups=selected,
                        expected=expected,
                        baseline=baseline,
                        structure_gain=expected - baseline,
                        numbers=numbers,
                        seconds=seconds,
                        strategies=tuple(members),
                    ),
                )
            )
        ranked.sort(key=lambda pair: (-pair[0], pair[1].title, pair[1].code or ""))
        entries = [entry for _, entry in ranked]

    legacy, legacy_note = _read_legacy(category, awaited.period, selected, source, rule, ways)
    return Plan(
        category=category,
        period=awaited.period,
        closes_at=closing,
        seen_until=seen_until,
        fixed_at=fixed_at,
        expired=expired,
        sizes=sizes,
        groups=selected,
        skipped=skipped,
        entries=tuple(entries),
        legacy=legacy,
        legacy_note=legacy_note,
    )
