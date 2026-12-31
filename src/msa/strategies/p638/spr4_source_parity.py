"""Source-parity successors for Power Lotto replay."""

from __future__ import annotations

import math
from collections.abc import Callable

from msa.strategies.b649.quad_strike import _pocketfft_real_packed
from msa.strategies.base import Draw
from msa.strategies.p638.wave2 import (
    _apriori_scores,
    _lag_reversion_scores,
    _lead_lag_scores,
    _momentum_scores,
)
from msa.strategies.shared.p638_wave1 import (
    P638FirstZoneTicketSet,
    _acb_scores,
    _cold_ticket,
    _fourier_rhythm_fixed_window_scores,
    _markov_ticket,
    _midfreq_scores,
    _ranked_ticket,
)
from msa.strategies.shared.portable_core import numpy_argsort

type _Score = Callable[[tuple[Draw, ...]], dict[int, float]]


def _ranked(history: tuple[Draw, ...], scores_for_history: _Score) -> P638FirstZoneTicketSet:
    scores = scores_for_history(history)
    ranked = tuple(
        index + 1 for index in reversed(numpy_argsort([scores[n] for n in range(1, 39)]))
    )
    return (tuple(sorted(ranked[:6])), tuple(sorted(ranked[6:12])))


def _apriori(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _ranked(history, _apriori_scores)


def _lag(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _ranked(history, _lag_reversion_scores)


def _lead(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _ranked(history, _lead_lag_scores)


def _momentum(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _ranked(history, _momentum_scores)


def _fourier_rhythm(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _ranked(history, _fourier_rhythm_fixed_window_scores)


def _simd_magnitude(real: float, imag: float) -> float:
    larger, smaller = abs(real), abs(imag)
    if larger < smaller:
        larger, smaller = smaller, larger
    if larger == 0.0:
        return 0.0
    ratio = smaller / larger
    return larger * math.sqrt(math.fma(ratio, ratio, 1.0))


def _fourier_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    recent = history[-500:]
    size = len(recent)
    if size < 10:
        return {number: 0.0 for number in range(1, 39)}
    scores: dict[int, float] = {}
    for number in range(1, 39):
        raw = [float(number in row.numbers) for row in recent]
        if sum(raw) < 2:
            scores[number] = 0.0
            continue
        mean = sum(raw) / size
        packed = _pocketfft_real_packed(tuple(value - mean for value in raw))
        powers = [0.0]
        for index in range(1, size // 2 + 1):
            real = packed[2 * index - 1]
            imag = 0.0 if 2 * index >= size else packed[2 * index]
            powers.append(_simd_magnitude(real, imag) ** 2)
        dominant = max(range(1, len(powers)), key=lambda index: powers[index])
        period = 1.0 / (dominant / size)
        last_hit = max(index for index, value in enumerate(raw) if value)
        gap = (size - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)
    return scores


def _orthogonal(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return (
        _ranked_ticket(_midfreq_scores(history)),
        _ranked_ticket(_fourier_scores(history)),
        _cold_ticket(history, 100),
        _markov_ticket(history, 30),
        _ranked_ticket(_acb_scores(history)),
    )
