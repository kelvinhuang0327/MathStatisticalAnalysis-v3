"""Source-parity MWSC implementation for target-native game contracts."""

from __future__ import annotations

import math
from collections import Counter

from msa.strategies.base import Draw
from msa.strategies.shared import portable_core as core


def source_deviation_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    """UnifiedPredictionEngine.deviation_predict with exact donor float precedence."""

    spec = core.game()
    total_numbers = spec.maximum - spec.minimum + 1
    expected_frequency = len(history) * spec.pick_count / total_numbers
    all_numbers = [number for draw in history for number in draw.numbers]
    frequency = Counter(all_numbers)
    squared = sum(
        (frequency.get(number, 0) - expected_frequency) ** 2
        for number in range(spec.minimum, spec.maximum + 1)
    )
    standard_deviation = math.sqrt(squared / total_numbers)
    raw_scores = [0.0] * (spec.maximum + 1)
    for number in range(spec.minimum, spec.maximum + 1):
        z_score = (
            (frequency.get(number, 0) - expected_frequency) / standard_deviation
            if standard_deviation > 0
            else 0.0
        )
        if z_score < -1.5:
            raw_scores[number] += 0.8 + abs(z_score) * 0.1
        elif z_score > 2.0:
            raw_scores[number] += 0.2
        elif 0.5 < z_score < 1.5:
            raw_scores[number] += 0.6 + z_score * 0.1
        else:
            raw_scores[number] += 0.4
    maximum_score = max(raw_scores)
    scores = [
        value / (maximum_score + 1e-10) * core._DEVIATION_WEIGHTS["frequency"]
        for value in raw_scores
    ]

    zone_size = total_numbers // 5
    zones: dict[int, list[int]] = {}
    for zone_id in range(1, 6):
        start = spec.minimum + (zone_id - 1) * zone_size
        end = spec.maximum if zone_id == 5 else spec.minimum + zone_id * zone_size - 1
        zones[zone_id] = list(range(start, end + 1))
    zone_counts = {zone_id: 0 for zone_id in zones}
    for number in all_numbers:
        for zone_id, zone_numbers in zones.items():
            if number in zone_numbers:
                zone_counts[zone_id] += 1
    for zone_id, zone_numbers in zones.items():
        expected = len(history) * spec.pick_count * len(zone_numbers) / total_numbers
        zone_score = max(0.0, expected - zone_counts[zone_id])
        for number in zone_numbers:
            scores[number] += zone_score * core._DEVIATION_WEIGHTS["zone"] / len(zone_numbers)

    odd_count = sum(number % 2 == 1 for number in all_numbers)
    expected_odd = len(all_numbers) / 2
    odd_deviation = expected_odd - odd_count
    midpoint = (spec.minimum + spec.maximum) // 2
    small_count = sum(number <= midpoint for number in all_numbers)
    expected_small = len(all_numbers) / 2
    small_deviation = expected_small - small_count
    for number in range(spec.minimum, spec.maximum + 1):
        if expected_odd and number % 2 == 1 and odd_deviation > 0:
            scores[number] += core._DEVIATION_WEIGHTS["odd_even"] * (odd_deviation / expected_odd)
        elif expected_odd and number % 2 == 0 and odd_deviation < 0:
            scores[number] += core._DEVIATION_WEIGHTS["odd_even"] * (
                abs(odd_deviation) / expected_odd
            )
        if expected_small and number <= midpoint and small_deviation > 0:
            scores[number] += core._DEVIATION_WEIGHTS["high_low"] * (
                small_deviation / expected_small
            )
        elif expected_small and number > midpoint and small_deviation < 0:
            scores[number] += core._DEVIATION_WEIGHTS["high_low"] * (
                abs(small_deviation) / expected_small
            )

    gaps: dict[int, int] = {}
    for number in range(spec.minimum, spec.maximum + 1):
        for index, draw in enumerate(history):
            if number in draw.numbers:
                gaps[number] = index
                break
        else:
            gaps[number] = len(history)
    maximum_gap = max(gaps.values()) if gaps else 1
    for number in range(spec.minimum, spec.maximum + 1):
        scores[number] += (
            gaps[number] / maximum_gap * core._DEVIATION_WEIGHTS["gap"] if maximum_gap > 0 else 0.0
        )
    ranked = sorted(
        range(spec.minimum, spec.maximum + 1), key=lambda number: scores[number], reverse=True
    )
    return core.ticket(ranked[: spec.pick_count])


def source_markov_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    if len(history) > 1 and history[0].draw > history[-1].draw:
        history = tuple(reversed(history))
    return core.markov_ticket(history)


def source_mwsc_3bet(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    spec = core.game()
    consensus: Counter[int] = Counter()
    for window in (10, 20, 50, 100):
        sample = history[-window:]
        for predictor in (core.statistical_ticket, source_deviation_ticket, source_markov_ticket):
            try:
                consensus.update(predictor(sample))
            except Exception:
                continue
    for number in core.kill_numbers(history, 10):
        consensus[number] = -9999
    pool = [number for number, _ in consensus.most_common(18)]
    return tuple(core.ticket(pool[start : start + spec.pick_count]) for start in (0, 4, 8))
