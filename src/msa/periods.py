"""每一期屬於哪一段。期號是「年份 × 1000000 + 序號」，可以直接比大小。"""

from enum import StrEnum
from typing import NamedTuple


class Phase(StrEnum):
    SELECTION = "挑選期"
    HOLDOUT = "保留期"
    GAP = "空窗期"
    AFTER = "切換後"


SEALED = frozenset({Phase.HOLDOUT, Phase.GAP})
"""這兩段的成績不計算、不存放、不顯示。"""


class Boundaries(NamedTuple):
    first: int
    selection_end: int
    holdout_end: int
    gap_end: int


# 資料庫的 period 表也依這些數字分段。換保留期時，資料庫要一起重建那張表。
BOUNDARIES = {
    "B649": Boundaries(96000001, 115000011, 115000111, 115000112),
    "P638": Boundaries(97000001, 114000065, 115000061, 115000098),
    "T539": Boundaries(96000001, 115000102, 115000202, 115000296),
}


def phase(category: str, period: int) -> Phase:
    bounds = BOUNDARIES[category]
    if period < bounds.first:
        raise ValueError(f"{category} 沒有第 {period} 期")
    if period <= bounds.selection_end:
        return Phase.SELECTION
    if period <= bounds.holdout_end:
        return Phase.HOLDOUT
    return Phase.GAP if period <= bounds.gap_end else Phase.AFTER
