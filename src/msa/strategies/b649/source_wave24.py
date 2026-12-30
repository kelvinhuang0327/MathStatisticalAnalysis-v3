"""Faithful ports of the twenty-fourth frozen BIG_LOTTO source-native batch."""

from __future__ import annotations

import math
from collections import Counter

from msa.strategies.b649.source_history import LegacyHistoryDraw


def frozen_tools_kill_numbers(
    history: tuple[LegacyHistoryDraw, ...],
    *,
    count: int = 10,
) -> tuple[int, ...]:
    """Port tools/negative_selector.py dynamic entropy kill selection."""

    if len(history) < 30:
        return ()
    zone_counts = [0] * 5
    zone_size = 49 / 5
    for draw in history[-30:]:
        for number in draw.numbers:
            zone_index = min(int((number - 1) / zone_size), 4)
            zone_counts[zone_index] += 1
    total_hits = sum(zone_counts)
    entropy = 0.0
    if total_hits:
        for zone_count in zone_counts:
            probability = zone_count / total_hits
            if probability > 0:
                entropy -= probability * math.log2(probability)
    if entropy < 2.0:
        dynamic_count = min(15, count + 2)
    elif entropy > 2.2:
        dynamic_count = max(5, count - 5)
    else:
        dynamic_count = count

    frequency = Counter(number for draw in history[-100:] for number in draw.numbers)
    gaps = {number: 999 for number in range(1, 50)}
    for index, draw in enumerate(reversed(history)):
        for number in draw.numbers:
            if gaps[number] == 999:
                gaps[number] = index
    scores: list[tuple[int, int]] = []
    for number in range(1, 50):
        score = frequency.get(number, 0)
        if gaps[number] > 22:
            score += 100
        scores.append((number, score))
    scores.sort(key=lambda item: item[1])
    return tuple(sorted(number for number, _score in scores[:dynamic_count]))
