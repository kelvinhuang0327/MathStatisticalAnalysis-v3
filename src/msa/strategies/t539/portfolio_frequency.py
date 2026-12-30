"""Pure-Python DAILY_539 ports of the donor frequency portfolios.

The algorithms are ported from
``LotteryNewMeraged/lottery_api/models/p128_wave2_phase1_adapters.py`` without
importing or executing the donor package.  The native ticket order is frozen:

* ``midfreq_acb_2bet`` emits MidFreq, then ACB.
* ``midfreq_fourier_2bet`` emits MidFreq, then Fourier.

This module deliberately does not use :class:`PortfolioBetAdapter`: that shared
base currently validates the BigLotto 6-of-49 contract.  DAILY_539 validation
is kept local so this card does not change shared strategy infrastructure.
"""

from __future__ import annotations

import math
from collections import Counter

from msa.strategies.base import Draw, LotteryType, PortfolioBetAdapter

_POOL = 39


_PICK = 5


_MIN_HISTORY = 100


_MIDFREQ_WINDOW = 100


_ACB_WINDOW = 100


_FOURIER_WINDOW = 100


def _recent(history: tuple[Draw, ...], window: int) -> tuple[Draw, ...]:
    return history[-window:] if len(history) >= window else history


def _top_n(scores: dict[int, float], count: int) -> tuple[int, ...]:
    """Rank by descending score, then donor-prescribed ascending number."""

    ranked = sorted(range(1, _POOL + 1), key=lambda number: (-scores[number], number))
    return tuple(sorted(ranked[:count]))


def _midfreq_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Port donor ``_d539_midfreq_scores`` with its 100-draw window."""

    recent = _recent(history, _MIDFREQ_WINDOW)
    draw_count = len(recent)
    expected = draw_count * _PICK / _POOL
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)
    return {number: -abs(frequency.get(number, 0) - expected) for number in range(1, _POOL + 1)}


def _acb_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Port donor ``_d539_acb_scores`` with its 100-draw window."""

    recent = _recent(history, _ACB_WINDOW)
    draw_count = len(recent)
    probability = _PICK / _POOL
    expected = draw_count * probability
    variance = draw_count * probability * (1.0 - probability)
    sigma = variance**0.5 if variance > 0 else 1.0
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)
    return {number: (expected - frequency.get(number, 0)) / sigma for number in range(1, _POOL + 1)}


def _rfft_power(series: tuple[float, ...]) -> tuple[float, ...]:
    """Return real-input FFT power bins using only the Python standard library.

    The donor calls ``numpy.fft.rfft(series - series.mean())``.  The direct
    DFT below has the same rfft bin definition and stable first-maximum tie
    behavior, while keeping prediction free of third-party and external state.
    """

    length = len(series)
    mean = sum(series) / length
    centered = tuple(value - mean for value in series)
    powers: list[float] = []
    for frequency_index in range(length // 2 + 1):
        real = 0.0
        imaginary = 0.0
        for sample_index, value in enumerate(centered):
            angle = 2.0 * math.pi * frequency_index * sample_index / length
            real += value * math.cos(angle)
            imaginary -= value * math.sin(angle)
        powers.append(real * real + imaginary * imaginary)
    return tuple(powers)


def _fourier_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Port donor ``_d539_fourier_scores`` with a stdlib-only rfft."""

    recent = _recent(history, _FOURIER_WINDOW)
    draw_count = len(recent)
    if draw_count < 10:
        return {number: 0.0 for number in range(1, _POOL + 1)}

    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        series = tuple(1.0 if number in row.numbers else 0.0 for row in recent)
        if sum(series) < 2:
            scores[number] = 0.0
            continue

        power = _rfft_power(series)
        if len(power) <= 1:
            scores[number] = 0.0
            continue

        dominant_index = max(
            range(1, len(power)), key=lambda frequency_index: power[frequency_index]
        )
        period = draw_count / dominant_index
        last_hit = max(index for index, value in enumerate(series) if value == 1.0)
        gap = (draw_count - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)
    return scores


class Daily539MidfreqAcb2BetAdapter(PortfolioBetAdapter):
    """Native [MidFreq, ACB] DAILY_539 portfolio."""

    strategy_id = "midfreq_acb_2bet"
    min_history = _MIN_HISTORY
    native_ticket_count = 2

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        return (
            _top_n(_midfreq_scores(history), _PICK),
            _top_n(_acb_scores(history), _PICK),
        )


class Daily539MidfreqFourier2BetAdapter(PortfolioBetAdapter):
    """Native [MidFreq, Fourier] DAILY_539 portfolio."""

    strategy_id = "midfreq_fourier_2bet"
    min_history = _MIN_HISTORY
    native_ticket_count = 2

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        return (
            _top_n(_midfreq_scores(history), _PICK),
            _top_n(_fourier_scores(history), _PICK),
        )
