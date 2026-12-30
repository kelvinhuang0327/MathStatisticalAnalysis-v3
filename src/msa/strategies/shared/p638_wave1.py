"""Pure POWER_LOTTO adapters for migration Wave 1.

The donor modules are legacy application scripts and are intentionally not
imported here.  This module ports their deterministic first-zone signal
families into a dependency-free strategy boundary:

* every prediction is POWER_LOTTO-only and uses the 1..38 first zone;
* history is immutable, causal, and normalized through
  :func:`coerce_p638_history`;
* each strategy returns its native ordered portfolio of complete tickets,
  including positional duplicates when a donor family emits them;
* every complete ticket pairs the first-zone port with the shared second-zone
  SSOT; no caller may silently promote a first-zone-only prediction.

The long-window Fourier donor uses a NumPy FFT.  Most callers (see
:func:`_fourier_scores`) use a deterministic radix-2 real periodogram over a
zero-padded power-of-two window: it preserves the donor's period-alignment
signal and tie policy without adding NumPy, but does not reproduce the
donor's exact-length dominant-bin selection bit-for-bit.  ``power_fourier_rhythm_2bet``
and ``power_orthogonal_5bet`` instead need that exact reproduction, so they
use the arbitrary-length :func:`bluestein_dft` at the donor's own unpadded
length (see :func:`_fourier_rhythm_fixed_window_scores` and
:func:`_fourier_scores_exact`) -- still no NumPy or other external state.
"""

from __future__ import annotations

import cmath
import itertools
import math
from collections import Counter
from collections.abc import Mapping
from functools import lru_cache
from typing import Final

from msa.strategies.base import Draw

_POOL: Final = 38


_PICK: Final = 6


_ZONE_WINDOW: Final = 30


_COLD_WINDOW: Final = 100


_MIDFREQ_WINDOW: Final = 100


_FOURIER_LONG_WINDOW: Final = 500


_FOURIER_SHORT_WINDOW: Final = 100


_MARKOV_WINDOW: Final = 30


_ACB_WINDOW: Final = 100


_ENTROPY_CHAOS_THRESHOLD: Final = 2.2


type P638FirstZoneTicket = tuple[int, ...]


type P638FirstZoneTicketSet = tuple[P638FirstZoneTicket, ...]


def _recent(
    history: tuple[Draw, ...],
    window: int,
) -> tuple[Draw, ...]:
    return history[-window:] if len(history) > window else history


@lru_cache(maxsize=4096)
def _frequency(
    history: tuple[Draw, ...],
    window: int,
) -> Counter[int]:
    frequency: Counter[int] = Counter()
    for row in _recent(history, window):
        frequency.update(row.numbers)
    return frequency


def _ranked_ticket(scores: Mapping[int, float], *, reverse: bool = True) -> P638FirstZoneTicket:
    if reverse:
        ranked = sorted(range(1, _POOL + 1), key=lambda number: (-scores[number], number))
    else:
        ranked = sorted(range(1, _POOL + 1), key=lambda number: (scores[number], number))
    return tuple(sorted(ranked[:_PICK]))


@lru_cache(maxsize=4096)
def _hot_ticket(
    history: tuple[Draw, ...],
    window: int,
) -> P638FirstZoneTicket:
    frequency = _frequency(history, window)
    return _ranked_ticket(
        {number: float(frequency.get(number, 0)) for number in range(1, _POOL + 1)}
    )


@lru_cache(maxsize=4096)
def _cold_ticket(
    history: tuple[Draw, ...],
    window: int,
) -> P638FirstZoneTicket:
    frequency = _frequency(history, window)
    return _ranked_ticket(
        {number: float(frequency.get(number, 0)) for number in range(1, _POOL + 1)},
        reverse=False,
    )


@lru_cache(maxsize=4096)
def _midfreq_scores(
    history: tuple[Draw, ...],
    window: int = _MIDFREQ_WINDOW,
) -> dict[int, float]:
    recent = _recent(history, window)
    expected = len(recent) * _PICK / _POOL
    frequency = _frequency(history, window)
    return {number: -abs(frequency.get(number, 0) - expected) for number in range(1, _POOL + 1)}


def _zone(number: int) -> int:
    return 7 if number > 35 else (number - 1) // 5


