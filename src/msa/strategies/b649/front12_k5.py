"""Walk-forward optimization of the first two disjoint Big Lotto K5 tickets."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from msa.strategies.b649.wide_marginal_coverage import WeightedPool10K5
from msa.strategies.base import Draw, LotteryType, TargetAwarePortfolioBetAdapter
from msa.strategies.layouts import on_best_layout

MIN_HISTORY = 751


TICKET_COUNT = 5


FRONT_TICKET_COUNT = 2


FRONT_POOL_SIZE = 12


NUMBERS_PER_TICKET = 6


BOUNDARY = 103000081


@dataclass(frozen=True, slots=True)
class PartitionChoice:
    """The training-selected front pair and its historical uncovered count."""

    tickets: tuple[tuple[int, ...], tuple[int, ...]]
    covered_training_periods: int
    parent_covered_training_periods: int
    candidate_count: int
    selected_parent: bool


def _ticket_wins_mask(
    ticket: tuple[int, ...],
    main_occurrences: dict[int, int],
    special_occurrences: dict[int, int],
    current_rule_mask: int,
    all_draws_mask: int,
) -> int:
    """Build an exact any-prize bitset using each historical draw's own rule."""
    at_least_two = 0
    at_least_three = 0
    for first, second in combinations(ticket, 2):
        at_least_two |= main_occurrences[first] & main_occurrences[second]
    for first, second, third in combinations(ticket, 3):
        at_least_three |= (
            main_occurrences[first] & main_occurrences[second] & main_occurrences[third]
        )

    exact_two = at_least_two & ~at_least_three & all_draws_mask
    special_hit_mask = 0
    for number in ticket:
        special_hit_mask |= special_occurrences[number]
    return at_least_three | (exact_two & special_hit_mask & current_rule_mask)


def choose_front_two_partition(
    history: tuple[Draw, ...],
    parent: tuple[tuple[int, ...], ...],
) -> PartitionChoice:
    """Select one of all 462 complementary partitions using prior draws only."""
    if any(draw.second_number is None for draw in history):
        raise ValueError("historical special numbers must be complete")

    pool = tuple(sorted(number for ticket in parent[:2] for number in ticket))
    if len(pool) != FRONT_POOL_SIZE or len(set(pool)) != FRONT_POOL_SIZE:
        raise ValueError("parent front pair must contain twelve distinct numbers")
    if any(set(pool).intersection(ticket) for ticket in parent[FRONT_TICKET_COUNT:]):
        raise ValueError("parent front pair must be disjoint from its last three tickets")
    if len({number for ticket in parent for number in ticket}) != 30:
        raise ValueError("parent portfolio must contain thirty disjoint numbers")

    portfolio_numbers = tuple(sorted({number for ticket in parent for number in ticket}))
    main_occurrences = {number: 0 for number in portfolio_numbers}
    special_occurrences = {number: 0 for number in portfolio_numbers}
    current_rule_mask = 0
    for index, draw in enumerate(history):
        draw_bit = 1 << index
        drawn = set(draw.numbers)
        for number in portfolio_numbers:
            if number in drawn:
                main_occurrences[number] |= draw_bit
            if number == draw.second_number:
                special_occurrences[number] |= draw_bit
        if int(draw.draw) >= BOUNDARY:
            current_rule_mask |= draw_bit

    all_draws_mask = (1 << len(history)) - 1
    fixed_last_three_mask = 0
    for ticket in parent[FRONT_TICKET_COUNT:]:
        fixed_last_three_mask |= _ticket_wins_mask(
            ticket,
            main_occurrences,
            special_occurrences,
            current_rule_mask,
            all_draws_mask,
        )
    available_mask = all_draws_mask & ~fixed_last_three_mask

    parent_first, parent_second = parent[0], parent[1]
    normalized_parent_pair = (
        (parent_first, parent_second)
        if parent_first < parent_second
        else (parent_second, parent_first)
    )
    smallest, *other_numbers = pool
    candidates: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
    for selected in combinations(other_numbers, NUMBERS_PER_TICKET - 1):
        first_ticket = tuple(sorted((smallest, *selected)))
        second_ticket = tuple(number for number in pool if number not in first_ticket)
        candidates.append((first_ticket, second_ticket))
    if len(candidates) != 462:
        raise AssertionError("the front pair must have exactly 462 partitions")

    scores: list[int] = []
    for first_ticket, second_ticket in candidates:
        covered = _ticket_wins_mask(
            first_ticket,
            main_occurrences,
            special_occurrences,
            current_rule_mask,
            all_draws_mask,
        ) | _ticket_wins_mask(
            second_ticket,
            main_occurrences,
            special_occurrences,
            current_rule_mask,
            all_draws_mask,
        )
        scores.append((covered & available_mask).bit_count())

    parent_index = candidates.index(normalized_parent_pair)
    parent_score = scores[parent_index]
    best_score = max(scores)
    if parent_score == best_score:
        best_index = parent_index
    else:
        best_index = next(index for index, score in enumerate(scores) if score == best_score)
    return PartitionChoice(
        tickets=candidates[best_index],
        covered_training_periods=scores[best_index],
        parent_covered_training_periods=parent_score,
        candidate_count=len(candidates),
        selected_parent=best_index == parent_index,
    )


class FrontTwoPartitionK5(TargetAwarePortfolioBetAdapter):
    """Keep the weighted-pool-10 layout's last three tickets and optimize two."""

    strategy_id = "research_cwmc_weighted_pool10_front12_partition_k5_r4"
    native_ticket_count = TICKET_COUNT
    min_history = MIN_HISTORY

    def get_bets_for_target(
        self, history: tuple[Draw, ...], lottery_type: LotteryType, target_draw_id: str
    ) -> tuple[tuple[int, ...], ...]:
        rows = self.rows(history)[-self.min_history :]
        parent = on_best_layout(
            "B649", WeightedPool10K5().get_bets_for_target(rows, lottery_type, target_draw_id)
        )
        return (*choose_front_two_partition(rows, parent).tickets, *parent[FRONT_TICKET_COUNT:])

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[tuple[int, ...], ...]:
        raise NotImplementedError
