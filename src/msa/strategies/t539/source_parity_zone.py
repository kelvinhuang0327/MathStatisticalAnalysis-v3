"""Source-parity 539 zone-balance portfolio with a separate replay identity.

The donor is ``predict_biglotto_115000002_zone_balance.py`` and the unified
engine at number-pattern-research commit 49a25effa62fc24f40789c16be6f11bdfb41a4a9.
Only the game rule changes to five numbers from 1..39.  The donor's historical
ordering test compares draw identifiers as strings, including across eras.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Final, cast

from msa.strategies.base import Draw
from msa.strategies.shared.portable_core import bayesian_ticket, deviation_ticket

_WINDOWS: Final = (500, 100, 200, 300, 500)


_AUTO_WINDOWS: Final = (50, 100, 200, 300, 500)


def source_zone_balance_ticket(
    history: tuple[Draw, ...],
) -> tuple[int, ...]:
    """Apply the donor's string ordering and 39-number, three-zone logic."""

    if len(history) > 1 and history[0].draw > history[-1].draw:
        history = tuple(reversed(history))

    freq = Counter(number for row in history for number in row.numbers)
    ranked = sorted(range(1, 40), key=lambda number: freq[number], reverse=True)
    zone_size, remainder = divmod(len(ranked), 3)
    zones: list[tuple[int, ...]] = []
    offset = 0
    for index in range(3):
        size = zone_size + (1 if index < remainder else 0)
        zones.append(tuple(sorted(ranked[offset : offset + size])))
        offset += size

    def zone_counts(rows: tuple[Draw, ...]) -> list[int]:
        counts = [0] * len(zones)
        for row in rows:
            for number in row.numbers:
                for index, zone in enumerate(zones):
                    if zone[0] <= number <= zone[-1]:
                        counts[index] += 1
                        break
        return counts

    historical = zone_counts(history[-min(len(history), 80) :])
    recent = zone_counts(history[-20:])
    historical_total = sum(historical) or 1
    recent_total = sum(recent) or 1
    targets = [
        round((historical[i] / historical_total * 0.7 + recent[i] / recent_total * 0.3) * 5)
        for i in range(len(zones))
    ]
    while sum(targets) < 5:
        targets[targets.index(min(targets))] += 1
    while sum(targets) > 5:
        targets[targets.index(max(targets))] -= 1

    recent_freq = Counter(number for row in history[-30:] for number in row.numbers)
    selected: list[int] = []
    for index, zone in enumerate(zones):
        ordered = sorted(
            zone,
            key=lambda number: freq[number] * 0.6 + recent_freq[number] * 0.4,
            reverse=True,
        )
        selected.extend(ordered[: targets[index]])
    return tuple(sorted(selected))


def source_zone_balance_portfolio(
    history: tuple[Draw, ...],
) -> tuple[tuple[int, ...], ...]:
    """Return the original main ticket followed by its four window comparisons."""

    return tuple(source_zone_balance_ticket(history[-window:]) for window in _WINDOWS)


def _source_trend_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    ascending = history[0].date < history[-1].date
    rows = reversed(history[-100:]) if ascending else iter(history[:100])
    weights: defaultdict[int, float] = defaultdict(float)
    for age, row in enumerate(rows):
        weight = math.exp(-0.01 * age)
        for number in row.numbers:
            weights[number] += weight
    total = sum(weights.values())
    ranked = sorted(
        range(1, 40), key=lambda number: weights[number] / total if total else 0.0, reverse=True
    )
    return tuple(sorted(ranked[:5]))


def _source_frequency_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    basic = Counter(number for row in history for number in row.numbers)
    theoretical = len(history) * 5 / 39
    gaps = {
        number: next(
            (index for index, row in enumerate(history) if number in row.numbers), len(history)
        )
        for number in range(1, 40)
    }
    ascending = history[0].date < history[-1].date
    rows = reversed(history[-200:]) if ascending else iter(history[:200])
    weighted: defaultdict[int, float] = defaultdict(float)
    total_weight = 0.0
    for age, row in enumerate(rows):
        for number in row.numbers:
            ratio = basic[number] / theoretical if theoretical else 0.0
            if ratio > 1.3:
                decay = 0.018
            elif ratio > 1.1:
                decay = 0.013
            elif ratio < 0.7:
                decay = 0.007
            elif ratio < 0.9:
                decay = 0.009
            else:
                decay = 0.01
            weight = math.exp(-decay * age)
            weighted[number] += weight
            total_weight += weight
    maximum_gap = max(gaps.values())
    average_weight = total_weight / 39
    scores = {
        number: 0.4 * (weighted[number] / average_weight if total_weight else 0.0)
        + 0.6 * (gaps[number] / maximum_gap if maximum_gap else 0.0)
        for number in range(1, 40)
    }
    return tuple(sorted(sorted(scores, key=lambda number: scores[number], reverse=True)[:5]))


def source_auto_optimizer_portfolio(
    history: tuple[Draw, ...],
) -> tuple[tuple[int, ...], ...]:
    """Keep the donor's method and window order, correcting target-rule handling."""

    result: list[tuple[int, ...]] = []
    for window in _AUTO_WINDOWS:
        result.append(source_zone_balance_ticket(history[-window:]))
    for window in _AUTO_WINDOWS:
        result.append(bayesian_ticket(cast(tuple[Draw, ...], history[-window:])))
    for window in _AUTO_WINDOWS:
        result.append(_source_trend_ticket(history[-window:]))
    for window in _AUTO_WINDOWS:
        result.append(_source_frequency_ticket(history[-window:]))
    for window in _AUTO_WINDOWS:
        result.append(deviation_ticket(cast(tuple[Draw, ...], history[-window:])))
    return tuple(result)