@lru_cache(maxsize=4096)
def _zone_entropy(
    history: tuple[Draw, ...],
    window: int = _ZONE_WINDOW,
) -> float:
    zone_counts: Counter[int] = Counter()
    for row in _recent(history, window):
        for number in row.numbers:
            zone_counts[_zone(number)] += 1
    total = sum(zone_counts.values())
    if total == 0:
        return 0.0
    return -sum(
        (count / total) * math.log2(count / total) for count in zone_counts.values() if count
    )


@lru_cache(maxsize=4096)
def _weighted_recency_ticket(
    history: tuple[Draw, ...],
    window: int = _MARKOV_WINDOW,
) -> P638FirstZoneTicket:
    recent = _recent(history, window)
    if not recent:
        return tuple(range(1, _PICK + 1))
    weighted: dict[int, float] = {}
    size = len(recent)
    for index, row in enumerate(recent):
        weight = 1.0 + 2.0 * (index / size)
        for number in row.numbers:
            weighted[number] = weighted.get(number, 0.0) + weight
    return _ranked_ticket({number: weighted.get(number, 0.0) for number in range(1, _POOL + 1)})


@lru_cache(maxsize=4096)
def _markov_ticket(
    history: tuple[Draw, ...],
    window: int = _MARKOV_WINDOW,
) -> P638FirstZoneTicket:
    recent = _recent(history, window)
    if len(recent) < 2:
        return tuple(range(1, _PICK + 1))

    transition: dict[int, Counter[int]] = {number: Counter() for number in range(1, _POOL + 1)}
    for previous, current in itertools.pairwise(recent):
        for left in previous.numbers:
            transition[left].update(current.numbers)

    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        score = 0.0
        for previous_number in recent[-1].numbers:
            row = transition[previous_number]
            total = sum(row.values())
            if total:
                score += row.get(number, 0) / total
        scores[number] = score
    return _ranked_ticket(scores)


