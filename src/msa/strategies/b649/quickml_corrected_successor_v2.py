"""Distinct Quick ML successor with legal, deterministic hybrid tickets.

Version 2 retains the frozen parent and v1 derivatives. It corrects two
independent closures: the historical-pattern loop leaves room for its next-row
lookup, and the hybrid ticket de-duplicates selected hot/warm/cold numbers
before filling remaining positions in ascending order.
"""

from __future__ import annotations

from collections import Counter

from msa.strategies.b649.quickml_corrected_successor import (
    BigLottoQuickMlCorrectedSuccessorAdapter,
    _quick_ml_advanced,
)
from msa.strategies.b649.wave12 import _MAX_NUMBER, _PICK_COUNT, _ticket
from msa.strategies.base import Draw, LotteryType


def _quick_ml_hybrid_unique(recent_first: tuple[Draw, ...]) -> tuple[int, ...]:
    """Keep the frozen hot/warm/cold ranking and repair duplicate positions.

    The v1 donor concatenates the hot, warm, and cold slices without removing
    overlaps. When the same number is both hot and cold, the frozen validator
    closes instead of returning a legal ticket. V2 keeps first occurrence
    order, then fills from the ascending unused number pool.
    """

    frequency = Counter(number for draw in recent_first[:30] for number in draw.numbers)
    hot_numbers = [number for number, _count in frequency.most_common(int(_MAX_NUMBER * 0.3))]
    warm_numbers = [number for number, _count in frequency.most_common(int(_MAX_NUMBER * 0.6))][
        len(hot_numbers) :
    ]

    missing_scores: dict[int, int] = {}
    for number in range(1, _MAX_NUMBER + 1):
        missing = 0
        for draw in recent_first:
            if number in draw.numbers:
                break
            missing += 1
        missing_scores[number] = missing
    cold_numbers = [
        number
        for number, _missing in sorted(
            missing_scores.items(), key=lambda item: item[1], reverse=True
        )[: int(_MAX_NUMBER * 0.3)]
    ]

    hot_count = int(_PICK_COUNT * 0.5)
    warm_count = int(_PICK_COUNT * 0.3)
    cold_count = _PICK_COUNT - hot_count - warm_count
    preferred = hot_numbers[:hot_count] + warm_numbers[:warm_count] + cold_numbers[:cold_count]
    selected: list[int] = []
    used: set[int] = set()
    for number in preferred:
        if number not in used:
            selected.append(number)
            used.add(number)
    for number in range(1, _MAX_NUMBER + 1):
        if len(selected) == _PICK_COUNT:
            break
        if number not in used:
            selected.append(number)
            used.add(number)
    return _ticket(selected)


class BigLottoQuickMlCorrectedSuccessorV2Adapter(BigLottoQuickMlCorrectedSuccessorAdapter):
    """Two-ticket deterministic successor with the hybrid duplicate fix."""

    strategy_id = "research_biglotto__quick_ml_corrected_successor_v2"

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        del lottery_type
        recent_first = tuple(reversed(history))
        return (_quick_ml_advanced(recent_first), _quick_ml_hybrid_unique(recent_first))
