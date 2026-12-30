"""Exhaustive cross-lottery P638 ports, Wave 4 (18 portable families).

These 18 strategy specs preserve the native portfolio order and donor-declared
random protocols of their BIG_LOTTO sources while binding all pool/pick math to
the P638 first-zone GameSpec.  No BIG_LOTTO module is imported.  Complete
tickets, including the canonical second-zone prediction, are composed only by
``P638StrategySpec``.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, defaultdict

from msa.strategies.base import Draw, LotteryType
from msa.strategies.shared.p638_wave1 import P638FirstZoneTicketSet
from msa.strategies.shared.portable_core import (
    POWER_LOTTO_HIGH_HALF,
    bayesian_ticket,
    continuous_temperature,
    deviation_ticket,
    echo_scores,
    frequency_ticket,
    game,
    high_prize_trend_ticket,
    hot_cold_mix_ticket,
    kill_numbers,
    markov_ticket,
    optimized_ensemble_ticket,
    statistical_ticket,
    ticket,
    trend_ticket,
    weighted_candidates,
    zone_balance_ticket,
)


def _as_portfolio(row: tuple[int, ...]) -> P638FirstZoneTicketSet:
    return (row,)


# biglotto_zone_split_3bet_bet1/bet2/bet3 collapse to their one generator.
_ZONE_STRATEGY_ID = "power_biglotto_zone_split_3bet"


def _zone_split_3bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    full_range = game().maximum - game().minimum + 1
    zone_size = full_range // 3
    pools: list[tuple[int, ...]] = []
    for index in range(3):
        start = game().minimum + index * zone_size
        end = game().minimum + (index + 1) * zone_size - 1
        if index == 2:
            end = game().maximum
        pool = tuple(range(max(game().minimum, start - 2), min(game().maximum, end + 2) + 1))
        pools.append(
            pool
            if len(pool) >= game().pick_count
            else tuple(range(game().minimum, game().maximum + 1))
        )
    payload = {
        "strategy_id": _ZONE_STRATEGY_ID,
        "lottery_type": LotteryType.POWER_LOTTO.value,
        "causal_history": [
            {"draw": row.draw, "date": row.date, "numbers": list(row.numbers)} for row in history
        ],
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest, byteorder="big", signed=False))
    return tuple(ticket(rng.sample(list(pool), game().pick_count)) for pool in pools)


def _high_prize_trend_7bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return tuple(
        high_prize_trend_ticket(history, lambda_value)
        for lambda_value in (0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15)
    )


def _core_satellite_pool(history: tuple[Draw, ...], method: str) -> list[int]:
    recent = history[-30:]
    frequency = Counter(number for draw in recent for number in draw.numbers)
    numbers = list(range(game().minimum, game().maximum + 1))
    if method == "hot":
        return sorted(numbers, key=lambda number: frequency.get(number, 0), reverse=True)
    if method == "cold":
        return sorted(numbers, key=lambda number: frequency.get(number, 0))
    if method == "balanced":
        hot = sorted(numbers, key=lambda number: frequency.get(number, 0), reverse=True)
        cold = sorted(numbers, key=lambda number: frequency.get(number, 0))
        result: list[int] = []
        for hot_number, cold_number in zip(hot, cold, strict=True):
            if hot_number not in result:
                result.append(hot_number)
            if cold_number not in result:
                result.append(cold_number)
        return result
    expected = 30 * game().pick_count / game().maximum
    return sorted(numbers, key=lambda number: abs(frequency.get(number, 0) - expected))


def _core_satellite_12bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    rows: list[tuple[int, ...]] = []
    for method in ("mid_frequency", "hot", "cold", "balanced"):
        pool = _core_satellite_pool(history, method)
        anchors = pool[:3]
        satellites = [number for number in pool if number not in anchors]
        satellite_count = game().pick_count - len(anchors)
        used: set[int] = set()
        for _ in range(3):
            selected: list[int] = []
            for number in satellites:
                if number not in used and len(selected) < satellite_count:
                    selected.append(number)
                    used.add(number)
            rows.append(ticket(anchors + selected))
    return tuple(rows)


def _two_bet_final(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    candidates = weighted_candidates(
        (
            (deviation_ticket(history), 2.0),
            (markov_ticket(history), 2.0),
            (statistical_ticket(history), 2.0),
        ),
        limit=15,
    )
    second_candidates = candidates[3:12]
    second: list[int] = []
    for number in second_candidates:
        if (
            number >= POWER_LOTTO_HIGH_HALF
            and sum(item >= POWER_LOTTO_HIGH_HALF for item in second) < 3
        ):
            second.append(number)
    for number in second_candidates:
        if number not in second and len(second) < game().pick_count:
            second.append(number)
    return (ticket(candidates[: game().pick_count]), ticket(second))


def _two_bet_optimizer(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    candidates = weighted_candidates(
        (
            (deviation_ticket(history), 2.0),
            (markov_ticket(history), 1.5),
            (statistical_ticket(history), 1.0),
        ),
        limit=12,
    )
    return (ticket(candidates[: game().pick_count]), ticket(candidates[3 : 3 + game().pick_count]))


def _two_bet_optimizer_v2(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    candidates = weighted_candidates(
        (
            (deviation_ticket(history), 1.5),
            (markov_ticket(history), 1.5),
            (statistical_ticket(history), 1.2),
            (bayesian_ticket(history), 1.0),
            (frequency_ticket(history), 1.0),
        ),
        limit=18,
    )
    return (ticket(candidates[: game().pick_count]), ticket(candidates[4 : 4 + game().pick_count]))


def _tme_optimizer(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return (
        statistical_ticket(history),
        deviation_ticket(history),
        markov_ticket(history),
        hot_cold_mix_ticket(history),
    )


def _two_bet_elite(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    candidates = weighted_candidates(
        (
            (deviation_ticket(history), 2.5),
            (markov_ticket(history), 2.0),
            (statistical_ticket(history), 1.5),
            (zone_balance_ticket(history), 1.5),
            (frequency_ticket(history), 1.0),
        ),
        limit=20,
        excluded=kill_numbers(history, 8),
    )
    second = (
        candidates[game().pick_count : 2 * game().pick_count]
        if len(candidates) >= 2 * game().pick_count
        else candidates[: game().pick_count]
    )
    return (ticket(candidates[: game().pick_count]), ticket(second))


def _optimized_ensemble(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    return _as_portfolio(optimized_ensemble_ticket(history))


def _echo_2bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    temperatures = continuous_temperature(history, 50)
    echoes = echo_scores(history, 5)
    hot_scores = {
        number: temperatures.get(number, 0.5) * 0.75 + echoes.get(number, 0.0) * 0.25
        for number in range(game().minimum, game().maximum + 1)
    }
    cold_scores = {
        number: (1 - temperatures.get(number, 0.5)) * 0.75 + echoes.get(number, 0.0) * 0.25
        for number in range(game().minimum, game().maximum + 1)
    }
    hot = sorted(hot_scores, key=lambda number: hot_scores[number], reverse=True)[
        : game().pick_count
    ]
    used = set(hot)
    cold = [
        number
        for number in sorted(cold_scores, key=lambda item: cold_scores[item], reverse=True)
        if number not in used
    ][: game().pick_count]
    return (ticket(hot), ticket(cold))


def _elite_7bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    source = tuple(reversed(history))
    rows: list[tuple[int, ...]] = []
    for method, window in (
        ("markov", 50),
        ("markov", 100),
        ("deviation", 100),
        ("deviation", 200),
        ("statistical", 100),
        ("statistical", 110),
    ):
        try:
            sample = source[-window:]
            if method == "markov":
                rows.append(markov_ticket(tuple(reversed(sample))))
            elif method == "deviation":
                rows.append(deviation_ticket(sample))
            else:
                rows.append(statistical_ticket(sample))
        except Exception:
            continue
    if rows:
        rows.append(
            ticket(
                [
                    number
                    for number, _value in Counter(n for r in rows for n in r).most_common(
                        game().pick_count
                    )
                ]
            )
        )
    return tuple(rows)


def _variant_history_11bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    rows: list[tuple[int, ...]] = []
    for method, window in (
        ("deviation", 50),
        ("deviation", 100),
        ("deviation", 200),
        ("statistical", 50),
        ("statistical", 100),
        ("statistical", 200),
        ("markov", 50),
        ("markov", 100),
        ("markov", 200),
        ("frequency", 50),
        ("zone_balance", 100),
    ):
        sample = history[-window:]
        if method == "deviation":
            rows.append(deviation_ticket(sample))
        elif method == "statistical":
            try:
                rows.append(statistical_ticket(sample))
            except ValueError as exc:
                if str(exc) != "FROZEN_STATISTICAL_FREQUENCY_FALLBACK_REQUIRED":
                    raise
                rows.append(frequency_ticket(sample))
        elif method == "markov":
            if len(sample) > 1 and sample[0].draw > sample[-1].draw:
                sample = tuple(reversed(sample))
            rows.append(markov_ticket(sample))
        elif method == "frequency":
            rows.append(frequency_ticket(sample))
        else:
            rows.append(zone_balance_ticket(sample))
    return tuple(rows)


def _auto_optimizer_25bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    methods = (
        zone_balance_ticket,
        bayesian_ticket,
        trend_ticket,
        frequency_ticket,
        deviation_ticket,
    )
    return tuple(
        method(history[-window:]) for method in methods for window in (50, 100, 200, 300, 500)
    )


def _ewma_ticket(history: tuple[Draw, ...], value: float) -> tuple[int, ...]:
    weighted: defaultdict[int, float] = defaultdict(float)
    for age, draw in enumerate(reversed(history)):
        for number in draw.numbers:
            weighted[number] += math.exp(-value * age)
    total = sum(weighted.values())
    probabilities = {
        number: weighted.get(number, 0.0) / total
        for number in range(game().minimum, game().maximum + 1)
    }
    return ticket(
        sorted(probabilities, key=lambda number: probabilities[number], reverse=True)[
            : game().pick_count
        ]
    )


def _backtest_10bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    markov_history = history
    if len(history) > 1 and history[0].draw > history[-1].draw:
        markov_history = tuple(reversed(history))
    return (
        markov_ticket(markov_history),
        deviation_ticket(history),
        statistical_ticket(history),
        trend_ticket(history),
        frequency_ticket(history),
        bayesian_ticket(history),
        hot_cold_mix_ticket(history),
        _ewma_ticket(history, 0.03),
        _ewma_ticket(history, 0.10),
        _ewma_ticket(history, 0.15),
    )


def _tme_3bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    markov_history = history
    if len(history) > 1 and history[0].draw > history[-1].draw:
        markov_history = tuple(reversed(history))
    return (statistical_ticket(history), deviation_ticket(history), markov_ticket(markov_history))


def _gemini_v1_2bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    markov_history = history
    if len(history) > 1 and history[0].draw > history[-1].draw:
        markov_history = tuple(reversed(history))
    candidates = weighted_candidates(
        (
            (deviation_ticket(history), 2.0),
            (markov_ticket(markov_history), 1.5),
            (statistical_ticket(history), 1.0),
        ),
        limit=12,
    )
    return (ticket(candidates[: game().pick_count]), ticket(candidates[3 : 3 + game().pick_count]))


def _five_me_5bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    markov_history = history
    if len(history) > 1 and history[0].draw > history[-1].draw:
        markov_history = tuple(reversed(history))
    return (
        statistical_ticket(history),
        deviation_ticket(history),
        markov_ticket(markov_history),
        hot_cold_mix_ticket(history),
        trend_ticket(history),
    )


def _smart_2bet(history: tuple[Draw, ...]) -> P638FirstZoneTicketSet:
    frequency = Counter(number for draw in history[-50:] for number in draw.numbers)
    conservative = ticket(
        [
            number
            for number, _value in sorted(frequency.items(), key=lambda item: (-item[1], item[0]))
        ][: game().pick_count]
    )
    return (conservative, deviation_ticket(tuple(reversed(history))))
