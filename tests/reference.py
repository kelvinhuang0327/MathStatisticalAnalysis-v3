"""獨立的核對程式：不使用 msa 的任何程式，照規則的字面意思把每一種可能的結果列出來數。

msa.chance 是反過來數「都沒達標」的取法；這裡直接逐一判斷有沒有達標，兩邊寫法完全不同。
"""

from collections.abc import Sequence
from fractions import Fraction
from functools import cache
from itertools import combinations
from math import comb

import numpy as np

type Group = tuple[tuple[int, ...], int | None]
SHAPES = {"B649": (49, 6, 43), "P638": (38, 6, 8), "T539": (39, 5, 1)}


def outcomes(category: str) -> int:
    pool, size, second = SHAPES[category]
    return comb(pool, size) * second


@cache
def draws(pool: int, size: int) -> tuple[np.ndarray, ...]:
    """全部可能的開出號碼，每列一種；依最小的號碼分批。"""
    batches = []
    for first in range(1, pool - size + 2):
        rest = np.fromiter(
            (n for c in combinations(range(first + 1, pool + 1), size - 1) for n in c),
            dtype=np.int8,
        ).reshape(-1, size - 1)
        batches.append(np.hstack([np.full((len(rest), 1), first, dtype=np.int8), rest]))
    return tuple(batches)


def count(category: str, groups: Sequence[Group]) -> dict[str, int]:
    """每一條規則下，至少一組達標的結果有幾種。"""
    pool, size, _ = SHAPES[category]
    total = {f"{category}-1": 0} | ({"B649-2": 0} if category == "B649" else {})
    for drawn in draws(pool, size):
        hits = [np.isin(drawn, numbers).sum(axis=1) for numbers, _ in groups]
        if category == "T539":
            total["T539-1"] += int(np.any([h >= 2 for h in hits], axis=0).sum())
            continue
        three = np.any([h >= 3 for h in hits], axis=0)
        # 每一種「另外的號碼」或「第二區」各看一次有沒有達標。
        for second in range(1, 50 if category == "B649" else 9):
            won = three.copy()
            for (numbers, chosen), h in zip(groups, hits, strict=True):
                if category == "P638" and second == chosen:
                    won |= h >= 1
                if category == "B649" and second in numbers:
                    won |= h == 2
            if category == "P638":
                total["P638-1"] += int(won.sum())
                continue
            possible = ~(drawn == second).any(axis=1)  # 不會和前六個重複
            total["B649-1"] += int((three & possible).sum())
            total["B649-2"] += int((won & possible).sum())
    return total


# 單獨一組的達標結果數，由上面的 count 逐一數出；test_chance 會重新數一次核對。
SINGLE = {"B649-1": 11206832, "B649-2": 18611432, "P638-1": 2602320, "T539-1": 65621}


def random_baseline(rules: Sequence[str], groups: int) -> Fraction:
    """逐期算「每組都沒達標」的機率，再取平均。"""
    total = Fraction()
    for rule in rules:
        missed = Fraction(1)
        for _ in range(groups):
            missed *= 1 - Fraction(SINGLE[rule], outcomes(rule[:4]))
        total += 1 - missed
    return total / len(rules)
