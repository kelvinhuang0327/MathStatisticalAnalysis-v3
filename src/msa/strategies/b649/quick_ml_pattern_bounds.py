"""Research identity for the Quick ML historical-pattern bounds candidate.

The candidate has the same scoring and ticket semantics as the existing
corrected successor, with its own identity and independent replay evidence.
It leaves the frozen v0.1 parent unchanged.
"""

from __future__ import annotations

from msa.strategies.b649.quickml_corrected_successor import BigLottoQuickMlCorrectedSuccessorAdapter
from msa.strategies.base import LotteryType


class BigLottoQuickMlPatternBoundsAdapter(BigLottoQuickMlCorrectedSuccessorAdapter):
    """Two-ticket research candidate; input history must precede the target."""

    strategy_id = "research_biglotto__quick_ml_pattern_bounds_v1"
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
