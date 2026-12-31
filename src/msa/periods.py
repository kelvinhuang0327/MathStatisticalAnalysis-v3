"""每一期屬於哪一段。期號是「年份 × 1000000 + 序號」，可以直接比大小。"""

from datetime import date, datetime, timedelta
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


CUTOFF = "T20:00:00+08:00"
"""每期的截止時間。實際結果在晚上八點半公布，提早半小時才不會有爭議。"""

_WEEKDAYS = {"B649": {1, 4}, "P638": {0, 3}, "T539": {0, 1, 2, 3, 4, 5}}  # 星期一是 0


def following(category: str, period: int, day: str) -> tuple[int, str]:
    """某一期之後的下一期：（期號、預定日期）。跨年時期號從新一年的 1 開始。

    春節加開時，實際日期會和預定的不同，期號仍然相同。
    """
    later = date.fromisoformat(day) + timedelta(1)
    while later.weekday() not in _WEEKDAYS[category]:
        later += timedelta(1)
    first = (later.year - 1911) * 1_000_000 + 1
    return max(period + 1, first), later.isoformat()


def closes_at(day: str) -> datetime:
    return datetime.fromisoformat(day + CUTOFF)
