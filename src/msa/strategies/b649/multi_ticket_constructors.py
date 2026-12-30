"""Deterministic candidate-set-bounded BigLotto portfolio constructors.

The three constructors in this module select from an already-generated,
caller-supplied ordered candidate pool.  They never generate legal tickets,
enumerate winning draws, read outcome data, or use a fitted or empirical
score.  The source order of the candidate pool is the final authority for
every lexicographic tie.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import pairwise
from typing import Final, cast

type Ticket = tuple[int, int, int, int, int, int]


type TicketPortfolio = tuple[Ticket, ...]


SUPPORTED_TICKET_COUNTS: Final[tuple[int, int, int]] = (5, 10, 20)


PICK_COUNT: Final[int] = 6


NUMBER_DOMAIN: Final[tuple[int, int]] = (1, 49)


def _validate_ticket_count(ticket_count: int) -> None:
    if type(ticket_count) is not int or ticket_count not in SUPPORTED_TICKET_COUNTS:
        raise ValueError(
            f"ticket_count must be one of the supported native budgets {SUPPORTED_TICKET_COUNTS}"
        )


def _validate_ticket(raw_ticket: object, original_rank: int) -> Ticket:
    if not isinstance(raw_ticket, tuple):
        raise ValueError(
            f"candidate_tickets[{original_rank}] must be an immutable tuple of six integers"
        )
    ticket_values = cast(tuple[object, ...], raw_ticket)
    if len(ticket_values) != PICK_COUNT:
        raise ValueError(
            f"candidate_tickets[{original_rank}] must contain exactly {PICK_COUNT} numbers"
        )

    numbers: list[int] = []
    for position, raw_number in enumerate(ticket_values):
        if type(raw_number) is not int:
            raise ValueError(f"candidate_tickets[{original_rank}][{position}] must be an integer")
        numbers.append(raw_number)

    ticket = cast(Ticket, tuple(numbers))
    lower, upper = NUMBER_DOMAIN
    if any(number < lower or number > upper for number in ticket):
        raise ValueError(
            f"candidate_tickets[{original_rank}] contains a number outside {lower}..{upper}"
        )
    if any(left >= right for left, right in pairwise(ticket)):
        raise ValueError(
            f"candidate_tickets[{original_rank}] must be strictly ascending with no duplicates"
        )
    return ticket


def _validate_candidate_pool(
    candidate_tickets: Iterable[object], ticket_count: int
) -> tuple[tuple[Ticket, ...], tuple[frozenset[int], ...]]:
    _validate_ticket_count(ticket_count)
    try:
        raw_candidates = tuple(candidate_tickets)
    except TypeError as error:
        raise ValueError("candidate_tickets must be an ordered finite sequence") from error

    candidates: list[Ticket] = []
    seen: set[Ticket] = set()
    for original_rank, raw_ticket in enumerate(raw_candidates):
        ticket = _validate_ticket(raw_ticket, original_rank)
        if ticket in seen:
            raise ValueError(f"candidate_tickets contains duplicate ticket {ticket!r}")
        seen.add(ticket)
        candidates.append(ticket)

    if len(candidates) < ticket_count:
        raise ValueError(
            f"candidate_tickets must contain at least {ticket_count} legal tickets; "
            f"received {len(candidates)}"
        )

    candidate_tuple = tuple(candidates)
    return candidate_tuple, tuple(frozenset(ticket) for ticket in candidate_tuple)


def _overlap_key(
    candidate_numbers: frozenset[int], selected_numbers: list[frozenset[int]], original_rank: int
) -> tuple[int, int, int]:
    overlaps = [len(candidate_numbers & selected) for selected in selected_numbers]
    return (max(overlaps, default=0), sum(overlaps), original_rank)


def _select_low_overlap(
    candidates: tuple[Ticket, ...],
    candidate_numbers: tuple[frozenset[int], ...],
    ticket_count: int,
) -> TicketPortfolio:
    selected: list[Ticket] = []
    selected_numbers: list[frozenset[int]] = []
    selected_indices: set[int] = set()

    for _ in range(ticket_count):
        best_index: int | None = None
        best_key: tuple[int, int, int] | None = None
        for original_rank, numbers in enumerate(candidate_numbers):
            if original_rank in selected_indices:
                continue
            key = _overlap_key(numbers, selected_numbers, original_rank)
            if best_key is None or key < best_key:
                best_key = key
                best_index = original_rank

        if best_index is None:
            raise RuntimeError("validated candidate pool could not satisfy ticket_count")
        selected_indices.add(best_index)
        selected.append(candidates[best_index])
        selected_numbers.append(candidate_numbers[best_index])

    return tuple(selected)


def construct_b649_candidate_set_low_overlap_v1(
    candidate_tickets: Iterable[object], ticket_count: int
) -> TicketPortfolio:
    """Select a low-overlap portfolio from the caller's ordered candidate set."""

    candidates, candidate_numbers = _validate_candidate_pool(candidate_tickets, ticket_count)
    return _select_low_overlap(candidates, candidate_numbers, ticket_count)