def _fft_power_spectrum(series: tuple[float, ...]) -> tuple[float, ...]:
    """Return a deterministic one-sided spectrum without external libraries."""

    fft_length = 1
    while fft_length < len(series):
        fft_length <<= 1
    values = [complex(value, 0.0) for value in series]
    values.extend([0j] * (fft_length - len(values)))

    reverse_index = 0
    for index in range(1, fft_length):
        bit = fft_length >> 1
        while reverse_index & bit:
            reverse_index ^= bit
            bit >>= 1
        reverse_index ^= bit
        if index < reverse_index:
            values[index], values[reverse_index] = values[reverse_index], values[index]

    length = 2
    while length <= fft_length:
        angle = -2.0 * math.pi / length
        unit = complex(math.cos(angle), math.sin(angle))
        half = length // 2
        for start in range(0, fft_length, length):
            factor = 1.0 + 0.0j
            for offset in range(half):
                left = values[start + offset]
                right = factor * values[start + offset + half]
                values[start + offset] = left + right
                values[start + offset + half] = left - right
                factor *= unit
        length <<= 1

    return tuple(
        value.real * value.real + value.imag * value.imag for value in values[: fft_length // 2 + 1]
    )


def _fft_complex_pow2(values: tuple[complex, ...]) -> tuple[complex, ...]:
    """Radix-2 complex FFT; ``len(values)`` must already be a power of two."""

    length = len(values)
    result = list(values)

    reverse_index = 0
    for index in range(1, length):
        bit = length >> 1
        while reverse_index & bit:
            reverse_index ^= bit
            bit >>= 1
        reverse_index ^= bit
        if index < reverse_index:
            result[index], result[reverse_index] = result[reverse_index], result[index]

    size = 2
    while size <= length:
        angle = -2.0 * math.pi / size
        unit = complex(math.cos(angle), math.sin(angle))
        half = size // 2
        for start in range(0, length, size):
            factor = 1.0 + 0.0j
            for offset in range(half):
                left = result[start + offset]
                right = factor * result[start + offset + half]
                result[start + offset] = left + right
                result[start + offset + half] = left - right
                factor *= unit
        size <<= 1

    return tuple(result)


def _ifft_complex_pow2(values: tuple[complex, ...]) -> tuple[complex, ...]:
    """Inverse of :func:`_fft_complex_pow2` via forward-FFT-of-conjugate."""

    length = len(values)
    conjugated = tuple(value.conjugate() for value in values)
    transformed = _fft_complex_pow2(conjugated)
    return tuple(value.conjugate() / length for value in transformed)


def bluestein_dft(signal: tuple[float, ...]) -> tuple[complex, ...]:
    """Exact discrete Fourier transform of ``signal`` for an arbitrary length.

    The fixed-window Fourier-rhythm donor requires an exact 500-point FFT,
    which is not a power of two, so the existing radix-2 engine cannot be
    applied directly without changing the frequency bins.  Bluestein's
    algorithm rewrites an arbitrary-length DFT as a linear convolution
    computable with a power-of-two FFT, reproducing NumPy's ``fft`` exactly
    (up to floating-point rounding) with no new dependency.
    """

    n = len(signal)
    if n == 0:
        return ()
    if n == 1:
        return (complex(signal[0]),)

    padded_length = 1
    while padded_length < 2 * n - 1:
        padded_length <<= 1

    chirp = tuple(cmath.exp(-1j * math.pi * (index * index) / n) for index in range(n))

    forward = [0j] * padded_length
    for index in range(n):
        forward[index] = signal[index] * chirp[index]

    filter_sequence = [0j] * padded_length
    filter_sequence[0] = complex(1.0, 0.0)
    for index in range(1, n):
        value = chirp[index].conjugate()
        filter_sequence[index] = value
        filter_sequence[padded_length - index] = value

    transformed_signal = _fft_complex_pow2(tuple(forward))
    transformed_filter = _fft_complex_pow2(tuple(filter_sequence))
    convolved = _ifft_complex_pow2(
        tuple(
            left * right for left, right in zip(transformed_signal, transformed_filter, strict=True)
        )
    )
    return tuple(convolved[index] * chirp[index] for index in range(n))


@lru_cache(maxsize=4096)
def _fourier_scores(
    history: tuple[Draw, ...],
    window: int,
) -> dict[int, float]:
    """Compute donor-style period-alignment scores for numbers 1..38."""

    recent = _recent(history, window)
    size = len(recent)
    if size < 10:
        return {number: 0.0 for number in range(1, _POOL + 1)}

    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        raw = tuple(1.0 if number in row.numbers else 0.0 for row in recent)
        if sum(raw) < 2:
            scores[number] = 0.0
            continue
        mean = sum(raw) / size
        spectrum = _fft_power_spectrum(tuple(value - mean for value in raw))
        dominant_index = max(
            range(1, len(spectrum)),
            key=lambda index: (spectrum[index], -index),
        )
        period = size / dominant_index
        last_hit = max(index for index, value in enumerate(raw) if value)
        gap = (size - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)
    return scores


@lru_cache(maxsize=4096)
def _acb_scores(
    history: tuple[Draw, ...],
    window: int = _ACB_WINDOW,
) -> dict[int, float]:
    recent = _recent(history, window)
    count = len(recent)
    expected = count * _PICK / _POOL
    variance = count * (_PICK / _POOL) * (1.0 - (_PICK / _POOL))
    sigma = math.sqrt(variance) if variance > 0 else 1.0
    frequency = _frequency(history, window)
    return {number: (expected - frequency.get(number, 0)) / sigma for number in range(1, _POOL + 1)}


@lru_cache(maxsize=4096)
def _midfreq_fourier_fusion(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicket:
    midfreq = _midfreq_scores(history)
    fourier = _fourier_scores(history, _FOURIER_LONG_WINDOW)
    midfreq_ranked = sorted(
        range(1, _POOL + 1),
        key=lambda number: (-midfreq[number], number),
    )
    fourier_ranked = sorted(
        range(1, _POOL + 1),
        key=lambda number: (-fourier[number], number),
    )
    intersection = sorted(
        set(midfreq_ranked[:20]) & set(fourier_ranked[:20]),
        key=lambda number: (-(midfreq[number] + fourier[number]), number),
    )
    if len(intersection) < _PICK:
        remainder = [number for number in midfreq_ranked if number not in intersection]
        intersection.extend(remainder)
    return tuple(sorted(intersection[:_PICK]))


@lru_cache(maxsize=4096)
def _zonal_entropy_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    chaotic = _zone_entropy(history) > _ENTROPY_CHAOS_THRESHOLD
    if chaotic:
        return (_cold_ticket(history, _COLD_WINDOW), _hot_ticket(history, _ZONE_WINDOW))
    return (_hot_ticket(history, _ZONE_WINDOW), _cold_ticket(history, _COLD_WINDOW))


@lru_cache(maxsize=4096)
def _cold_complement_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (_cold_ticket(history, _COLD_WINDOW), _hot_ticket(history, _COLD_WINDOW))


@lru_cache(maxsize=4096)
def _midfreq_fourier_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _midfreq_fourier_fusion(history),
        _ranked_ticket(_fourier_scores(history, _FOURIER_LONG_WINDOW)),
    )


@lru_cache(maxsize=4096)
def _fourier30_markov30_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _weighted_recency_ticket(history, _MARKOV_WINDOW),
        _markov_ticket(history, _MARKOV_WINDOW),
    )


