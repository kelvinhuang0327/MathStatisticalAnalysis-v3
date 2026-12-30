"""計分對照一份逐條列出的達標表，不使用 msa.rules 的門檻寫法。"""

import random

import numpy as np
import pytest

from msa.groups import pack, pack_outcome
from msa.rules import RULES, mark

# （命中幾個、有沒有命中另外的號碼或第二區）→ 達標
OLD_B649 = {(6, False), (5, True), (5, False), (4, True), (4, False), (3, True), (3, False)}
P638 = {(6, True), (6, False), (5, True), (5, False), (4, True), (4, False),
        (3, True), (3, False), (2, True), (1, True)}  # fmt: skip
SUCCESS = {
    "B649-1": OLD_B649,
    "B649-2": OLD_B649 | {(2, True)},
    "P638-1": P638,
    "T539-1": {(5, False), (4, False), (3, False), (2, False)},
}


def pick_numbers(pick: random.Random, category: str) -> tuple[list[int], int | None]:
    if category == "T539":
        return pick.sample(range(1, 40), 5), None
    if category == "P638":
        return pick.sample(range(1, 39), 6), pick.randint(1, 8)
    return pick.sample(range(1, 50), 6), None


@pytest.mark.parametrize("rule", RULES)
def test_marks_match_the_written_table(rule: str) -> None:
    pick = random.Random(rule)
    category = RULES[rule].category
    seen: set[tuple[int, bool]] = set()
    for _ in range(300):
        drawn, second = pick_numbers(pick, category)
        if category == "B649":
            second = pick.choice([n for n in range(1, 50) if n not in drawn])
        groups, expected = [], []
        for _ in range(12):
            numbers, own_second = pick_numbers(pick, category)
            if pick.random() < 0.6:  # 多數組合刻意和結果重疊，少見的命中數才會出現
                keep = pick.sample(drawn, pick.randint(2, len(drawn)))
                extra = [second] if category == "B649" and pick.random() < 0.5 else []
                rest = [n for n in numbers if n not in keep and n not in extra]
                numbers = [*keep, *extra, *rest][: len(drawn)]
                if len(set(numbers)) < len(drawn):
                    continue
            hits = sum(n in drawn for n in numbers)
            second_hit = second in numbers if category == "B649" else own_second == second
            second_hit = second_hit and category != "T539"
            groups.append(pack(category, numbers, own_second))
            expected.append((hits, second_hit, (hits, second_hit) in SUCCESS[rule]))
            seen.add((hits, second_hit))
        found = mark(
            rule,
            np.array([groups], dtype=np.uint64),
            np.array([pack_outcome(category, drawn, second)], dtype=np.uint64),
        )
        assert list(zip(*(part[0].tolist() for part in found), strict=True)) == expected
    assert seen >= SUCCESS[rule] | {(0, False), (1, False)}
