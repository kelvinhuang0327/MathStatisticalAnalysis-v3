"""Pure POWER_LOTTO adapters for the first cross-lottery migration wave.

Wave 1 and Wave 2 (:mod:`.powerlotto_wave1`, :mod:`.powerlotto_wave2`) port
POWER_LOTTO-native donor code. This wave instead ports nine BIG_LOTTO
main-number algorithm families from the live 59-strategy BIG_LOTTO catalog
(``lottolab.strategies.catalog``) whose portability ledger classification is
``PORTABLE_DIRECT`` or ``PORTABLE_WITH_GAMESPEC``.  Owner-authorized Waves 4
and 5 extend this preserved module to the exhaustive portable set; the task
ledger is the authority for the final 59-row classification.

Each predictor below is a faithful re-expression of one BIG_LOTTO adapter's
``_predict``/``_predict_all`` body, with the pool/pick game constants
(``_POOL``/``_PICK``) switched from BIG_LOTTO's 1..49/6 to POWER_LOTTO's
1..38/6 via this project's ``POWER_LOTTO_RULE_CONTRACT``. No BIG_LOTTO source
file is imported or modified; this module is fully self-contained and BIG_LOTTO
behavior is unchanged by its existence. Native ticket count and ticket order
are preserved exactly from the BIG_LOTTO donor. The second-zone number is
never computed here -- :class:`~.powerlotto_wave1.P638StrategySpec` pairs
every returned first-zone ticket with the shared
:func:`lottolab.strategies.powerlotto_second_zone.second_zone_predict` SSOT.
Like every strategy in Wave 1 and Wave 2, every predictor here is a
deterministic pure function of causal history alone.  The final eight
non-portable donor families are recorded below; former batch-size deferrals
are intentionally absent because Waves 4 and 5 now implement them.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from itertools import combinations
from typing import Final

from msa.strategies.base import Draw
from msa.strategies.shared.p638_wave1 import P638FirstZoneTicketSet
from msa.strategies.shared.portable_core import game


def _ticket(numbers: list[int]) -> tuple[int, ...]:
    """Sort, validate, and freeze one candidate list into a legal first-zone ticket."""

    values = tuple(sorted(numbers))
    if (
        len(values) != game().pick_count
        or len(set(values)) != game().pick_count
        or any(
            type(number) is not int or not game().minimum <= number <= game().maximum
            for number in values
        )
    ):
        raise ValueError("WAVE3_INVALID_TICKET")
    return values


_DEVIATION_WINDOW: Final = 50


_DEVIATION_HOT_THRESHOLD: Final = 1


_DEVIATION_COLD_THRESHOLD: Final = -1


def _deviation_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    recent = history[-_DEVIATION_WINDOW:] if len(history) > _DEVIATION_WINDOW else history
    total = len(recent)
    expected = total * game().pick_count / game().maximum

    freq: dict[int, int] = {}
    for row in recent:
        for number in row.numbers:
            freq[number] = freq.get(number, 0) + 1

    hot: list[tuple[int, float]] = []
    cold: list[tuple[int, float]] = []
    for number in range(game().minimum, game().maximum + 1):
        deviation = freq.get(number, 0) - expected
        if deviation > _DEVIATION_HOT_THRESHOLD:
            hot.append((number, deviation))
        elif deviation < _DEVIATION_COLD_THRESHOLD:
            cold.append((number, abs(deviation)))

    hot.sort(key=lambda candidate: candidate[1], reverse=True)
    cold.sort(key=lambda candidate: candidate[1], reverse=True)

    bet1 = [number for number, _ in hot[: game().pick_count]]
    used = set(bet1)
    if len(bet1) < game().pick_count:
        nearest_expected = sorted(
            range(game().minimum, game().maximum + 1),
            key=lambda number: abs(freq.get(number, 0) - expected),
        )
        for number in nearest_expected:
            if number not in used and len(bet1) < game().pick_count:
                bet1.append(number)
                used.add(number)

    bet2: list[int] = []
    for number, _ in cold:
        if number not in used and len(bet2) < game().pick_count:
            bet2.append(number)
            used.add(number)
    if len(bet2) < game().pick_count:
        for number in range(game().minimum, game().maximum + 1):
            if number not in used and len(bet2) < game().pick_count:
                bet2.append(number)
                used.add(number)

    return (_ticket(bet1), _ticket(bet2))


_P0_WINDOW: Final = 50


_P0_ECHO_BOOST: Final = 1.5


_P0_HOT_THRESHOLD: Final = 1


_P0_COLD_THRESHOLD: Final = -1


def _p0_echo_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    recent = history[-_P0_WINDOW:] if len(history) > _P0_WINDOW else history
    expected = len(recent) * game().pick_count / game().maximum

    frequencies: dict[int, int] = {}
    for row in recent:
        for number in row.numbers:
            frequencies[number] = frequencies.get(number, 0) + 1

    scores = {
        number: frequencies.get(number, 0) - expected
        for number in range(game().minimum, game().maximum + 1)
    }
    if len(history) >= 3:
        for number in history[-2].numbers:
            if number <= game().maximum:
                scores[number] += _P0_ECHO_BOOST

    hot = sorted(
        ((number, score) for number, score in scores.items() if score > _P0_HOT_THRESHOLD),
        key=lambda candidate: (-candidate[1], candidate[0]),
    )
    cold = sorted(
        ((number, score) for number, score in scores.items() if score < _P0_COLD_THRESHOLD),
        key=lambda candidate: (candidate[1], candidate[0]),
    )
    bet1 = [number for number, _ in hot[: game().pick_count]]
    used = set(bet1)
    if len(bet1) < game().pick_count:
        nearest_expected = sorted(
            range(game().minimum, game().maximum + 1),
            key=lambda number: (abs(scores[number]), number),
        )
        for number in nearest_expected:
            if number not in used and len(bet1) < game().pick_count:
                bet1.append(number)
                used.add(number)

    bet2: list[int] = []
    for number, _ in cold:
        if number not in used and len(bet2) < game().pick_count:
            bet2.append(number)
            used.add(number)
    if len(bet2) < game().pick_count:
        for number in range(game().minimum, game().maximum + 1):
            if number not in used and len(bet2) < game().pick_count:
                bet2.append(number)
                used.add(number)

    return (_ticket(bet1), _ticket(bet2))


def _graph_build_graph(history: tuple[Draw, ...]) -> dict[int, dict[int, float]]:
    adj: dict[int, dict[int, float]] = {}
    for i, draw in enumerate(reversed(history)):
        weight = math.exp(-0.02 * i)
        nums = draw.numbers
        for a, b in combinations(nums, 2):
            adj.setdefault(a, {})
            adj.setdefault(b, {})
            adj[a][b] = adj[a].get(b, 0.0) + weight
            adj[b][a] = adj[b].get(a, 0.0) + weight
    return adj


def _graph_pagerank(
    adj: dict[int, dict[int, float]], damping: float = 0.85, iterations: int = 20
) -> dict[int, float]:
    nodes = list(range(game().minimum, game().maximum + 1))
    rank = dict.fromkeys(nodes, 1.0 / game().maximum)
    for _ in range(iterations):
        new_rank: dict[int, float] = {}
        for n in nodes:
            incoming = sum(
                adj[m].get(n, 0.0) * rank[m] / max(sum(adj[m].values()), 1)
                for m in nodes
                if m in adj and adj[m].get(n, 0.0) > 0
            )
            new_rank[n] = (1 - damping) / game().maximum + damping * incoming
        rank = new_rank
    return rank


def _graph_select_clique(
    adj: dict[int, dict[int, float]], candidates: list[int]
) -> tuple[int, ...]:
    selected: list[int] = []
    remaining = list(candidates)
    while len(selected) < game().pick_count and remaining:
        best: int | None = None
        best_score = -1.0
        for c in remaining:
            score = sum(adj.get(c, {}).get(s, 0.0) for s in selected) + 0.1
            if score > best_score:
                best_score = score
                best = c
        if best is not None:
            selected.append(best)
            remaining.remove(best)
    return _ticket(selected)


def _graph_predictor_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    adj = _graph_build_graph(history)
    rank = _graph_pagerank(adj)
    sorted_by_rank = sorted(rank.items(), key=lambda item: item[1], reverse=True)
    top_candidates = [n for n, _ in sorted_by_rank[:15]]
    return (_graph_select_clique(adj, top_candidates),)


def _must_hit_top6_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    freq = Counter(n for draw in history[-50:] for n in draw.numbers)
    return (_ticket([n for n, _ in freq.most_common(game().pick_count)]),)


_DYNAMIC_FREQUENCY_WINDOWS: Final = (30, 50, 100, 200, 300)


_DYNAMIC_FREQUENCY_LOOKBACK: Final = 50


def _dynamic_frequency_predict(history: tuple[Draw, ...], window: int) -> tuple[int, ...]:
    recent = history[-window:] if len(history) > window else history
    all_nums = [n for draw in recent for n in draw.numbers]
    freq = Counter(all_nums)
    return _ticket([n for n, _ in freq.most_common(game().pick_count)])


def _dynamic_frequency_optimal_window(history: tuple[Draw, ...]) -> int:
    lookback = _DYNAMIC_FREQUENCY_LOOKBACK
    window_scores: dict[int, float] = {}
    for window in _DYNAMIC_FREQUENCY_WINDOWS:
        total_hits = 0
        for i in range(lookback):
            test_idx = len(history) - lookback + i
            prefix = history[:test_idx]
            actual = set(history[test_idx].numbers)
            predicted = set(_dynamic_frequency_predict(prefix, window))
            total_hits += len(predicted & actual)
        window_scores[window] = total_hits / lookback
    return max(window_scores, key=lambda window: window_scores[window])


def _dynamic_frequency_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    best_window = _dynamic_frequency_optimal_window(history)
    return (_dynamic_frequency_predict(history, best_window),)


def _cooccurrence_hot_numbers(history: tuple[Draw, ...], window_size: int) -> list[tuple[int, int]]:
    recent = history[-window_size:] if len(history) > window_size else history
    all_numbers = [n for draw in recent for n in draw.numbers]
    return Counter(all_numbers).most_common(None)


def _cooccurrence_matrix(
    history: tuple[Draw, ...], window_size: int
) -> dict[int, dict[int, float]]:
    recent = history[-window_size:] if len(history) > window_size else history
    co: dict[int, dict[int, float]] = {
        i: dict.fromkeys(range(game().minimum, game().maximum + 1), 0.0)
        for i in range(game().minimum, game().maximum + 1)
    }
    for draw in recent:
        numbers = draw.numbers
        for i, num1 in enumerate(numbers):
            for num2 in numbers[i + 1 :]:
                co[num1][num2] += 1
                co[num2][num1] += 1
    if len(recent) > 0:
        max_co = len(recent)
        for i in co:
            for j in co[i]:
                co[i][j] = co[i][j] / max_co
    return co


def _cooccurrence_apply_rules(
    hot_numbers: list[int], co_matrix: dict[int, dict[int, float]], cooccurrence_weight: float = 0.3
) -> tuple[int, ...]:
    if len(hot_numbers) <= game().pick_count:
        return _ticket(hot_numbers)

    scores: dict[int, float] = {}
    for i, num in enumerate(hot_numbers):
        rank_score = (len(hot_numbers) - i) / len(hot_numbers)
        co_scores = [co_matrix[num].get(other, 0.0) for other in hot_numbers if other != num]
        co_score = (sum(co_scores) / len(co_scores)) if co_scores else 0.0
        scores[num] = (1 - cooccurrence_weight) * rank_score + cooccurrence_weight * co_score

    sorted_nums = sorted(scores.keys(), key=lambda n: scores[n], reverse=True)
    return _ticket(sorted_nums[: game().pick_count])


def _hot_cooccurrence_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    hot_freq = _cooccurrence_hot_numbers(history, 50)
    hot_nums = [n for n, _ in hot_freq[:20]]
    co_matrix = _cooccurrence_matrix(history, 100)
    return (_cooccurrence_apply_rules(hot_nums, co_matrix),)


_ATTENTION_WEIGHTS: Final = tuple((1.0 + index * 0.1) / 25.5 for index in range(15))


def _attention_replay_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    weighted_frequency: defaultdict[int, float] = defaultdict(float)
    for index, draw in enumerate(history[-15:]):
        weight = _ATTENTION_WEIGHTS[index]
        for number in draw.numbers:
            weighted_frequency[number] += weight
    ranked = sorted(weighted_frequency.items(), key=lambda item: item[1], reverse=True)
    return (_ticket([number for number, _weight in ranked[: game().pick_count]]),)


_ZONE_BALANCE_WINDOWS: Final = (100, 200, 300, 500)


def _variance(values: list[float]) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / len(values)


def _dynamic_zone_partition(
    history: tuple[Draw, ...],
) -> tuple[tuple[tuple[int, ...], ...], float]:
    frequency: Counter[int] = Counter(number for draw in history for number in draw.numbers)
    sorted_pairs = sorted(
        (
            (number, frequency.get(number, 0))
            for number in range(game().minimum, game().maximum + 1)
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    number_of_zones = 4
    zone_size = len(sorted_pairs) // number_of_zones
    remainder = len(sorted_pairs) % number_of_zones
    zones: list[tuple[int, ...]] = []
    start_index = 0
    for index in range(number_of_zones):
        current_size = zone_size + (1 if index < remainder else 0)
        window = sorted_pairs[start_index : start_index + current_size]
        zone = tuple(sorted(number for number, _count in window))
        if zone:
            zones.append(zone)
        start_index += current_size

    zone_means = [sum(frequency.get(number, 0) for number in zone) / len(zone) for zone in zones]
    between_variance = _variance(zone_means)
    within_variances = [
        _variance([float(frequency.get(number, 0)) for number in zone])
        for zone in zones
        if len(zone) > 1
    ]
    average_within = sum(within_variances) / len(within_variances) if within_variances else 1.0
    quality = between_variance / (average_within + 1.0)
    return tuple(zones), min(1.0, quality / 10.0)


def _zone_balance_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    if len(history) > 1 and history[0].draw > history[-1].draw:
        history = tuple(reversed(history))
    zones, _quality = _dynamic_zone_partition(history)
    zone_counts = [0] * len(zones)
    for draw in history[-min(len(history), 80) :]:
        for number in draw.numbers:
            for index, zone in enumerate(zones):
                if min(zone) <= number <= max(zone):
                    zone_counts[index] += 1
                    break

    recent_zone_counts = [0] * len(zones)
    for draw in history[-20:]:
        for number in draw.numbers:
            for index, zone in enumerate(zones):
                if min(zone) <= number <= max(zone):
                    recent_zone_counts[index] += 1
                    break

    total = sum(zone_counts) if sum(zone_counts) > 0 else 1
    recent_total = sum(recent_zone_counts) if sum(recent_zone_counts) > 0 else 1
    targets = [
        round(
            (zone_counts[index] / total * 0.7 + recent_zone_counts[index] / recent_total * 0.3)
            * game().pick_count
        )
        for index in range(len(zones))
    ]
    while sum(targets) < game().pick_count:
        targets[targets.index(min(targets))] += 1
    while sum(targets) > game().pick_count:
        targets[targets.index(max(targets))] -= 1

    frequency: Counter[int] = Counter(number for draw in history for number in draw.numbers)
    predicted: list[int] = []
    for index, zone in enumerate(zones):
        zone_scores: list[tuple[int, float]] = []
        for number in zone:
            recent_frequency = sum(
                1 for draw in history[-30:] for candidate in draw.numbers if candidate == number
            )
            zone_scores.append((number, frequency.get(number, 0) * 0.6 + recent_frequency * 0.4))
        zone_scores.sort(key=lambda item: item[1], reverse=True)
        predicted.extend(number for number, _score in zone_scores[: targets[index]])
    return _ticket(predicted)


def _zone_balance_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    main_500 = _zone_balance_ticket(history[-500:])
    comparisons = tuple(_zone_balance_ticket(history[-window:]) for window in _ZONE_BALANCE_WINDOWS)
    return (main_500, *comparisons)


def _gemini_markov_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    transitions: defaultdict[int, Counter[int]] = defaultdict(Counter)
    for index in range(len(history) - 1):
        for number in set(history[index].numbers):
            for next_number in set(history[index + 1].numbers):
                transitions[number][next_number] += 1
    scores: Counter[int] = Counter()
    for number in set(history[-1].numbers):
        for next_number, count in transitions[number].items():
            scores[next_number] += count
    selected = [number for number, _count in scores.most_common(game().pick_count)]
    for number in range(game().minimum, game().maximum + 1):
        if number not in selected:
            selected.append(number)
        if len(selected) >= game().pick_count:
            break
    return _ticket(selected[: game().pick_count])


def _gemini_statistical_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    frequency: Counter[int] = Counter(number for draw in history[-100:] for number in draw.numbers)
    gaps: dict[int, int] = {}
    for number in range(game().minimum, game().maximum + 1):
        gaps[number] = 0
        for index, draw in enumerate(reversed(history)):
            if number in draw.numbers:
                gaps[number] = index
                break
    scores = {
        number: frequency.get(number, 0) * 0.6 + gaps.get(number, 0) * 0.4
        for number in range(game().minimum, game().maximum + 1)
    }
    ranked = sorted(scores, key=lambda number: scores[number], reverse=True)
    return _ticket(ranked[: game().pick_count])


def _gemini_deviation_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    expected = sum(len(draw.numbers) for draw in history) / game().maximum
    frequency: Counter[int] = Counter(number for draw in history for number in draw.numbers)
    scores = {
        number: expected - frequency.get(number, 0)
        for number in range(game().minimum, game().maximum + 1)
    }
    ranked = sorted(scores, key=lambda number: scores[number], reverse=True)
    return _ticket(ranked[: game().pick_count])


def _gemini_frequency_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    frequency: Counter[int] = Counter(number for draw in history[-50:] for number in draw.numbers)
    return _ticket([number for number, _count in frequency.most_common(game().pick_count)])


def _gemini_trend_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    recent: Counter[int] = Counter(number for draw in history[-20:] for number in draw.numbers)
    medium: Counter[int] = Counter(number for draw in history[-50:-20] for number in draw.numbers)
    scores: dict[int, float] = {}
    for number in range(game().minimum, game().maximum + 1):
        recent_rate = recent.get(number, 0) / 20
        medium_rate = medium.get(number, 0) / 30 if medium.get(number, 0) else 0.01
        scores[number] = recent_rate / max(medium_rate, 0.01)
    ranked = sorted(scores, key=lambda number: scores[number], reverse=True)
    return _ticket(ranked[: game().pick_count])


def _gemini_bayesian_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    prior = 1.0 / game().maximum
    frequency: Counter[int] = Counter(number for draw in history for number in draw.numbers)
    total = sum(frequency.values())
    posterior = {
        number: (frequency.get(number, 0) / total if total > 0 else prior) * prior
        for number in range(game().minimum, game().maximum + 1)
    }
    total_posterior = sum(posterior.values())
    if total_posterior > 0:
        posterior = {number: value / total_posterior for number, value in posterior.items()}
    ranked = sorted(posterior, key=lambda number: -posterior[number])
    return _ticket(ranked[: game().pick_count])


def _gemini_hot_cold_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    recent: Counter[int] = Counter(number for draw in history[-30:] for number in draw.numbers)
    hot = [number for number, _count in recent.most_common(4)]
    cold = [
        number for number in range(game().minimum, game().maximum + 1) if recent.get(number, 0) == 0
    ]
    if len(cold) < 3:
        cold = [number for number, _count in recent.most_common()[-3:]]
    selected = hot[:3] + cold[:3]
    for number in range(game().minimum, game().maximum + 1):
        if number not in selected and len(selected) < game().pick_count:
            selected.append(number)
    return _ticket(selected[: game().pick_count])


def _gemini_phase2_tickets(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return (
        _gemini_markov_ticket(history),
        _gemini_statistical_ticket(history),
        _gemini_deviation_ticket(history),
        _gemini_frequency_ticket(history),
        _gemini_trend_ticket(history),
        _gemini_bayesian_ticket(history),
        _gemini_hot_cold_ticket(history),
    )
