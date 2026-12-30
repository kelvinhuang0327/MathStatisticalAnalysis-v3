"""Causal conditional-cooccurrence BigLotto multi-ticket candidate batch R1.

This module freezes one history-only source-ticket universe based on
same-draw co-occurrence conditional on the most recent completed draw.  It
combines that source with the three frozen candidate-set constructors at the
three native portfolio budgets.  It has no outcome access, fitted parameters,
randomness, I/O, or production catalog registration.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice
from typing import Final, cast

type HistoryDraw = tuple[int, int, int, int, int, int]


type HistoryInput = Sequence[object] | Iterable[object]


PICK_COUNT: Final[int] = 6


NUMBER_DOMAIN: Final[tuple[int, int]] = (1, 49)


SOURCE_WINDOWS: Final[tuple[int, int, int]] = (50, 300, 750)


MINIMUM_HISTORY: Final[int] = 751


TOP_NUMBER_COUNT: Final[int] = 10


class InsufficientHistoryError(ValueError):
    """Raised when fewer than the preregistered 751 prior draws are available."""


@dataclass(frozen=True, slots=True)
class WindowRanking:
    """Exact conditional-cooccurrence details and ranks for one window."""

    WINDOW: int
    ANCHOR_DRAW: HistoryDraw
    ESTIMATION_DRAW_COUNT: int
    OCCURRENCES: tuple[int, ...]
    PAIR_COUNTS: tuple[tuple[int, ...], ...]
    CONTRIBUTIONS: tuple[tuple[Fraction, ...], ...]
    SCORES: tuple[Fraction, ...]
    ORDERED_NUMBERS: tuple[int, ...]
    POSITIONS: tuple[int, ...]
    NORMALIZED_RANKS: tuple[Fraction, ...]

    def score(self, number: int) -> Fraction:
        _validate_number(number)
        return self.SCORES[number - 1]

    def normalized_rank(self, number: int) -> Fraction:
        _validate_number(number)
        return self.NORMALIZED_RANKS[number - 1]


@dataclass(frozen=True, slots=True)
class FusedNumberRanking:
    """Three-window fusion with exact rational ranks and robustness values."""

    ORDERED_NUMBERS: tuple[int, ...]
    MEAN_RANKS: tuple[Fraction, ...]
    ROBUSTNESS: tuple[tuple[Fraction, Fraction, Fraction], ...]
    WINDOW_RANKINGS: tuple[WindowRanking, ...]

    @property
    def TOP_NUMBERS(self) -> tuple[int, ...]:
        return self.ORDERED_NUMBERS[:TOP_NUMBER_COUNT]


def _validate_number(number: int) -> None:
    if type(number) is not int or not NUMBER_DOMAIN[0] <= number <= NUMBER_DOMAIN[1]:
        raise ValueError(f"number must be an integer in {NUMBER_DOMAIN[0]}..{NUMBER_DOMAIN[1]}")


def _validate_target_index(target_index: int) -> None:
    if type(target_index) is not int or target_index < 0:
        raise ValueError("target_index must be a non-negative integer")


def _read_history_prefix(history: HistoryInput, target_index: int) -> tuple[object, ...]:
    _validate_target_index(target_index)
    try:
        if isinstance(history, Sequence):
            if target_index > len(history):
                raise ValueError("target_index must not exceed history length")
            return tuple(history[:target_index])

        prefix = tuple(islice(iter(history), target_index))
        if len(prefix) != target_index:
            raise ValueError("target_index must not exceed history length")
        return prefix
    except ValueError:
        raise
    except (TypeError, IndexError) as error:
        raise ValueError("history must be a finite chronological sequence of draws") from error


def _validate_draw(raw_draw: object, draw_index: int) -> HistoryDraw:
    try:
        values: tuple[object, ...] = tuple(cast(Iterable[object], raw_draw))
    except TypeError as error:
        raise ValueError(f"history[{draw_index}] must contain exactly six integers") from error

    if len(values) != PICK_COUNT:
        raise ValueError(f"history[{draw_index}] must contain exactly {PICK_COUNT} numbers")

    numbers: list[int] = []
    for position, raw_number in enumerate(values):
        if type(raw_number) is not int:
            raise ValueError(f"history[{draw_index}][{position}] must be an integer")
        if not NUMBER_DOMAIN[0] <= raw_number <= NUMBER_DOMAIN[1]:
            raise ValueError(
                f"history[{draw_index}][{position}] must be in "
                f"{NUMBER_DOMAIN[0]}..{NUMBER_DOMAIN[1]}"
            )
        numbers.append(raw_number)

    if len(set(numbers)) != PICK_COUNT:
        raise ValueError(f"history[{draw_index}] must contain six unique numbers")
    return cast(HistoryDraw, tuple(numbers))


def validate_prior_history(history: HistoryInput, target_index: int) -> tuple[HistoryDraw, ...]:
    """Return a validated immutable copy of only the strictly prior history."""

    raw_prefix = _read_history_prefix(history, target_index)
    if len(raw_prefix) < MINIMUM_HISTORY:
        raise InsufficientHistoryError(
            f"insufficient history: target_index provides {len(raw_prefix)} prior draws; "
            f"at least {MINIMUM_HISTORY} are required"
        )
    return tuple(_validate_draw(raw_draw, index) for index, raw_draw in enumerate(raw_prefix))


def _validate_window(window: int) -> None:
    if type(window) is not int or window not in SOURCE_WINDOWS:
        raise ValueError(f"window must be one of {SOURCE_WINDOWS}")


def _rank_validated_window(prior_history: tuple[HistoryDraw, ...], window: int) -> WindowRanking:
    _validate_window(window)
    if len(prior_history) < MINIMUM_HISTORY:
        raise InsufficientHistoryError(
            f"window {window} requires at least {MINIMUM_HISTORY} prior draws"
        )

    anchor_draw = prior_history[-1]
    estimation_draws = prior_history[-1 - window : -1]
    if len(estimation_draws) != window:
        raise InsufficientHistoryError(
            f"window {window} requires {window} draws strictly before the anchor"
        )

    occurrences = [0] * (NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
    pair_counts = [
        [0] * (NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
        for _ in range(NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
    ]
    anchor_numbers = frozenset(anchor_draw)

    for raw_draw in estimation_draws:
        draw_numbers = frozenset(raw_draw)
        for anchor_number in anchor_numbers:
            if anchor_number not in draw_numbers:
                continue
            occurrences[anchor_number - 1] += 1
            for candidate_number in draw_numbers:
                if candidate_number != anchor_number:
                    pair_counts[anchor_number - 1][candidate_number - 1] += 1

    contributions = [
        [Fraction(0, 1)] * (NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
        for _ in range(NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
    ]
    scores = [Fraction(0, 1)] * (NUMBER_DOMAIN[1] - NUMBER_DOMAIN[0] + 1)
    for anchor_number in anchor_numbers:
        denominator = occurrences[anchor_number - 1]
        for candidate_number in range(NUMBER_DOMAIN[0], NUMBER_DOMAIN[1] + 1):
            if candidate_number == anchor_number or denominator == 0:
                continue
            contribution = Fraction(
                pair_counts[anchor_number - 1][candidate_number - 1], denominator
            )
            contributions[anchor_number - 1][candidate_number - 1] = contribution
            scores[candidate_number - 1] += contribution

    ordered_numbers = tuple(
        sorted(
            range(NUMBER_DOMAIN[0], NUMBER_DOMAIN[1] + 1),
            key=lambda number: (-scores[number - 1], number),
        )
    )
    positions = [0] * len(scores)
    normalized_ranks: list[Fraction] = [Fraction(0, 1)] * len(scores)
    for position, number in enumerate(ordered_numbers, start=1):
        positions[number - 1] = position
        normalized_ranks[number - 1] = Fraction(49 - position, 48)

    return WindowRanking(
        WINDOW=window,
        ANCHOR_DRAW=anchor_draw,
        ESTIMATION_DRAW_COUNT=len(estimation_draws),
        OCCURRENCES=tuple(occurrences),
        PAIR_COUNTS=tuple(tuple(row) for row in pair_counts),
        CONTRIBUTIONS=tuple(tuple(row) for row in contributions),
        SCORES=tuple(scores),
        ORDERED_NUMBERS=ordered_numbers,
        POSITIONS=tuple(positions),
        NORMALIZED_RANKS=tuple(normalized_ranks),
    )


def calculate_window_rankings(
    history: HistoryInput, target_index: int
) -> tuple[WindowRanking, WindowRanking, WindowRanking]:
    """Calculate the exact 50/300/750 conditional-cooccurrence rankings."""

    prior_history = validate_prior_history(history, target_index)
    rankings = tuple(_rank_validated_window(prior_history, window) for window in SOURCE_WINDOWS)
    return cast(tuple[WindowRanking, WindowRanking, WindowRanking], rankings)


def fuse_window_rankings(
    window_rankings: Sequence[WindowRanking],
) -> FusedNumberRanking:
    """Fuse the three window rankings with equal exact rational weight."""

    if tuple(ranking.WINDOW for ranking in window_rankings) != SOURCE_WINDOWS:
        raise ValueError(f"window_rankings must contain windows in order {SOURCE_WINDOWS}")

    mean_ranks: list[Fraction] = []
    robustness: list[tuple[Fraction, Fraction, Fraction]] = []
    for number in range(NUMBER_DOMAIN[0], NUMBER_DOMAIN[1] + 1):
        ranks = tuple(ranking.normalized_rank(number) for ranking in window_rankings)
        mean_ranks.append(sum(ranks, Fraction(0, 1)) / 3)
        sorted_ranks = tuple(sorted(ranks))
        robustness.append(cast(tuple[Fraction, Fraction, Fraction], sorted_ranks))

    ordered_numbers = tuple(
        sorted(
            range(NUMBER_DOMAIN[0], NUMBER_DOMAIN[1] + 1),
            key=lambda number: (
                -mean_ranks[number - 1],
                -robustness[number - 1][0],
                -robustness[number - 1][1],
                -robustness[number - 1][2],
                number,
            ),
        )
    )
    return FusedNumberRanking(
        ORDERED_NUMBERS=ordered_numbers,
        MEAN_RANKS=tuple(mean_ranks),
        ROBUSTNESS=tuple(robustness),
        WINDOW_RANKINGS=tuple(window_rankings),
    )


def calculate_fused_number_ranking(history: HistoryInput, target_index: int) -> FusedNumberRanking:
    """Calculate the final three-window fused number ranking."""

    return fuse_window_rankings(calculate_window_rankings(history, target_index))
