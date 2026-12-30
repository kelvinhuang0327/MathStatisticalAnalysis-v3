"""Source-exact POWER_LOTTO successors for five padded-FFT Wave 1 ports.

The existing Wave 1 identities keep their historical predictors and
fingerprints. These new identities only replace the Fourier scoring call
with the exact-length DFT helper already used by the orthogonal strategy.
"""

from __future__ import annotations

from functools import lru_cache

from msa.strategies.shared import p638_wave1 as wave1

Draw = wave1.Draw


P638FirstZoneTicketSet = wave1.P638FirstZoneTicketSet


@lru_cache(maxsize=4096)
def _midfreq_fourier_fusion_source_fft(
    history: tuple[Draw, ...],
    *,
    rank_by_combined_score: bool,
) -> tuple[int, ...]:
    midfreq = wave1._midfreq_scores(history)
    fourier = wave1._fourier_scores_exact(history, wave1._FOURIER_LONG_WINDOW)
    midfreq_ranked = sorted(range(1, 39), key=lambda number: (-midfreq[number], number))
    fourier_ranked = sorted(range(1, 39), key=lambda number: (-fourier[number], number))
    intersection_candidates = set(midfreq_ranked[:20]) & set(fourier_ranked[:20])
    if rank_by_combined_score:
        intersection = sorted(
            intersection_candidates,
            key=lambda number: -(midfreq[number] + fourier[number]),
        )
    else:
        intersection = sorted(
            intersection_candidates,
            key=lambda number: (-midfreq[number], number),
        )
    if len(intersection) < 6:
        intersection.extend(number for number in midfreq_ranked if number not in intersection)
    return tuple(sorted(intersection[:6]))


@lru_cache(maxsize=4096)
def _midfreq_fourier_source_fft_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _midfreq_fourier_fusion_source_fft(history, rank_by_combined_score=True),
        wave1._ranked_ticket(wave1._fourier_scores_exact(history, wave1._FOURIER_LONG_WINDOW)),
    )


@lru_cache(maxsize=4096)
def _midfreq_fourier_mk_source_fft_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        wave1._ranked_ticket(wave1._midfreq_scores(history)),
        wave1._ranked_ticket(wave1._fourier_scores_exact(history, wave1._FOURIER_LONG_WINDOW)),
        wave1._markov_ticket(history, wave1._MARKOV_WINDOW),
    )


@lru_cache(maxsize=4096)
def _fourier_rhythm_source_fft_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        wave1._ranked_ticket(wave1._fourier_scores_exact(history, wave1._FOURIER_LONG_WINDOW)),
        wave1._ranked_ticket(wave1._fourier_scores_exact(history, wave1._FOURIER_SHORT_WINDOW)),
        wave1._ranked_ticket(wave1._acb_scores(history)),
    )


@lru_cache(maxsize=4096)
def _power_precision_source_fft_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        _midfreq_fourier_fusion_source_fft(history, rank_by_combined_score=False),
        wave1._cold_ticket(history, wave1._COLD_WINDOW),
        wave1._markov_ticket(history, wave1._MARKOV_WINDOW),
    )


@lru_cache(maxsize=4096)
def _pp3_freqort_source_fft_tickets(
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    return (
        wave1._ranked_ticket(wave1._midfreq_scores(history)),
        wave1._ranked_ticket(wave1._fourier_scores_exact(history, wave1._FOURIER_LONG_WINDOW)),
        wave1._cold_ticket(history, wave1._COLD_WINDOW),
        wave1._markov_ticket(history, wave1._MARKOV_WINDOW),
    )
