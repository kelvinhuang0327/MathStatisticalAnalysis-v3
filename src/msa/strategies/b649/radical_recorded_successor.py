"""Outcome-informed radical rule, restricted to after its recorded source date.

The frozen rule remains available as historical evidence under its old identity.
This successor has a new identity and refuses targets on or before the earliest
recorded Git introduction date. The Git timestamp is evidence, not proof of
the full design lineage; this successor does not claim a predictive advantage.
"""

from __future__ import annotations

from datetime import date

from msa.strategies.b649.source_wave31 import (
    RADICAL_PREDICT_METHOD_ID,
    LegacyHistoryDraw,
    LegacySourceNativeWave31Request,
    generate_legacy_source_native_wave31_portfolio,
)
from msa.strategies.base import (
    BetAdapter,
    Draw,
    LotteryType,
    Numbers,
    RejectPrediction,
    Target,
    checked,
)

RECORDED_DESIGN_DATE = date(2026, 2, 24)


class BigLottoRecordedRadicalSuccessor(BetAdapter):
    strategy_id = "research_biglotto__radical_recorded_causal_successor_v1"
    min_history = 1
    native_ticket_count = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def pick(
        self, history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        if date.fromisoformat(target.date) <= RECORDED_DESIGN_DATE:
            raise RejectPrediction("target precedes recorded design availability")
        return (
            checked(self._ticket(self.rows(history), target.draw), self.strategy_id, lottery_type),
        )

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> Numbers:
        return self._ticket(history, "0")

    @staticmethod
    def _ticket(history: tuple[Draw, ...], target_number: str) -> Numbers:
        request = LegacySourceNativeWave31Request(
            legacy_method_id=RADICAL_PREDICT_METHOD_ID,
            target_draw_number=target_number,
            history=tuple(LegacyHistoryDraw(row.draw, row.numbers) for row in history),
        )
        return generate_legacy_source_native_wave31_portfolio(request).tickets[0]