@lru_cache(maxsize=4096)
def _midfreq_fourier_mk_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _ranked_ticket(_midfreq_scores(history)),
        _ranked_ticket(_fourier_scores(history, _FOURIER_LONG_WINDOW)),
        _markov_ticket(history, _MARKOV_WINDOW),
    )


@lru_cache(maxsize=4096)
def _fourier_rhythm_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _ranked_ticket(_fourier_scores(history, _FOURIER_LONG_WINDOW)),
        _ranked_ticket(_fourier_scores(history, _FOURIER_SHORT_WINDOW)),
        _ranked_ticket(_acb_scores(history)),
    )


@lru_cache(maxsize=4096)
def _power_precision_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _midfreq_fourier_fusion(history),
        _cold_ticket(history, _COLD_WINDOW),
        _markov_ticket(history, _MARKOV_WINDOW),
    )


@lru_cache(maxsize=4096)
def _pp3_freqort_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _ranked_ticket(_midfreq_scores(history)),
        _ranked_ticket(_fourier_scores(history, _FOURIER_LONG_WINDOW)),
        _cold_ticket(history, _COLD_WINDOW),
        _markov_ticket(history, _MARKOV_WINDOW),
    )


_FOURIER_RHYTHM_WINDOW: Final = 500


@lru_cache(maxsize=4096)
def _fourier_rhythm_fixed_window_scores(
    history: tuple[Draw, ...],
) -> dict[int, float]:
    """Donor-exact period-alignment scores using a fixed, zero-padded window.

    Ported from the donor's ``tools/power_fourier_rhythm.py`` researcher
    (``fourier_rhythm_predict``/``detect_dominant_period``): every number's
    appearance bitstream occupies a *fixed*-length
    ``_FOURIER_RHYTHM_WINDOW``-slot array -- trailing slots stay zero when
    causal history is shorter than the window, exactly as the donor's
    ``np.zeros(window)`` bitstream does -- then gets detrended and
    transformed with a full complex DFT.  Only strictly positive frequency
    bins count (this excludes both the DC term and, for an even window, the
    Nyquist bin, matching NumPy's ``fftfreq`` sign convention exactly), and a
    number only scores when its dominant period falls strictly inside
    ``(2, window / 2)``, exactly as the donor gates it.  This is a distinct
    algorithm family from :func:`_fourier_scores`: that helper windows at
    the donor's actual (unpadded) length, already used by six of the eight
    prior Wave 1 strategies, but its FFT is a next-power-of-two zero-padded
    radix-2 transform -- a pre-existing, accepted approximation of the
    donor's exact-length rfft (it does not reproduce numpy's dominant-bin
    selection bit-for-bit).  This function needs a different property from
    that helper -- an exact match to the donor's *fixed* 500-slot window --
    which is why it uses the exact arbitrary-length :func:`bluestein_dft`
    instead of reusing :func:`_fourier_scores`.
    """

    window = _FOURIER_RHYTHM_WINDOW
    recent = _recent(history, window)
    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        bitstream = [0.0] * window
        for index, row in enumerate(recent):
            if number in row.numbers:
                bitstream[index] = 1.0
        if sum(bitstream) < 2:
            scores[number] = 0.0
            continue
        mean = sum(bitstream) / window
        spectrum = bluestein_dft(tuple(value - mean for value in bitstream))
        half = window // 2
        # Strictly positive frequency bins only: NumPy's even-length
        # fftfreq marks the Nyquist bin (index `half`) as negative, so the
        # donor's `xf > 0` filter keeps exactly indices 1..half-1.
        dominant_index = max(range(1, half), key=lambda index: (abs(spectrum[index]), -index))
        period = window / dominant_index
        if not (2 < period < window / 2):
            scores[number] = 0.0
            continue
        last_hit = max(index for index, value in enumerate(bitstream) if value)
        gap = (window - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)
    return scores


