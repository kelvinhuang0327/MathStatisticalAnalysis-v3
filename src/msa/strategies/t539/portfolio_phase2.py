"""Pure-Python port of the donor DAILY_539 phase-2 three-bet strategy.

The frozen donor is ``p128_wave2_phase2_adapters.py`` from the
``LotteryNewMeraged`` archive.  This module ports only its deterministic P7
formulae and does not import or execute donor code.  The adapter deliberately
keeps its own DAILY_539 validation because the shared portfolio base validates
the different BigLotto number contract.
"""

from __future__ import annotations

from collections import Counter
from itertools import pairwise
from math import sqrt

from msa.strategies.base import Draw, LotteryType, PortfolioBetAdapter

_POOL = 39


_PICK = 5


_ACB_WINDOW = 100


_MIDFREQ_WINDOW = 100


_MARKOV_WINDOW = 30


def _recent(history: tuple[Draw, ...], window: int) -> tuple[Draw, ...]:
    return history[-window:] if len(history) >= window else history


def _acb_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Donor ACB score: ``(expected - actual) / sigma`` over 100 draws."""

    recent = _recent(history, _ACB_WINDOW)
    width = len(recent)
    if width == 0:
        return {number: 0.0 for number in range(1, _POOL + 1)}
    probability = _PICK / _POOL
    expected = width * probability
    variance = width * probability * (1.0 - probability)
    sigma = sqrt(variance) if variance > 0 else 1.0
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)
    return {number: (expected - frequency.get(number, 0)) / sigma for number in range(1, _POOL + 1)}


def _midfreq_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Donor MidFreq score: ``-|actual - expected|`` over 100 draws."""

    recent = _recent(history, _MIDFREQ_WINDOW)
    width = len(recent)
    if width == 0:
        return {number: 0.0 for number in range(1, _POOL + 1)}
    expected = width * _PICK / _POOL
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)
    return {number: -abs(frequency.get(number, 0) - expected) for number in range(1, _POOL + 1)}


def _markov_scores(history: tuple[Draw, ...]) -> list[float]:
    """Donor 30-draw Markov transition scores using Python float matrices."""

    recent = _recent(history, _MARKOV_WINDOW)
    if len(recent) < 2:
        return [1.0] * _POOL

    transition = [[0.0] * _POOL for _ in range(_POOL)]
    for current, following in pairwise(recent):
        for source in current.numbers:
            for target in following.numbers:
                transition[source - 1][target - 1] += 1.0

    for row in transition:
        row_sum = sum(row)
        if row_sum != 0.0:
            for index, value in enumerate(row):
                row[index] = value / row_sum

    scores = [0.0] * _POOL
    for source in recent[-1].numbers:
        source_scores = transition[source - 1]
        for index, value in enumerate(source_scores):
            scores[index] += value
    return scores


def _top_n_dict(scores: dict[int, float]) -> tuple[int, ...]:
    ranked = sorted(
        range(1, _POOL + 1),
        key=lambda number: (-scores.get(number, 0.0), number),
    )
    return tuple(sorted(ranked[:_PICK]))


def _top_n_array(scores: list[float]) -> tuple[int, ...]:
    ranked = sorted(
        range(1, _POOL + 1),
        key=lambda number: (-scores[number - 1], number),
    )
    return tuple(sorted(ranked[:_PICK]))


def _predict_all(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    """Return donor-native order: ACB, Markov, then MidFreq."""

    return (
        _top_n_dict(_acb_scores(history)),
        _top_n_array(_markov_scores(history)),
        _top_n_dict(_midfreq_scores(history)),
    )


class Daily539AcbMarkovMidfreq3BetAdapter(PortfolioBetAdapter):
    """Deterministic native ACB/Markov/MidFreq DAILY_539 portfolio."""

    strategy_id = "acb_markov_midfreq_3bet"
    min_history = 100
    native_ticket_count = 3

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        return _predict_all(history)
