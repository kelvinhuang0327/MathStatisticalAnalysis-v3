"""Faithful ports of four frozen BIG_LOTTO history-native methods."""

from __future__ import annotations

from dataclasses import dataclass

from msa.strategies.base import Numbers as Ticket


def _legacy_numpy_argsort(values: list[float]) -> list[int]:
    """Port NumPy's legacy float64 indirect introsort for small arrays."""

    indices = list(range(len(values)))
    if len(indices) < 2:
        return indices
    stack: list[tuple[int, int, int]] = []
    lower = 0
    upper = len(indices) - 1
    depth = (len(indices).bit_length() - 1) * 2
    while True:
        if depth < 0:
            raise AssertionError("unexpected introsort heap fallback")
        while upper - lower > 15:
            middle = lower + ((upper - lower) >> 1)
            if values[indices[middle]] < values[indices[lower]]:
                indices[middle], indices[lower] = (
                    indices[lower],
                    indices[middle],
                )
            if values[indices[upper]] < values[indices[middle]]:
                indices[upper], indices[middle] = (
                    indices[middle],
                    indices[upper],
                )
            if values[indices[middle]] < values[indices[lower]]:
                indices[middle], indices[lower] = (
                    indices[lower],
                    indices[middle],
                )
            pivot = values[indices[middle]]
            left = lower
            right = upper - 1
            indices[middle], indices[right] = indices[right], indices[middle]
            while True:
                left += 1
                while values[indices[left]] < pivot:
                    left += 1
                right -= 1
                while pivot < values[indices[right]]:
                    right -= 1
                if left >= right:
                    break
                indices[left], indices[right] = indices[right], indices[left]
            pivot_slot = upper - 1
            indices[left], indices[pivot_slot] = (
                indices[pivot_slot],
                indices[left],
            )
            depth -= 1
            if left - lower < upper - left:
                stack.append((left + 1, upper, depth))
                upper = left - 1
            else:
                stack.append((lower, left - 1, depth))
                lower = left + 1

        for position in range(lower + 1, upper + 1):
            value_index = indices[position]
            cursor = position
            previous = position - 1
            while cursor > lower and values[value_index] < values[indices[previous]]:
                indices[cursor] = indices[previous]
                cursor -= 1
                previous -= 1
            indices[cursor] = value_index
        if not stack:
            break
        lower, upper, depth = stack.pop()
    return indices


def legacy_numpy_argsort(values: list[float]) -> list[int]:
    """Expose the frozen NumPy-2.0 indirect ordering used by legacy ports."""

    return _legacy_numpy_argsort(values)


@dataclass(frozen=True, slots=True)
class LegacyHistoryDraw:
    draw_number: str
    numbers: Ticket
