"""DAILY_539 target-native wrappers for the BigLotto Batch-15 producers.

The nine identities in this module keep their BigLotto donor identity in
provenance, but their bounds are the DAILY_539 5-of-39 rule contract.  The
shared pure core does not know about ``CausalDrawRow`` or external state; this
module owns the exact history, output, lottery-type, and native-portfolio
validation required by the T539 runner.

The target-native zone-momentum selector is still checked for the donor's
short-output closure, although DAILY_539's five zones normally yield five
numbers.  The DM-DMS selector can emit fewer than two tickets when one of its
audited producers closes.  Both outcomes are surfaced as typed source-native
closures; no padding is invented.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from msa.strategies.base import (
    BetAdapter,
    Draw,
    LotteryType,
    PortfolioBetAdapter,
    SourceNativePortfolioClosure,
)
from msa.strategies.shared.b649_batch15_cross_lottery_core import (
    DAILY539_GAME,
    NumberHistory,
    TargetGameSpec,
    Ticket,
    cold_hunter_predict,
    dm_dms_tickets,
    dms_solo_ticket,
    gap_pressure_predict,
    moderate_rank_predict,
    pure_cold_predict,
    rebound_aware_predict,
    short_window_deviation_predict,
    zone_momentum_candidate,
)


def _number_history(history: tuple[Draw, ...]) -> NumberHistory:
    return tuple(row.numbers for row in history)


class _Daily539Batch15SingleAdapter(BetAdapter):
    min_history = 1
    _predictor: ClassVar[Callable[[NumberHistory, TargetGameSpec], Ticket]]

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        ticket = type(self)._predictor(_number_history(history), DAILY539_GAME)
        if len(ticket) != DAILY539_GAME.pick_count:
            raise SourceNativePortfolioClosure(
                strategy_id=self.strategy_id, expected_ticket_count=1, actual_ticket_count=0
            )
        return ticket


class Daily539BigLottoColdHunterAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_cold_hunter_1bet"
    _predictor = cold_hunter_predict


class Daily539BigLottoShortWindowDeviationAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_short_window_deviation_1bet"
    _predictor = short_window_deviation_predict


class Daily539BigLottoReboundAwareAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_rebound_aware_1bet"
    _predictor = rebound_aware_predict


class Daily539BigLottoZoneMomentumAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_zone_momentum_1bet"
    _predictor = zone_momentum_candidate


class Daily539BigLottoPureColdAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_pure_cold_1bet"
    _predictor = pure_cold_predict


class Daily539BigLottoModerateRankAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_moderate_rank_1bet"
    _predictor = moderate_rank_predict


class Daily539BigLottoGapPressureAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_gap_pressure_1bet"
    _predictor = gap_pressure_predict


class Daily539BigLottoDmDmsAdapter(PortfolioBetAdapter):
    """Native two-ticket DM-DMS portfolio with donor-faithful closure."""

    strategy_id = "t539_biglotto_dm_dms_2bet"
    min_history = 1
    native_ticket_count = 2

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        tickets = dm_dms_tickets(_number_history(history), DAILY539_GAME)
        if len(tickets) != self.native_ticket_count:
            raise SourceNativePortfolioClosure(
                strategy_id=self.strategy_id,
                expected_ticket_count=self.native_ticket_count,
                actual_ticket_count=len(tickets),
            )
        return tickets


class Daily539BigLottoDmsAdapter(_Daily539Batch15SingleAdapter):
    strategy_id = "t539_biglotto_dms_1bet"
    _predictor = dms_solo_ticket
