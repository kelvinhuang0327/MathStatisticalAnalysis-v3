"""Faithful ports of the twenty-ninth frozen BIG_LOTTO strategy batch."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from msa.strategies.b649.source_history import LegacyHistoryDraw
from msa.strategies.b649.unified_core import (
    frozen_deviation_ticket,
    frozen_markov_ticket,
    frozen_statistical_ticket,
)
from msa.strategies.base import Numbers as Ticket

DEFAULT_SOURCE_NATIVE_WAVE29_USER_SEED = "biglotto-full-universe-source-native-wave29-v1"


OPTIMIZED_BACKTEST_METHOD_ID = "tools/backtest_biglotto_7bet_optimized.py"


ELITE_CLAIM_VERIFIER_METHOD_ID = "tools/verify_elite7_claim.py"


SUPPORTED_SOURCE_NATIVE_WAVE29_METHODS = (
    OPTIMIZED_BACKTEST_METHOD_ID,
    ELITE_CLAIM_VERIFIER_METHOD_ID,
)


EngineCache = Mapping[tuple[int, str], tuple[int, ...]]


class LegacySourceNativeWave29Error(ValueError):
    """A request cannot satisfy the twenty-ninth source-native contract."""


class LegacySourceNativeWave29SourceError(LegacySourceNativeWave29Error):
    """The frozen source emitted no valid native portfolio."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave29Request:
    legacy_method_id: str
    target_draw_number: str
    history: tuple[LegacyHistoryDraw, ...]
    replicate_id: int = 0
    user_seed: str | int = DEFAULT_SOURCE_NATIVE_WAVE29_USER_SEED


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave29Result:
    tickets: tuple[Ticket, ...]


def _validate_request(request: LegacySourceNativeWave29Request) -> None:
    if request.legacy_method_id not in SUPPORTED_SOURCE_NATIVE_WAVE29_METHODS:
        raise LegacySourceNativeWave29Error("unsupported frozen source-native wave-29 method")
    if (
        type(request.target_draw_number) is not str
        or not request.target_draw_number
        or type(request.replicate_id) is not int
        or request.replicate_id < 0
        or type(request.user_seed) not in (str, int)
        or not request.history
    ):
        raise LegacySourceNativeWave29Error("invalid frozen source-native wave-29 request")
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
            raise LegacySourceNativeWave29Error("causal history draw identities are invalid")
        seen.add(draw.draw_number)


def frozen_wave29_engine_output(
    method_name: str,
    history: tuple[LegacyHistoryDraw, ...],
) -> tuple[int, ...]:
    """Return the exact frozen Unified result for chronological history."""

    if method_name == "deviation":
        return frozen_deviation_ticket(history)
    if method_name == "markov":
        return frozen_markov_ticket(history)[0]
    if method_name == "statistical":
        return frozen_statistical_ticket(history)[0]
    raise LegacySourceNativeWave29Error("unknown frozen Unified method")


def _engine_output(
    method_name: str,
    history: tuple[LegacyHistoryDraw, ...],
    cache: EngineCache | None,
) -> tuple[int, ...]:
    key = (len(history), method_name)
    if cache is not None and key in cache:
        return cache[key]
    return frozen_wave29_engine_output(method_name, history)


def _source_rows(
    history: tuple[LegacyHistoryDraw, ...],
    cache: EngineCache | None,
) -> list[list[int]]:
    rows: list[list[int]] = []
    all_numbers: list[int] = []
    for method_name, window in (
        ("markov", 50),
        ("markov", 100),
        ("deviation", 100),
        ("deviation", 200),
        ("statistical", 100),
        ("statistical", 110),
    ):
        analysis_history = history[-window:]
        try:
            numbers = list(
                _engine_output(
                    method_name,
                    analysis_history,
                    cache,
                )[:6]
            )
        except Exception:
            continue
        rows.append(numbers)
        all_numbers.extend(numbers)
    if all_numbers:
        rows.append([number for number, _count in Counter(all_numbers).most_common(6)])
    return rows


def _tickets_or_close(rows: list[list[int]]) -> tuple[Ticket, ...]:
    tickets: list[Ticket] = []
    for row in rows:
        ticket = tuple(sorted(row))
        if (
            len(ticket) != 6
            or len(set(ticket)) != 6
            or any(not 1 <= number <= 49 for number in ticket)
        ):
            raise LegacySourceNativeWave29SourceError("FROZEN_SOURCE_EMITTED_INVALID_NATIVE_TICKET")
        tickets.append(ticket)
    if not tickets:
        raise LegacySourceNativeWave29SourceError("FROZEN_SOURCE_ALL_BASE_METHODS_FAILED")
    return tuple(tickets)


def generate_legacy_source_native_wave29_portfolio(
    request: LegacySourceNativeWave29Request,
    *,
    engine_cache: EngineCache | None = None,
) -> LegacySourceNativeWave29Result:
    """Reproduce one frozen chronological rolling Elite-7 portfolio."""

    _validate_request(request)

    tickets = _tickets_or_close(_source_rows(request.history, engine_cache))
    if len(tickets) != 7:
        raise LegacySourceNativeWave29SourceError("FROZEN_SOURCE_NATIVE_TICKET_COUNT_CHANGED")

    return LegacySourceNativeWave29Result(
        tickets=tickets,
    )


REQUEST = LegacySourceNativeWave29Request
GENERATE = generate_legacy_source_native_wave29_portfolio
SOURCE_ERROR = LegacySourceNativeWave29SourceError
