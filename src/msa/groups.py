"""一組號碼的存法：8 個位元組。號碼 n 佔第 n−1 個位元，第二區放在最高的位元組。"""

from collections.abc import Iterable
from typing import NamedTuple

SECOND_SHIFT = 56
_FIRST = (1 << SECOND_SHIFT) - 1


class Shape(NamedTuple):
    pool: int
    size: int
    second_pool: int  # 組合自己有沒有第二區；沒有就是 0
    outcome_second_pool: int  # 實際結果有沒有另外一個號碼


SHAPES = {
    "B649": Shape(49, 6, 0, 49),
    "P638": Shape(38, 6, 8, 8),
    "T539": Shape(39, 5, 0, 0),
}


def _pack(category: str, numbers: Iterable[int], second: int | None, second_pool: int) -> int:
    shape = SHAPES[category]
    mask = count = 0
    for number in numbers:
        if type(number) is not int or not 1 <= number <= shape.pool:
            raise ValueError(f"{category} 的號碼必須是 1 到 {shape.pool}：{number!r}")
        mask |= 1 << (number - 1)
        count += 1
    if count != shape.size or mask.bit_count() != shape.size:
        raise ValueError(f"{category} 一組要有 {shape.size} 個不同的號碼")
    if not second_pool:
        if second is not None:
            raise ValueError(f"{category} 沒有第二區")
        return mask
    if type(second) is not int or not 1 <= second <= second_pool:
        raise ValueError(f"{category} 的第二區必須是 1 到 {second_pool}：{second!r}")
    return mask | second << SECOND_SHIFT


def pack(category: str, numbers: Iterable[int], second: int | None = None) -> int:
    return _pack(category, numbers, second, SHAPES[category].second_pool)


def pack_outcome(category: str, numbers: Iterable[int], second: int | None = None) -> int:
    """實際結果。B649 另外開出的那個號碼不能和前六個重複。"""
    value = _pack(category, numbers, second, SHAPES[category].outcome_second_pool)
    if category == "B649" and value >> (value >> SECOND_SHIFT) - 1 & 1:
        raise ValueError("B649 另外的號碼和前六個重複")
    return value


def first_zone(value: int) -> int:
    return value & _FIRST


def second_zone(value: int) -> int | None:
    return value >> SECOND_SHIFT or None


def unpack(value: int) -> tuple[tuple[int, ...], int | None]:
    first = first_zone(value)
    numbers = tuple(n + 1 for n in range(SECOND_SHIFT) if first >> n & 1)
    return numbers, second_zone(value)


def is_valid(category: str, value: int) -> bool:
    try:
        return pack(category, *unpack(value)) == value
    except ValueError:
        return False
