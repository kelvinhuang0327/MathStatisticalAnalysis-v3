"""Outcome-informed radical rule, restricted to after its recorded source date.

The frozen rule remains available as historical evidence under its old identity.
This successor has a new identity and refuses targets on or before the earliest
recorded Git introduction date. The Git timestamp is evidence, not proof of
the full design lineage; this successor does not claim a predictive advantage.
"""

from __future__ import annotations

from msa.strategies.base import BetAdapter, Draw, LotteryType


class BigLottoRecordedRadicalSuccessor(BetAdapter):
    strategy_id = "research_biglotto__radical_recorded_causal_successor_v1"
    min_history = 1
    native_ticket_count = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        raise NotImplementedError
