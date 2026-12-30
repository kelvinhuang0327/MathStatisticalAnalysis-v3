"""Faithful port of the thirty-third frozen BIG_LOTTO strategy batch."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Final

from msa.strategies.b649.source_history import LegacyHistoryDraw
from msa.strategies.b649.unified_core import (
    frozen_bayesian_ticket,
    frozen_deviation_ticket,
    frozen_frequency_ticket,
    frozen_markov_ticket,
    frozen_statistical_ticket,
)
from msa.strategies.base import Numbers as Ticket

DEFAULT_SOURCE_NATIVE_WAVE33_USER_SEED = "biglotto-full-universe-source-native-wave33-v1"


FEASIBILITY_METHOD_ID = "tools/feasibility_benchmark_biglotto.py"


SUPPORTED_SOURCE_NATIVE_WAVE33_METHODS = (FEASIBILITY_METHOD_ID,)


MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE33_METHOD: Final = {
    FEASIBILITY_METHOD_ID: 1,
}


NATIVE_TICKET_COUNT_BY_SOURCE_NATIVE_WAVE33_METHOD: Final = {
    FEASIBILITY_METHOD_ID: 8,
}


class LegacySourceNativeWave33Error(ValueError):
    """A request cannot satisfy the thirty-third source-native contract."""


class LegacySourceNativeWave33SourceError(LegacySourceNativeWave33Error):
    """The frozen source emitted no legal native portfolio."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave33Request:
    legacy_method_id: str
    target_draw_number: str
    history: tuple[LegacyHistoryDraw, ...]
    replicate_id: int = 0
    user_seed: str | int = DEFAULT_SOURCE_NATIVE_WAVE33_USER_SEED


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave33Result:
    tickets: tuple[Ticket, ...]


def _validate_request(request: LegacySourceNativeWave33Request) -> None:
    if request.legacy_method_id not in SUPPORTED_SOURCE_NATIVE_WAVE33_METHODS:
        raise LegacySourceNativeWave33Error("unsupported frozen source-native wave-33 method")
    if (
        type(request.target_draw_number) is not str
        or not request.target_draw_number
        or type(request.replicate_id) is not int
        or request.replicate_id < 0
        or type(request.user_seed) not in (str, int)
        or len(request.history)
        < MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE33_METHOD[request.legacy_method_id]
    ):
        raise LegacySourceNativeWave33Error("invalid frozen source-native wave-33 request")
    seen: set[str] = set()
    for draw in request.history:
        if (
            not draw.draw_number
            or draw.draw_number == request.target_draw_number
            or draw.draw_number in seen
            or len(draw.numbers) != 6
            or len(set(draw.numbers)) != 6
            or any(type(number) is not int or not 1 <= number <= 49 for number in draw.numbers)
        ):
            raise LegacySourceNativeWave33Error("causal history draw identities are invalid")
        seen.add(draw.draw_number)


def _statistical(
    history: tuple[LegacyHistoryDraw, ...],
) -> tuple[Ticket, int, bool]:
    try:
        ticket, count = frozen_statistical_ticket(history)
        return ticket, count, False
    except ValueError as exc:
        if str(exc) != "FROZEN_STATISTICAL_FREQUENCY_FALLBACK_REQUIRED":
            raise
        return frozen_frequency_ticket(history), 0, True


def _ticket(values: tuple[int, ...]) -> Ticket:
    ticket = tuple(sorted(values))
    if len(ticket) != 6 or len(set(ticket)) != 6 or any(not 1 <= number <= 49 for number in ticket):
        raise LegacySourceNativeWave33SourceError("FROZEN_SOURCE_EMITTED_INVALID_NATIVE_TICKET")
    return ticket


def generate_legacy_source_native_wave33_portfolio(
    request: LegacySourceNativeWave33Request,
) -> LegacySourceNativeWave33Result:
    """Reproduce the frozen six-config feasibility portfolio."""

    _validate_request(request)
    history = request.history
    markov = frozen_markov_ticket(history)[0]
    deviation = frozen_deviation_ticket(history)
    statistical, statistical_count, fallback = _statistical(history)
    bayesian = frozen_bayesian_ticket(history)
    scores: Counter[int] = Counter()
    for source_ticket in (markov, deviation, statistical):
        for number in source_ticket:
            scores[number] += 1
    top12 = tuple(number for number, _score in scores.most_common(12))
    tickets = (
        markov,
        deviation,
        statistical,
        bayesian,
        markov,
        deviation,
        _ticket(top12[:6]),
        _ticket(top12[6:12]),
    )
    if len(tickets) != NATIVE_TICKET_COUNT_BY_SOURCE_NATIVE_WAVE33_METHOD[request.legacy_method_id]:
        raise LegacySourceNativeWave33SourceError("FROZEN_SOURCE_NATIVE_TICKET_COUNT_CHANGED")

    return LegacySourceNativeWave33Result(
        tickets=tickets,
    )


REQUEST = LegacySourceNativeWave33Request
GENERATE = generate_legacy_source_native_wave33_portfolio
SOURCE_ERROR = LegacySourceNativeWave33SourceError
