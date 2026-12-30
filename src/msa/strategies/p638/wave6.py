"""POWER_LOTTO Wave 6: BigLotto Batch-15 cross-lottery closure.

The upstream BigLotto catalog grew from 59 to 68 descriptors.  Waves 3--5
already covered the portable portion of the first 59; this wave adds the nine
new deterministic Batch-15 identities.  Their pool/pick math is bound to the
POWER_LOTTO first-zone GameSpec, and the existing ``P638StrategySpec`` remains
the sole owner of second-zone prediction and complete-ticket validation.

Two donor-native closures stay explicit: zone-momentum may return no legal
ticket on a low-diversity causal history, and DM-DMS may return only one of its
two selected tickets when one audited producer closes.  Neither case is
padded or silently reclassified as a successful prediction.
"""

from __future__ import annotations

from collections.abc import Callable

from msa.strategies.base import Draw
from msa.strategies.shared.b649_batch15_cross_lottery_core import (
    POWERLOTTO_GAME,
    NumberHistory,
    TargetGameSpec,
    Ticket,
    cold_hunter_predict,
    gap_pressure_predict,
    moderate_rank_predict,
    pure_cold_predict,
    rebound_aware_predict,
    short_window_deviation_predict,
    validate_ticket,
    zone_momentum_candidate,
)
from msa.strategies.shared.p638_wave1 import P638FirstZoneTicketSet


def _number_history(history: tuple[Draw, ...]) -> NumberHistory:
    return tuple(row.numbers for row in history)


def _single(
    predictor: Callable[[NumberHistory, TargetGameSpec], Ticket],
    history: tuple[Draw, ...],
) -> P638FirstZoneTicketSet:
    candidate = predictor(_number_history(history), POWERLOTTO_GAME)
    if type(candidate) is not tuple or len(candidate) != POWERLOTTO_GAME.pick_count:
        # An empty portfolio means the source produced no ticket for this period.
        return ()
    return (validate_ticket(candidate, POWERLOTTO_GAME, "P638 Batch-15 output"),)


def cold_hunter(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(cold_hunter_predict, history)


def short_window_deviation(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(short_window_deviation_predict, history)


def rebound_aware(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(rebound_aware_predict, history)


def zone_momentum(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(zone_momentum_candidate, history)


def pure_cold(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(pure_cold_predict, history)


def moderate_rank(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(moderate_rank_predict, history)


def gap_pressure(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _single(gap_pressure_predict, history)
