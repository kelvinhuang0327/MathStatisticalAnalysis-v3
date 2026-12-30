"""Faithful port of the fortieth frozen BIG_LOTTO source-native batch."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from msa.strategies.b649.source_history import LegacyHistoryDraw
from msa.strategies.b649.source_wave9 import (
    CLUSTER_PIVOT_BENCHMARK_METHOD_ID,
    LegacySourceNativeWave9Request,
    generate_legacy_source_native_wave9_portfolio,
)
from msa.strategies.base import Numbers as Ticket

DEFAULT_SOURCE_NATIVE_WAVE40_USER_SEED = "biglotto-full-universe-source-native-wave40-v1"


PORTFOLIO_METHOD_ID = "tools/backtest_biglotto_portfolio.py"


SUPPORTED_SOURCE_NATIVE_WAVE40_METHODS = (PORTFOLIO_METHOD_ID,)


MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE40_METHOD: Final = {
    PORTFOLIO_METHOD_ID: 100,
}


class LegacySourceNativeWave40Error(ValueError):
    """A request cannot satisfy the fortieth source-native contract."""


class LegacySourceNativeWave40SourceError(LegacySourceNativeWave40Error):
    """The frozen source emitted no legal native portfolio."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave40Request:
    legacy_method_id: str
    target_draw_number: str
    history: tuple[LegacyHistoryDraw, ...]
    replicate_id: int = 0
    user_seed: str | int = DEFAULT_SOURCE_NATIVE_WAVE40_USER_SEED


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave40Result:
    tickets: tuple[Ticket, ...]


def _validate_request(request: LegacySourceNativeWave40Request) -> None:
    if request.legacy_method_id not in SUPPORTED_SOURCE_NATIVE_WAVE40_METHODS:
        raise LegacySourceNativeWave40Error("unsupported frozen source-native wave-40 method")
    if (
        type(request.target_draw_number) is not str
        or not request.target_draw_number
        or type(request.replicate_id) is not int
        or request.replicate_id < 0
        or type(request.user_seed) not in (str, int)
    ):
        raise LegacySourceNativeWave40Error("invalid frozen source-native wave-40 request")
    minimum = MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE40_METHOD[request.legacy_method_id]
    if len(request.history) < minimum:
        raise LegacySourceNativeWave40Error(f"method requires at least {minimum} history draws")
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
            raise LegacySourceNativeWave40Error("causal history draw identities are invalid")
        seen.add(draw.draw_number)


def _source_ordered_portfolio(
    request: LegacySourceNativeWave40Request,
) -> tuple[tuple[Ticket, ...], tuple[str, ...]]:
    support = generate_legacy_source_native_wave9_portfolio(
        LegacySourceNativeWave9Request(
            legacy_method_id=CLUSTER_PIVOT_BENCHMARK_METHOD_ID,
            target_draw_number=request.target_draw_number,
            history=request.history,
            replicate_id=request.replicate_id,
            user_seed=request.user_seed,
        )
    )
    candidate_counts = support.source_candidate_ticket_counts
    if candidate_counts != (1, 2, 3, 4, 2, 3, 4):
        raise LegacySourceNativeWave40SourceError("FROZEN_SUPPORT_CONFIGURATION_LAYOUT_MISMATCH")

    offsets: list[int] = []
    offset = 0
    for count in candidate_counts:
        offsets.append(offset)
        offset += count
    core = list(support.tickets[offsets[2] : offsets[2] + 3])
    auxiliary = support.tickets[offsets[5]]
    fill = support.tickets[offsets[4]]

    decisions: list[str] = []
    if auxiliary not in core:
        core.append(auxiliary)
        decisions.append("AUXILIARY_APPENDED")
    else:
        decisions.append("AUXILIARY_DUPLICATE_SUPPRESSED")
    if len(core) < 4:
        if fill not in core:
            core.append(fill)
            decisions.append("WINDOW50_FILL_APPENDED")
        else:
            decisions.append("WINDOW50_FILL_DUPLICATE_STOPPED")
    else:
        decisions.append("WINDOW50_FILL_NOT_NEEDED")
    return tuple(core[:4]), tuple(decisions)


def generate_legacy_source_native_wave40_portfolio(
    request: LegacySourceNativeWave40Request,
) -> LegacySourceNativeWave40Result:
    """Reproduce the frozen deterministic 3+1 Cluster Pivot portfolio."""

    _validate_request(request)

    tickets, decisions = _source_ordered_portfolio(request)
    if not tickets:
        raise LegacySourceNativeWave40SourceError("FROZEN_SOURCE_NO_NATIVE_TICKETS")
    return LegacySourceNativeWave40Result(
        tickets=tickets,
    )


REQUEST = LegacySourceNativeWave40Request
GENERATE = generate_legacy_source_native_wave40_portfolio
SOURCE_ERROR = LegacySourceNativeWave40SourceError
