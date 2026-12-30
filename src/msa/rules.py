"""達標規則與逐組計分。只要有一組達標，這一期就算成功。

已經存進資料庫的期次，適用哪一條規則由 period 表決定；還沒有結果的下一期用 rule_for。
"""

from typing import NamedTuple

import numpy as np
import numpy.typing as npt

from msa.groups import SECOND_SHIFT

type Groups = npt.NDArray[np.uint64]

B649_WIDENED_AT = 103000081
"""B649 從這一期起，「2 個加上另外的號碼」也算達標。"""


class Rule(NamedTuple):
    category: str
    hits: int  # 命中這麼多個就達標
    second_hits: int  # 同時命中另外的號碼或第二區時，命中這麼多個就達標


RULES = {
    "B649-1": Rule("B649", 3, 3),
    "B649-2": Rule("B649", 3, 2),
    "P638-1": Rule("P638", 3, 1),
    "T539-1": Rule("T539", 2, 2),
}


def rule_for(category: str, period: int) -> str:
    return "B649-2" if category == "B649" and period >= B649_WIDENED_AT else f"{category}-1"


class Marks(NamedTuple):
    hits: npt.NDArray[np.uint8]
    second_hit: npt.NDArray[np.bool_]
    success: npt.NDArray[np.bool_]


def mark(rule: str, groups: Groups, outcomes: Groups) -> Marks:
    """逐組計分。groups 每列一期、每欄一組；outcomes 每期一個實際結果。"""
    category, needed, second_needed = RULES[rule]
    actual = outcomes.reshape(-1, 1)
    first = np.uint64((1 << SECOND_SHIFT) - 1)
    hits = np.bitwise_count(groups & actual & first)
    second = actual >> np.uint64(SECOND_SHIFT)
    if category == "B649":  # 另外的號碼和前六個同一個範圍，看組合裡有沒有它
        second_hit = (groups >> (second - np.uint64(1)) & np.uint64(1)).astype(bool)
    elif category == "P638":
        second_hit = groups >> np.uint64(SECOND_SHIFT) == second
    else:
        second_hit = np.zeros(hits.shape, dtype=bool)
    return Marks(hits, second_hit, (hits >= needed) | (second_hit & (hits >= second_needed)))
