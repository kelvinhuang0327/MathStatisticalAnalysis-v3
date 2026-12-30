"""Faithful port of the forty-first frozen BIG_LOTTO source-native batch."""

from __future__ import annotations

import heapq
from collections import Counter
from dataclasses import dataclass
from itertools import combinations, count
from typing import Final

from msa.strategies.b649.source_history import LegacyHistoryDraw
from msa.strategies.b649.unified_core import frozen_deviation_ticket
from msa.strategies.base import Numbers as Ticket

DEFAULT_SOURCE_NATIVE_WAVE41_USER_SEED = "biglotto-full-universe-source-native-wave41-v1"


GRAPH_METHOD_ID = "tools/backtest_graph_method.py"


SUPPORTED_SOURCE_NATIVE_WAVE41_METHODS = (GRAPH_METHOD_ID,)


MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE41_METHOD: Final = {
    GRAPH_METHOD_ID: 50,
}


_MIN_NUMBER = 1


_MAX_NUMBER = 49


_PICK_COUNT = 6


_GRAPH_LOOKBACK = 500


class LegacySourceNativeWave41Error(ValueError):
    """A request cannot satisfy the forty-first source-native contract."""


class LegacySourceNativeWave41SourceError(LegacySourceNativeWave41Error):
    """The frozen source emitted no legal native portfolio."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave41Request:
    legacy_method_id: str
    target_draw_number: str
    history: tuple[LegacyHistoryDraw, ...]
    replicate_id: int = 0
    user_seed: str | int = DEFAULT_SOURCE_NATIVE_WAVE41_USER_SEED


@dataclass(frozen=True, slots=True)
class LegacySourceNativeWave41Result:
    tickets: tuple[Ticket, ...]


@dataclass(frozen=True, slots=True)
class _GraphResult:
    ticket: Ticket
    ranked_numbers: tuple[int, ...]
    history_draw_count: int
    edge_count: int
    min_cooccurrence_threshold: float


def _validate_request(request: LegacySourceNativeWave41Request) -> None:
    if request.legacy_method_id not in SUPPORTED_SOURCE_NATIVE_WAVE41_METHODS:
        raise LegacySourceNativeWave41Error("unsupported frozen source-native wave-41 method")
    if (
        type(request.target_draw_number) is not str
        or not request.target_draw_number
        or type(request.replicate_id) is not int
        or request.replicate_id < 0
        or type(request.user_seed) not in (str, int)
    ):
        raise LegacySourceNativeWave41Error("invalid frozen source-native wave-41 request")
    minimum = MINIMUM_HISTORY_BY_SOURCE_NATIVE_WAVE41_METHOD[request.legacy_method_id]
    if len(request.history) < minimum:
        raise LegacySourceNativeWave41Error(f"method requires at least {minimum} history draws")
    seen: set[str] = set()
    for draw in request.history:
        if (
            not draw.draw_number
            or draw.draw_number == request.target_draw_number
            or draw.draw_number in seen
            or len(draw.numbers) != _PICK_COUNT
            or len(set(draw.numbers)) != _PICK_COUNT
            or any(
                type(number) is not int or not _MIN_NUMBER <= number <= _MAX_NUMBER
                for number in draw.numbers
            )
        ):
            raise LegacySourceNativeWave41Error("causal history draw identities are invalid")
        seen.add(draw.draw_number)


def _graph_edges(
    history: tuple[LegacyHistoryDraw, ...],
) -> tuple[
    tuple[LegacyHistoryDraw, ...],
    dict[int, dict[int, float]],
    Counter[int],
    dict[int, int],
    float,
]:
    recent = history[-_GRAPH_LOOKBACK:] if len(history) > _GRAPH_LOOKBACK else history
    frequency: Counter[int] = Counter()
    pair_frequency: Counter[tuple[int, int]] = Counter()
    for draw in recent:
        frequency.update(draw.numbers)
        for pair in combinations(sorted(draw.numbers), 2):
            pair_frequency[pair] += 1
    last_seen: dict[int, int] = {}
    for age, draw in enumerate(reversed(recent)):
        for number in draw.numbers:
            if number not in last_seen:
                last_seen[number] = age
    threshold = max(2, len(recent) * 0.01)
    adjacency: dict[int, dict[int, float]] = {
        number: {} for number in range(_MIN_NUMBER, _MAX_NUMBER + 1)
    }
    for (left, right), pair_count in pair_frequency.items():
        if pair_count >= threshold:
            weight = pair_count / len(recent)
            adjacency[left][right] = weight
            adjacency[right][left] = weight
    return recent, adjacency, frequency, last_seen, threshold


def _weighted_betweenness(
    adjacency: dict[int, dict[int, float]],
) -> dict[int, float]:
    nodes = tuple(adjacency)
    centrality = dict.fromkeys(nodes, 0.0)
    for source in nodes:
        stack: list[int] = []
        predecessors: dict[int, list[int]] = {node: [] for node in nodes}
        sigma = dict.fromkeys(nodes, 0.0)
        distances: dict[int, float] = {}
        sigma[source] = 1.0
        seen: dict[int, float] = {source: 0.0}
        sequence = count()
        queue: list[tuple[float, int, int, int]] = []
        heapq.heappush(
            queue,
            (0.0, next(sequence), source, source),
        )
        while queue:
            distance, _sequence_id, predecessor, node = heapq.heappop(queue)
            if node in distances:
                continue
            sigma[node] += sigma[predecessor]
            stack.append(node)
            distances[node] = distance
            for neighbor, weight in adjacency[node].items():
                candidate_distance = distance + weight
                if neighbor not in distances and (
                    neighbor not in seen or candidate_distance < seen[neighbor]
                ):
                    seen[neighbor] = candidate_distance
                    heapq.heappush(
                        queue,
                        (
                            candidate_distance,
                            next(sequence),
                            node,
                            neighbor,
                        ),
                    )
                    sigma[neighbor] = 0.0
                    predecessors[neighbor] = [node]
                elif candidate_distance == seen[neighbor]:
                    sigma[neighbor] += sigma[node]
                    predecessors[neighbor].append(node)
        dependency = dict.fromkeys(stack, 0.0)
        while stack:
            node = stack.pop()
            coefficient = (1.0 + dependency[node]) / sigma[node]
            for predecessor in predecessors[node]:
                dependency[predecessor] += sigma[predecessor] * coefficient
            if node != source:
                centrality[node] += dependency[node]
    scale = 1.0 / ((len(nodes) - 1) * (len(nodes) - 2))
    return {node: value * scale for node, value in centrality.items()}


def _graph_ticket(
    history: tuple[LegacyHistoryDraw, ...],
) -> _GraphResult:
    recent, adjacency, frequency, last_seen, threshold = _graph_edges(history)
    betweenness = _weighted_betweenness(adjacency)
    recent_30 = recent[-30:] if len(recent) > 30 else recent
    scores: dict[int, float] = {}
    for number in range(_MIN_NUMBER, _MAX_NUMBER + 1):
        hot_score = sum(1 for draw in recent_30 if number in draw.numbers)
        frequency_ratio = frequency.get(number, 0) / len(recent)
        degree_centrality = len(adjacency[number]) / (_MAX_NUMBER - 1)
        recency = last_seen.get(number, len(recent))
        scores[number] = (
            degree_centrality * 2.0
            + betweenness[number] * 1.5
            + frequency_ratio * 1.5
            + (1.0 if hot_score >= 5 else 0.0) * 0.8
            - (0.5 if recency >= 15 else 0.0) * 0.3
        )
    ranked = tuple(
        number
        for number, _score in sorted(
            scores.items(),
            key=lambda item: -item[1],
        )
    )
    ticket = tuple(sorted(ranked[:_PICK_COUNT]))
    if len(ticket) != _PICK_COUNT:
        raise LegacySourceNativeWave41SourceError("FROZEN_SOURCE_INVALID_GRAPH_TICKET")
    return _GraphResult(
        ticket=ticket,
        ranked_numbers=ranked,
        history_draw_count=len(recent),
        edge_count=sum(len(neighbors) for neighbors in adjacency.values()) // 2,
        min_cooccurrence_threshold=threshold,
    )


def generate_legacy_source_native_wave41_portfolio(
    request: LegacySourceNativeWave41Request,
) -> LegacySourceNativeWave41Result:
    """Reproduce graph centrality then deviation baseline source order."""

    _validate_request(request)

    graph = _graph_ticket(request.history)
    tickets = (
        graph.ticket,
        frozen_deviation_ticket(request.history),
    )
    return LegacySourceNativeWave41Result(
        tickets=tickets,
    )


REQUEST = LegacySourceNativeWave41Request
GENERATE = generate_legacy_source_native_wave41_portfolio
SOURCE_ERROR = LegacySourceNativeWave41SourceError