@lru_cache(maxsize=4096)
def _power_fourier_rhythm_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    """Two consecutive rank-chunks of the donor's single descending score list.

    The donor ranks all 38 numbers by score, descending, then slices the
    ranking into consecutive 6-number chunks (bet 1 = ranks 1-6, bet 2 =
    ranks 7-12) via ``numpy.argsort``.  Where many numbers tie at score 0.0
    (which numpy's unstable default sort resolves in an
    implementation-defined, version-dependent order that is not part of the
    donor's substantive algorithm), this port applies the same
    ascending-number tie-break every other Wave 1 strategy already uses.
    """

    scores = _fourier_rhythm_fixed_window_scores(history)
    ranked = sorted(range(1, _POOL + 1), key=lambda number: (-scores[number], number))
    return (
        tuple(sorted(ranked[0:_PICK])),
        tuple(sorted(ranked[_PICK : 2 * _PICK])),
    )


@lru_cache(maxsize=4096)
def _fourier_scores_exact(
    history: tuple[Draw, ...],
    window: int,
) -> dict[int, float]:
    """Donor-exact period-alignment scores at the causal window's own length.

    Ported bit-for-bit (up to floating-point rounding) from the donor's
    ``p128_wave2_phase2_adapters.py::_pl_fourier_scores``: ``np.fft.rfft``
    runs at ``w = len(recent)`` -- the *actual*, unpadded causal length --
    never at a padded power-of-two length.  Unlike :func:`_fourier_scores`
    (whose own FFT pads to the next power of two, a pre-existing accepted
    approximation kept as-is for the five sibling strategies that already
    ship with it), this helper reuses the exact arbitrary-length
    :func:`bluestein_dft` at that unpadded length and keeps only the
    one-sided bins ``0 .. size // 2`` NumPy's ``rfft`` would return, so its
    dominant-bin selection matches the donor's real FFT exactly rather than
    approximating it.
    """

    recent = _recent(history, window)
    size = len(recent)
    if size < 10:
        return {number: 0.0 for number in range(1, _POOL + 1)}

    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        raw = tuple(1.0 if number in row.numbers else 0.0 for row in recent)
        if sum(raw) < 2:
            scores[number] = 0.0
            continue
        mean = sum(raw) / size
        transform = bluestein_dft(tuple(value - mean for value in raw))
        power = tuple(
            value.real * value.real + value.imag * value.imag
            for value in transform[: size // 2 + 1]
        )
        if len(power) <= 1:
            scores[number] = 0.0
            continue
        dominant_index = max(range(1, len(power)), key=lambda index: (power[index], -index))
        period = size / dominant_index
        last_hit = max(index for index, value in enumerate(raw) if value)
        gap = (size - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)
    return scores


@lru_cache(maxsize=4096)
def _power_orthogonal_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    """Five orthogonal signals: MidFreq, Fourier500 (donor-exact), Cold, Markov30, ACB.

    Ported from the donor's ``p128_wave2_phase2_adapters.py::
    get_all_bets_power_orthogonal``, which composes the same building blocks
    already ported for ``pp3_freqort_4bet`` (MidFreq, Fourier500, Cold,
    Markov30) plus one ACB hedge ticket.  The Fourier ticket uses
    :func:`_fourier_scores_exact`, not :func:`_fourier_scores`: an
    independent Judge pass showed the latter's power-of-two-padded FFT does
    not reproduce the donor's exact-length ``rfft`` dominant-bin selection,
    so this strategy -- the only Wave 1 caller not already shipped against
    that approximation -- gets the exact port instead.
    """

    return (
        _ranked_ticket(_midfreq_scores(history)),
        _ranked_ticket(_fourier_scores_exact(history, _FOURIER_LONG_WINDOW)),
        _cold_ticket(history, _COLD_WINDOW),
        _markov_ticket(history, _MARKOV_WINDOW),
        _ranked_ticket(_acb_scores(history)),
    )
