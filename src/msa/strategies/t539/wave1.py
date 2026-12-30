"""Daily539 native-strategy wave 1: an isolated, dependency-free port of one
frozen legacy Markov transition-matrix predictor.

Donor: LotteryNewMeraged/tools/backtest_39lotto_comprehensive.py::MarkovStrategy
(window=30), bound to legacy identity ``daily539_markov_cold`` in
LotteryNewMeraged/lottery_api/models/replay_strategy_registry.py. The donor
used numpy for the transition matrix and ``np.argsort(-scores)``; this port
uses plain Python floats and an explicit (descending score, ascending number)
sort key, which is an exact order-preserving equivalent.

Kept entirely separate from ``strategies/adapters/base.py``: DAILY_539 has a
different pick count and number range than the BigLotto adapters that module
validates against, so this module implements its own local history/output
validation instead of reusing ``BetAdapter`` or the BigLotto-only
``_validated_biglotto_numbers``. Not registered in the shared strategy
catalog — that is a separate, later scope.
"""

from __future__ import annotations

from msa.strategies.base import BetAdapter, Draw, LotteryType

_POOL = 39


_PICK = 5


_WINDOW = 30


def _markov_cold_predict(history: tuple[Draw, ...]) -> tuple[int, ...]:
    """Frozen 30-draw Markov transition-matrix predictor (donor: MarkovStrategy)."""

    recent = history[-_WINDOW:] if len(history) >= _WINDOW else history

    transition = [[0.0] * _POOL for _ in range(_POOL)]
    for i in range(len(recent) - 1):
        current_numbers = recent[i].numbers
        next_numbers = recent[i + 1].numbers
        for a in current_numbers:
            for b in next_numbers:
                transition[a - 1][b - 1] += 1.0

    for row in transition:
        row_sum = sum(row)
        if row_sum != 0:
            for j in range(_POOL):
                row[j] /= row_sum

    last_numbers = recent[-1].numbers
    scores = [0.0] * _POOL
    for number in last_numbers:
        row = transition[number - 1]
        for j in range(_POOL):
            scores[j] += row[j]

    ranked = sorted(range(_POOL), key=lambda idx: (-scores[idx], idx))
    top_numbers = [idx + 1 for idx in ranked[:_PICK]]
    return tuple(sorted(top_numbers))


class Daily539MarkovColdAdapter(BetAdapter):
    """Frozen 30-draw Markov transition-matrix predictor for DAILY_539."""

    strategy_id = "daily539_markov_cold"
    min_history = 100

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        return _markov_cold_predict(history)
