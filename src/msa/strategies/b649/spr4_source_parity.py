"""Source-parity successor for the optimized ensemble."""

from __future__ import annotations

from msa.strategies.b649.wave4 import _unified_optimized_ensemble_ticket
from msa.strategies.base import Draw, LotteryType, PortfolioBetAdapter

OPTIMIZED_ENSEMBLE_SOURCE_PARITY_ID = (
    "legacy_biglotto__optimized_ensemble__e05e0fde22d7__source_parity_v1"
)


class BigLottoOptimizedEnsembleSourceParityAdapter(PortfolioBetAdapter):
    """Original call-site's newest-first, 200-draw input order."""

    strategy_id = OPTIMIZED_ENSEMBLE_SOURCE_PARITY_ID
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = 1

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        del lottery_type
        ordered_history = tuple(reversed(history[-200:]))
        return (_unified_optimized_ensemble_ticket(ordered_history),)
