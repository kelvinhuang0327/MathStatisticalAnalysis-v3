"""539 successor predictors that preserve their donor's history ordering."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import cast

from msa.strategies.base import Draw
from msa.strategies.shared import b649_batch15_cross_lottery_core as batch
from msa.strategies.shared import portable_core as core
from msa.strategies.shared import portable_wave3 as wave3
from msa.strategies.shared import portable_wave4 as wave4
from msa.strategies.shared import portable_wave5 as wave5
from msa.strategies.t539.source_parity_zone import (
    _source_frequency_ticket,
    source_zone_balance_ticket,
)


def source_markov_ticket(history: tuple[Draw, ...]) -> tuple[int, ...]:
    """Mirror the source engine's comparison of the first and last draw IDs."""
    if len(history) > 1 and history[0].draw > history[-1].draw:
        history = tuple(reversed(history))
    return core.markov_ticket(history)


def source_tme_optimizer(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return (
        core.statistical_ticket(history),
        core.deviation_ticket(history),
        source_markov_ticket(history),
        core.hot_cold_mix_ticket(history),
    )


def source_variant_history(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    # The original port already implements the donor's windowing and Markov order.
    original = wave4._variant_history_11bet(history)
    source_zone = source_zone_balance_ticket(cast(tuple[Draw, ...], history[-100:]))
    return (*original[:-1], source_zone)


def newest_first(history: tuple[Draw, ...]) -> tuple[Draw, ...]:
    """Mirror the source database's newest-to-oldest return order."""
    return tuple(reversed(history))


def source_two_bet(history: tuple[Draw, ...], mode: str) -> tuple[tuple[int, ...], ...]:
    desc = newest_first(history)
    if mode == "v2":
        parts = (
            (core.deviation_ticket(desc), 1.5),
            (source_markov_ticket(desc), 1.5),
            (core.statistical_ticket(desc), 1.2),
            (core.bayesian_ticket(desc), 1.0),
            (_source_frequency_ticket(cast(tuple[Draw, ...], desc)), 1.0),
        )
        candidates = core.weighted_candidates(parts, limit=18)
        return (core.ticket(candidates[:5]), core.ticket(candidates[4:9]))
    if mode == "elite":
        parts = (
            (core.deviation_ticket(desc), 2.5),
            (source_markov_ticket(desc), 2.0),
            (core.statistical_ticket(desc), 1.5),
            (source_zone_balance_ticket(cast(tuple[Draw, ...], desc)), 1.5),
            (_source_frequency_ticket(cast(tuple[Draw, ...], desc)), 1.0),
        )
        candidates = core.weighted_candidates(parts, limit=20, excluded=core.kill_numbers(desc, 8))
        second = candidates[5:10] if len(candidates) >= 10 else candidates[:5]
        return (core.ticket(candidates[:5]), core.ticket(second))
    weights = (2.0, 2.0, 2.0) if mode == "final" else (2.0, 1.5, 1.0)
    parts = (
        (core.deviation_ticket(desc), weights[0]),
        (source_markov_ticket(desc), weights[1]),
        (core.statistical_ticket(desc), weights[2]),
    )
    candidates = core.weighted_candidates(parts, limit=15 if mode == "final" else 12)
    if mode != "final":
        return (core.ticket(candidates[:5]), core.ticket(candidates[3:8]))
    pool = candidates[3:12]
    second = [n for n in pool if n >= core.POWER_LOTTO_HIGH_HALF][:3]
    for n in pool:
        if n not in second and len(second) < 5:
            second.append(n)
    return (core.ticket(candidates[:5]), core.ticket(second))


def source_gemini_v1(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_two_bet(history, "optimizer")


def source_optimizer_v2(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_two_bet(history, "v2")


def source_optimizer_final(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_two_bet(history, "final")


def source_elite(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_two_bet(history, "elite")


def source_enhanced_dual(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    desc = newest_first(history)
    excluded = wave5._negative_excluded(desc)
    first = source_zone_balance_ticket(cast(tuple[Draw, ...], history[-500:]))
    second = wave5._bayesian_desc_ticket(history[-300:])
    if excluded:
        first = wave5._filter_prediction(first, excluded, desc)
        second = wave5._filter_prediction(second, excluded, desc)
    return (core.ticket(first), core.ticket(second))


def source_phase2(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    recent = Counter(number for draw in history[-30:] for number in draw.numbers)
    hot = [number for number, _ in recent.most_common(4)]
    cold = [number for number in range(1, 40) if recent.get(number, 0) == 0]
    if len(cold) < 2:
        cold = [number for number, _ in recent.most_common()[-2:]]
    selected = hot[:3] + cold[:2]
    for number in range(1, 40):
        if number not in selected and len(selected) < 5:
            selected.append(number)
    return (
        wave3._gemini_markov_ticket(history),
        wave3._gemini_statistical_ticket(history),
        wave3._gemini_deviation_ticket(history),
        wave3._gemini_frequency_ticket(history),
        wave3._gemini_trend_ticket(history),
        wave3._gemini_bayesian_ticket(history),
        wave3._ticket(selected[:5]),
    )


def source_engine(method: str, history: tuple[Draw, ...]) -> tuple[int, ...]:
    if method == "markov":
        return source_markov_ticket(history)
    if method == "zone_balance":
        return source_zone_balance_ticket(cast(tuple[Draw, ...], history))
    return wave5._engine_output(method, history)


def source_dms(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    methods = (
        "frequency",
        "bayesian",
        "markov",
        "trend",
        "deviation",
        "statistical",
        "zone_balance",
        "hot_cold_mix",
    )
    performance: Counter[str] = Counter()
    for index in range(10, 30):
        offset = 30 - index
        actual = set(history[-offset].numbers)
        for method in methods:
            try:
                performance[method] += len(set(source_engine(method, history[:-offset])) & actual)
            except Exception:
                continue
    rows: list[tuple[int, ...]] = []
    for method, _ in performance.most_common(3):
        try:
            rows.append(source_engine(method, history))
        except Exception:
            continue
    while len(rows) < 3:
        rows.append(core.statistical_ticket(history))
    return tuple(rows)


def source_hpsb(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    methods = ("hot_cold_mix", "markov", "deviation", "trend", "statistical")
    if len(history) < 20:
        votes: defaultdict[int, float] = defaultdict(float)
        for name, weight in (
            ("statistical", 1.5),
            ("markov", 2.0),
            ("repeat_booster", 1.2),
            ("bayesian", 1.5),
            ("hot_cold_mix", 1.2),
            ("deviation", 0.8),
        ):
            try:
                values = (
                    core.repeat_booster_ticket(history)
                    if name == "repeat_booster"
                    else source_engine(name, history)
                )
                for rank, number in enumerate(values):
                    votes[number] += weight * (0.8 + 0.2 * ((5 - rank) / 5))
            except ValueError:
                continue
        return (wave5._apply_zdp(sorted(votes, key=lambda number: votes[number], reverse=True)),)
    performance: Counter[str] = Counter()
    for name in methods:
        for index in range(len(history) - 15, len(history)):
            if index <= 0:
                continue
            try:
                if (
                    len(set(source_engine(name, history[:index])) & set(history[index].numbers))
                    >= 3
                ):
                    performance[name] += 1
            except ValueError:
                continue
    chosen = performance.most_common(1)[0][0] if performance else "hot_cold_mix"
    return (wave5._apply_zdp(list(source_engine(chosen, history))),)


def source_asm(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    top = core.weighted_candidates(
        (
            (core.deviation_ticket(history), 2.0),
            (source_markov_ticket(history), 1.5),
            (core.statistical_ticket(history), 1.0),
        ),
        limit=15,
        excluded=core.kill_numbers(history, 10),
    )
    return tuple(
        core.ticket([top[index] for index in indices])
        for indices in (
            (0, 1, 2, 3, 4),
            (0, 1, 5, 6, 7),
            (2, 3, 4, 8, 9),
        )
    )


def source_cag(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    candidates = core.weighted_candidates(
        (
            (core.deviation_ticket(history), 2.0),
            (source_markov_ticket(history), 1.5),
            (core.statistical_ticket(history), 1.0),
        ),
        limit=15,
        excluded=core.kill_numbers(history, 10),
    )
    matrix = wave5._cooccurrence_matrix(history)
    rows: list[tuple[int, ...]] = []
    for anchor in candidates[:3]:
        companions = [(n, matrix[anchor][n]) for n in set(candidates) if n != anchor]
        companions.sort(key=lambda pair: (pair[1], -candidates.index(pair[0])), reverse=True)
        rows.append(core.ticket([anchor, *(number for number, _ in companions[:4])]))
    return tuple(rows)


def source_batch_dms(history: tuple[Draw, ...], solo: bool) -> tuple[tuple[int, ...], ...]:
    def predict(name: str, rows: tuple[Draw, ...]) -> tuple[int, ...]:
        numbers = tuple(row.numbers for row in rows)
        if name == "markov" and len(rows) > 1 and rows[0].draw > rows[-1].draw:
            numbers = tuple(reversed(numbers))
        return dict(batch._DMS_METHODS)[name](numbers, batch.DAILY539_GAME)

    if solo and len(history) <= 50:
        return (predict("hot_cold_mix", history),)
    scores: list[tuple[str, int]] = []
    for name, _ in batch._DMS_METHODS:
        hits = 0
        for index in range(len(history) - 15, len(history)):
            if index <= 0:
                continue
            try:
                if len(set(predict(name, history[:index])) & set(history[index].numbers)) >= 3:
                    hits += 1
            except ValueError:
                continue
        scores.append((name, hits))
    scores.sort(key=lambda pair: pair[1], reverse=True)
    result: list[tuple[int, ...]] = []
    for name, _ in scores[: 1 if solo else 2]:
        try:
            result.append(predict(name, history))
        except ValueError:
            if solo:
                raise
    return tuple(result)


def source_dms_solo(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_batch_dms(history, True)


def source_dm_dms(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    return source_batch_dms(history, False)
