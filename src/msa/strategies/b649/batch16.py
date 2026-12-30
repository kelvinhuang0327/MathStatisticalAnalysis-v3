"""BigLotto native-strategy Batch02 publication plus the current-main Markov
adapter. The four Batch02 adapters below are thin ports from donor commit
``49a25effa62fc24f40789c16be6f11bdfb41a4a9``; the Markov adapter was already
authoritative on current main and is preserved unchanged.

Source: ``tools/backtest_biglotto_markov_4bet.py`` -- ``generate_ts3_markov4``
(``strategy_id legacy_biglotto__backtest_biglotto_markov_4bet__aefb54eb345b``,
``method_family markov``). No algorithm was changed, tuned, or "improved"
during the port.

The Batch03 local Markov implementation is intentionally not present in this
module; current main remains the sole owner of that canonical ID, and no
evaluation lineage is transferred between the differing implementations.

``fourier_rhythm_bet`` (bet 1 of the donor's Triple-Strike baseline) is the
only donor function needing numeric reimplementation: the donor computes a
``scipy.fft.fft`` peak-frequency score; this port follows the pure-Python
DFT technique ``daily539_fourier4.py``'s ``_fourier_scores`` already
established for this adapter family (shared per-bin cos/sin sums computed
once, then each number's mean-subtracted coefficient recovered via the
algebraic identity ``hit_sum - mean * all_sum``, which preserves the same
exact-zero cancellation as numpy's ``series - series.mean()`` for a
constant bitstream), adapted for this donor's own frequency range: plain
``fft``/``fftfreq``'s strictly-positive bins with the Nyquist bin
*excluded* (``max_positive_bin = (width - 1) // 2``, not ``daily539_
fourier4``'s Nyquist-inclusive ``width // 2``), plus this donor's own
extra ``2 < period < window / 2`` acceptance gate before a number's score
is set to anything other than ``0.0``. Verified byte-for-byte against the
real donor executed under a numpy/scipy interpreter (donor's own DB import
stubbed out) across 16 history lengths from 150 to 1200 -- see this
adapter's test module for the golden fixtures and how they were produced.

One donor tie-break is intentionally not reproduced: the final ranking
(``np.argsort(scores[1:])[::-1]``) inherits numpy's default ``argsort``
sort kind, which numpy's own documentation does not guarantee is stable --
there is no single well-defined "donor tie-break" to replicate, only one
particular numpy build's unspecified behavior. This port breaks ties by
ascending number instead, the same documented, deterministic convention
this adapter family already uses in ``daily539_fourier4.py``'s
``_ranked_all``. Ties only arise between numbers that both score exactly
``0.0`` (having failed the hit-count or period-range gate) or, in
principle, between two numbers whose continuous-valued scores happen to
collide exactly; neither was ever observed across this port's own 16-length
verification sweep.

``cold_numbers_bet``'s own ``use_sum_constraint`` and ``pool_size``
parameters, and ``markov_orthogonal_bet``'s own ``markov_window``
parameter, are hardcoded to the donor's own defaults below because
``generate_triple_strike``/``generate_ts3_markov4`` -- the donor's only
production entrypoints, and the only call path this port exposes -- never
override them; the donor's own ``main()`` Phase-6 window-sensitivity sweep
that *does* vary ``markov_window`` is research/reporting code, not a second
production configuration.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import cos, hypot, pi, sin, sqrt
from typing import Any

from msa.strategies.b649.anti_consensus import LegacyNumpyRandomState
from msa.strategies.base import Draw, LotteryType, PortfolioBetAdapter

_CoveringLegacyNumpyRandomState = LegacyNumpyRandomState


_MIN_NUM = 1


_MAX_NUM = 49


_PICK = 6


_MIN_HISTORY = 150  # donor's own MIN_HISTORY_BUFFER


_FOURIER_WINDOW = 500


_COLD_WINDOW = 100


_COLD_POOL_SIZE = 12


_TAIL_WINDOW = 100


_MARKOV_WINDOW = 100


_SUM_WINDOW = 300


def _sum_target(history: tuple[Draw, ...]) -> tuple[float, float]:
    """Port ``_sum_target``: a mean-reversion sum-range target derived from
    the trailing ``_SUM_WINDOW`` draws' own sum distribution."""

    recent = history[-_SUM_WINDOW:] if len(history) >= _SUM_WINDOW else history
    sums = [sum(row.numbers) for row in recent]
    mean = sum(sums) / len(sums)
    variance = sum((value - mean) ** 2 for value in sums) / len(sums)
    sigma = sqrt(variance)
    last_sum = sum(history[-1].numbers)
    if last_sum < mean - 0.5 * sigma:
        return mean, mean + sigma
    if last_sum > mean + 0.5 * sigma:
        return mean - sigma, mean
    return mean - 0.5 * sigma, mean + 0.5 * sigma


def _fourier_rhythm_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Port ``fourier_rhythm_bet``'s per-number score -- see module
    docstring for the pure-Python DFT technique and its one documented
    tie-break deviation."""

    recent = history[-_FOURIER_WINDOW:] if len(history) >= _FOURIER_WINDOW else history
    width = len(recent)
    max_positive_bin = (width - 1) // 2

    hit_positions_by_number: dict[int, tuple[int, ...]] = {
        number: tuple(index for index, row in enumerate(recent) if number in row.numbers)
        for number in range(_MIN_NUM, _MAX_NUM + 1)
    }

    all_cos_by_bin: list[float] = [0.0] * (max_positive_bin + 1)
    all_sin_by_bin: list[float] = [0.0] * (max_positive_bin + 1)
    for frequency_bin in range(1, max_positive_bin + 1):
        angle_scale = 2.0 * pi * frequency_bin / width
        total_cos = 0.0
        total_sin = 0.0
        for position in range(width):
            angle = angle_scale * position
            total_cos += cos(angle)
            total_sin += sin(angle)
        all_cos_by_bin[frequency_bin] = total_cos
        all_sin_by_bin[frequency_bin] = total_sin

    scores: dict[int, float] = {}
    for number in range(_MIN_NUM, _MAX_NUM + 1):
        hit_positions = hit_positions_by_number[number]
        if len(hit_positions) < 2:
            scores[number] = 0.0
            continue
        mean = len(hit_positions) / width

        best_magnitude = -1.0
        best_frequency_bin = 0
        for frequency_bin in range(1, max_positive_bin + 1):
            angle_scale = 2.0 * pi * frequency_bin / width
            hit_cos = 0.0
            hit_sin = 0.0
            for position in hit_positions:
                angle = angle_scale * position
                hit_cos += cos(angle)
                hit_sin += sin(angle)
            real = hit_cos - mean * all_cos_by_bin[frequency_bin]
            imaginary = hit_sin - mean * all_sin_by_bin[frequency_bin]
            magnitude = hypot(real, imaginary)
            if magnitude > best_magnitude:
                best_magnitude = magnitude
                best_frequency_bin = frequency_bin

        if best_frequency_bin == 0:
            scores[number] = 0.0
            continue
        period = width / best_frequency_bin
        if not (2.0 < period < width / 2.0):
            scores[number] = 0.0
            continue
        last_hit = hit_positions[-1]
        gap = (width - 1) - last_hit
        scores[number] = 1.0 / (abs(gap - period) + 1.0)

    return scores


def _fourier_rhythm_bet(history: tuple[Draw, ...]) -> tuple[int, ...]:
    """Port ``fourier_rhythm_bet`` (``window=500``, the donor's own
    default -- the only value ``generate_triple_strike`` ever uses)."""

    scores = _fourier_rhythm_scores(history)
    ranked = sorted(range(_MIN_NUM, _MAX_NUM + 1), key=lambda number: -scores[number])
    return tuple(sorted(ranked[:_PICK]))


def _cold_numbers_bet(
    history: tuple[Draw, ...],
    exclude: frozenset[int],
) -> tuple[int, ...]:
    """Port ``cold_numbers_bet`` (``window=100, pool_size=12,
    use_sum_constraint=True`` -- the donor's own defaults and the only
    values ``generate_triple_strike`` ever uses)."""

    recent = history[-_COLD_WINDOW:] if len(history) >= _COLD_WINDOW else history
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)
    candidates = [number for number in range(_MIN_NUM, _MAX_NUM + 1) if number not in exclude]
    sorted_cold = sorted(candidates, key=lambda number: frequency.get(number, 0))

    if len(history) < 2 or _COLD_POOL_SIZE <= _PICK:
        return tuple(sorted(sorted_cold[:_PICK]))

    pool = sorted_cold[:_COLD_POOL_SIZE]
    low, high = _sum_target(history)
    mid = (low + high) / 2.0

    best_combo: tuple[int, ...] | None = None
    best_distance = float("inf")
    best_in_range = False
    for combo in combinations(pool, _PICK):
        combo_sum = sum(combo)
        in_range = low <= combo_sum <= high
        distance = abs(combo_sum - mid)
        if in_range and (not best_in_range or distance < best_distance):
            best_combo, best_distance, best_in_range = combo, distance, True
        elif not in_range and not best_in_range and distance < best_distance:
            best_combo, best_distance = combo, distance

    if best_combo is None:
        return tuple(sorted(pool[:_PICK]))
    return tuple(sorted(best_combo))


def _tail_balance_bet(
    history: tuple[Draw, ...],
    exclude: frozenset[int],
) -> tuple[int, ...]:
    """Port ``tail_balance_bet`` (``window=100``, the donor's own default
    and the only value ``generate_triple_strike`` ever uses)."""

    recent = history[-_TAIL_WINDOW:] if len(history) >= _TAIL_WINDOW else history
    frequency: Counter[int] = Counter(number for row in recent for number in row.numbers)

    tail_groups: dict[int, list[tuple[int, int]]] = {tail: [] for tail in range(10)}
    for number in range(_MIN_NUM, _MAX_NUM + 1):
        if number not in exclude:
            tail_groups[number % 10].append((number, frequency.get(number, 0)))
    for tail in tail_groups:
        tail_groups[tail].sort(key=lambda item: item[1], reverse=True)

    available_tails = sorted(
        (tail for tail in range(10) if tail_groups[tail]),
        key=lambda tail: tail_groups[tail][0][1] if tail_groups[tail] else 0,
        reverse=True,
    )
    index_in_group = dict.fromkeys(range(10), 0)

    selected: list[int] = []
    while len(selected) < _PICK:
        added = False
        for tail in available_tails:
            if len(selected) >= _PICK:
                break
            if index_in_group[tail] < len(tail_groups[tail]):
                number, _count = tail_groups[tail][index_in_group[tail]]
                if number not in selected:
                    selected.append(number)
                    added = True
                index_in_group[tail] += 1
        if not added:
            break

    if len(selected) < _PICK:
        remaining = [
            number
            for number in range(_MIN_NUM, _MAX_NUM + 1)
            if number not in selected and number not in exclude
        ]
        remaining.sort(key=lambda number: frequency.get(number, 0), reverse=True)
        selected.extend(remaining[: _PICK - len(selected)])

    return tuple(sorted(selected[:_PICK]))


def _markov_orthogonal_bet(
    history: tuple[Draw, ...],
    exclude: frozenset[int],
) -> tuple[int, ...]:
    """Port ``markov_orthogonal_bet`` (``markov_window=100``, the donor's
    own default and the only value ``generate_ts3_markov4`` ever uses)."""

    window = min(_MARKOV_WINDOW, len(history))
    recent = history[-window:]

    transitions: Counter[tuple[int, int]] = Counter()
    for i in range(len(recent) - 1):
        for previous_number in recent[i].numbers:
            for next_number in recent[i + 1].numbers:
                transitions[(previous_number, next_number)] += 1

    if len(history) < 2:
        candidates = [number for number in range(_MIN_NUM, _MAX_NUM + 1) if number not in exclude]
        return tuple(sorted(candidates[:_PICK]))

    last_draw_numbers = history[-1].numbers
    scores: Counter[int] = Counter()
    for previous_number in last_draw_numbers:
        for number in range(_MIN_NUM, _MAX_NUM + 1):
            scores[number] += transitions.get((previous_number, number), 0)

    candidates = [
        (number, scores[number])
        for number in range(_MIN_NUM, _MAX_NUM + 1)
        if number not in exclude
    ]
    candidates.sort(key=lambda item: -item[1])
    selected = [number for number, _score in candidates[:_PICK]]

    if len(selected) < _PICK:
        remaining = [
            number
            for number in range(_MIN_NUM, _MAX_NUM + 1)
            if number not in exclude and number not in selected
        ]
        selected.extend(remaining[: _PICK - len(selected)])

    return tuple(sorted(selected[:_PICK]))


def _generate_triple_strike(
    history: tuple[Draw, ...],
) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    """Port ``generate_triple_strike`` (exact replica of the donor's
    already-verified Triple Strike 3-bet baseline)."""

    bet1 = _fourier_rhythm_bet(history)
    bet2 = _cold_numbers_bet(history, exclude=frozenset(bet1))
    bet3 = _tail_balance_bet(history, exclude=frozenset(bet1) | frozenset(bet2))
    return bet1, bet2, bet3


def _generate_ts3_markov4(history: tuple[Draw, ...]) -> tuple[tuple[int, ...], ...]:
    """Port ``generate_ts3_markov4``: Triple Strike 3-bet baseline plus one
    Markov-transition orthogonal 4th bet restricted to numbers the first
    three bets did not already use."""

    bet1, bet2, bet3 = _generate_triple_strike(history)
    used = frozenset(bet1) | frozenset(bet2) | frozenset(bet3)
    bet4 = _markov_orthogonal_bet(history, exclude=used)
    return bet1, bet2, bet3, bet4


class BigLottoTs3Markov4betAdapter(PortfolioBetAdapter):
    """Triple Strike 3-bet baseline (Fourier rhythm / sum-constrained cold /
    tail balance) plus one Markov-transition orthogonal 4th bet, restricted
    to numbers the first three bets did not already use."""

    strategy_id = "legacy_biglotto__backtest_biglotto_markov_4bet__aefb54eb345b"
    min_history = _MIN_HISTORY
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = 4

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        return _generate_ts3_markov4(history)


_GUM_STRATEGY_ID = "legacy_biglotto__predict_evolutionary_gum__b3e96cf483b0"


_GUM_WINDOW = 150


_GUM_CONSENSUS_N_BETS = 4


_GUM_NATIVE_TICKET_COUNT = 2


def _gum_cluster_pivot_bets(
    history: tuple[Draw, ...], *, window: int, n_bets: int
) -> list[list[int]]:
    """Port of ``StrategyLeaderboard.strat_cluster_pivot``."""

    recent = history[-window:]
    cooccur: Counter[tuple[int, int]] = Counter()
    for row in recent:
        nums = sorted(row.numbers)
        for pair in combinations(nums, 2):
            cooccur[pair] += 1

    num_scores: Counter[int] = Counter()
    for (a, b), count in cooccur.items():
        num_scores[a] += count
        num_scores[b] += count
    centers = [number for number, _count in num_scores.most_common(n_bets)]

    bets: list[list[int]] = []
    exclude: set[int] = set()
    for center in centers:
        candidates: Counter[int] = Counter()
        for (a, b), count in cooccur.items():
            if a == center and b not in exclude:
                candidates[b] += count
            elif b == center and a not in exclude:
                candidates[a] += count

        bet = [center]
        for number, _count in candidates.most_common(5):
            bet.append(number)

        if len(bet) < 6:
            for number in range(1, _MAX_NUM + 1):
                if number not in bet and number not in exclude:
                    bet.append(number)
                if len(bet) == 6:
                    break

        bets.append(sorted(bet))
        exclude.update(bet[:2])
    return bets


def _gum_consensus_scores(history: tuple[Draw, ...]) -> dict[int, float]:
    """Port of ``EvolutionaryGUM.get_consensus_scores`` for the sole
    ``stable_recipe`` this port ever reaches (see module docstring)."""

    bets = _gum_cluster_pivot_bets(history, window=_GUM_WINDOW, n_bets=_GUM_CONSENSUS_N_BETS)
    scores: dict[int, float] = defaultdict(float)
    for bet in bets:
        for number in bet:
            scores[number] += 1.0 / 4.0
    return scores


def _gum_validate_combination(numbers: list[int]) -> bool:
    """Port of ``EvolutionaryGUM.validate_combination``'s BIG_LOTTO branch."""

    total = sum(numbers)
    if not (100 <= total <= 200):
        return False
    evens = len([number for number in numbers if number % 2 == 0])
    if evens < 1 or evens > 5:
        return False
    ordered = sorted(numbers)
    consecutive_groups = sum(1 for i in range(len(ordered) - 1) if ordered[i + 1] - ordered[i] == 1)
    return consecutive_groups <= 2


def _gum_select_bets(ranked_numbers: list[int], num_bets: int) -> list[list[int]]:
    """Port of ``EvolutionaryGUM.predict``'s selection loop.

    The donor wraps this in ``for offset in range(30): if found: break``,
    but every iteration recomputes an identical ``base_ptr`` and
    candidate/swap search (``offset`` itself is never read in the loop
    body): the first iteration either succeeds or the following 29 repeat
    the identical, already-failed computation. Reproduced as a single pass
    -- the same final state, not a behavior change (matching wave 14's own
    precedent for a donor-redundant loop).
    """

    bets: list[list[int]] = []
    next_start_idx = 0
    total = len(ranked_numbers)
    for _ in range(num_bets):
        found = False
        base_ptr = next_start_idx
        if base_ptr + 6 <= total:
            candidate = sorted(ranked_numbers[base_ptr : base_ptr + 6])
            if _gum_validate_combination(candidate):
                bets.append(candidate)
                next_start_idx += 6
                found = True
            else:
                for swap_idx in range(base_ptr + 6, min(base_ptr + 50, total)):
                    alt_candidate = sorted(
                        (*ranked_numbers[base_ptr : base_ptr + 5], ranked_numbers[swap_idx])
                    )
                    if _gum_validate_combination(alt_candidate):
                        bets.append(alt_candidate)
                        next_start_idx = base_ptr + 6
                        found = True
                        break
        if not found:
            bets.append(sorted(ranked_numbers[next_start_idx : next_start_idx + 6]))
            next_start_idx += 6
    return bets


class BigLottoPredictEvolutionaryGumAdapter(PortfolioBetAdapter):
    """Evolutionary GUM Frontier/Adaptive-Stacking Predictor -- a
    2-native-ticket portfolio. See module docstring for the frontier-library
    dead-branch and ``strategy_leaderboard.py`` dependency notes.

    Numeric tie-breaking: the donor ranks numbers via ``numpy.argsort(...)
    [::-1]`` (ascending-stable, then reversed) -- reversing an
    ascending-stable order also reverses tied keys' order, so for equal
    scores the *larger* number ranks higher. Reproduced via
    ``sorted(..., key=...)[::-1]``, not ``sorted(..., reverse=True)``.

    ``min_history=150`` matches the recipe's own ``window=150`` -- the
    natural scale at which ``strat_cluster_pivot``'s co-occurrence
    statistics are meaningful.
    """

    strategy_id = _GUM_STRATEGY_ID
    min_history = _GUM_WINDOW
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = _GUM_NATIVE_TICKET_COUNT

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        scores = _gum_consensus_scores(history)
        ranked_numbers = sorted(range(1, _MAX_NUM + 1), key=lambda number: scores.get(number, 0.0))
        ranked_numbers.reverse()
        bets = _gum_select_bets(ranked_numbers, _GUM_NATIVE_TICKET_COUNT)
        return tuple(tuple(bet) for bet in bets)


_APRIORI_STRATEGY_ID = "legacy_biglotto__backtest_apriori__2abb53765703"


_APRIORI_WINDOW = 150


_APRIORI_MIN_SUPPORT = 3


_APRIORI_MIN_CONFIDENCE = 0.4


_APRIORI_NATIVE_TICKET_COUNT = 13


@dataclass(frozen=True, slots=True)
class _AprioriRule:
    antecedent: tuple[int, ...]
    consequent: int
    confidence: float


def _apriori_mine_frequent_itemsets(
    history: Sequence[Draw], *, min_support: int
) -> dict[tuple[int, ...], int]:
    """Port of ``BigLottoAprioriPredictor.mine_frequent_itemsets``."""

    counts: Counter[tuple[int, ...]] = Counter()
    for row in history:
        nums = sorted(row.numbers)
        for number in nums:
            counts[(number,)] += 1
        for pair in combinations(nums, 2):
            counts[pair] += 1
        for trio in combinations(nums, 3):
            counts[trio] += 1
    return {itemset: count for itemset, count in counts.items() if count >= min_support}


def _apriori_generate_rules(
    frequent_itemsets: dict[tuple[int, ...], int], *, min_confidence: float
) -> list[_AprioriRule]:
    """Port of ``BigLottoAprioriPredictor.generate_rules``. Support is
    monotone under sub-itemsets, so every ``antecedent`` split from a
    qualifying itemset is guaranteed already present in
    ``frequent_itemsets``."""

    rules: list[_AprioriRule] = []
    for itemset, support_union in frequent_itemsets.items():
        if len(itemset) < 2:
            continue
        for consequent in itemset:
            antecedent = tuple(sorted(set(itemset) - {consequent}))
            support_antecedent = frequent_itemsets.get(antecedent)
            if support_antecedent is None:
                continue
            confidence = support_union / support_antecedent
            if confidence >= min_confidence:
                rules.append(
                    _AprioriRule(
                        antecedent=antecedent, consequent=consequent, confidence=confidence
                    )
                )
    return sorted(rules, key=lambda rule: rule.confidence, reverse=True)


def _apriori_fallback_random(
    strategy_id: str, history: Sequence[Draw], bet_index: int
) -> random.Random:
    """Deterministic replacement for the donor's unseeded ``random.sample``
    fallback -- a local RNG derived from a canonical hash of the exact
    causal inputs, never touching the process-global ``random`` module
    (see module docstring NUMPY_SUBSTITUTION/RNG note)."""

    payload: dict[str, Any] = {
        "strategy_id": strategy_id,
        "lottery_type": LotteryType.BIG_LOTTO.value,
        "bet_index": bet_index,
        "causal_history": [
            {"draw": row.draw, "date": row.date, "numbers": list(row.numbers)} for row in history
        ],
    }
    preimage = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(preimage.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "big")
    return random.Random(seed)


def _apriori_backtest_bets(
    history: tuple[Draw, ...], *, num_bets: int, window: int, strategy_id: str
) -> list[list[int]]:
    """Port of ``BacktestApriori.predict_for_backtest``."""

    recent_history = history[-window:]
    frequent = _apriori_mine_frequent_itemsets(recent_history, min_support=_APRIORI_MIN_SUPPORT)
    rules = _apriori_generate_rules(frequent, min_confidence=_APRIORI_MIN_CONFIDENCE)

    bets: list[list[int]] = []
    used_antecedents: set[tuple[int, ...]] = set()

    for bet_index in range(num_bets):
        target_rule: _AprioriRule | None = None
        for rule in rules:
            if rule.antecedent not in used_antecedents:
                target_rule = rule
                used_antecedents.add(rule.antecedent)
                break

        if target_rule is None:
            rng = _apriori_fallback_random(strategy_id, recent_history, bet_index)
            bets.append(sorted(rng.sample(range(1, _MAX_NUM + 1), 6)))
            continue

        current_numbers = sorted(set(target_rule.antecedent) | {target_rule.consequent})

        while len(current_numbers) < 6:
            last_number = current_numbers[-1]
            candidates = [
                rule
                for rule in rules
                if rule.consequent not in current_numbers
                and (
                    rule.antecedent == (last_number,)
                    or (len(rule.antecedent) == 1 and rule.antecedent[0] in current_numbers)
                )
            ]
            if candidates:
                candidates.sort(key=lambda rule: rule.confidence, reverse=True)
                best_next = candidates[0].consequent
            else:
                remaining = [n for n in range(1, _MAX_NUM + 1) if n not in current_numbers]
                if not remaining:
                    break
                best_next = remaining[bet_index % len(remaining)]
            current_numbers.append(best_next)
            current_numbers = sorted(set(current_numbers))

        bets.append(sorted(current_numbers[:6]))

    return bets


class BigLottoBacktestAprioriAdapter(PortfolioBetAdapter):
    """Apriori association-rule backtest predictor -- a 13-native-ticket
    portfolio. See module docstring for the inherited-mining and
    deterministic-fallback notes."""

    strategy_id = _APRIORI_STRATEGY_ID
    min_history = _APRIORI_WINDOW
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = _APRIORI_NATIVE_TICKET_COUNT

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        bets = _apriori_backtest_bets(
            history,
            num_bets=_APRIORI_NATIVE_TICKET_COUNT,
            window=_APRIORI_WINDOW,
            strategy_id=self.strategy_id,
        )
        return tuple(tuple(bet) for bet in bets)


_COVERING_STRATEGY_ID = "legacy_biglotto__covering_strategy_research__214ecc206fc9"


_COVERING_MIN_HISTORY = 200


_COVERING_GROUP_SIZE = 5


_COVERING_NATIVE_TICKET_COUNT = 40


def _covering_zero_overlap(n_bets: int, *, seed: int) -> list[list[int]]:
    """Port of ``gen_zero_overlap``."""

    rng = random.Random(seed)
    take = min(6 * n_bets, _MAX_NUM)
    nums = rng.sample(range(1, _MAX_NUM + 1), take)
    bets: list[list[int]] = []
    for i in range(n_bets):
        start = i * 6
        if start + 6 <= len(nums):
            bets.append(sorted(nums[start : start + 6]))
        else:
            used = set(nums[:start])
            remaining = [n for n in range(1, _MAX_NUM + 1) if n not in used]
            rng.shuffle(remaining)
            bets.append(sorted(remaining[:6]))
    return bets


def _covering_anchor_k(n_bets: int, k_anchors: int, *, seed: int) -> list[list[int]]:
    """Port of ``gen_anchor_k``."""

    rng = random.Random(seed)
    all_nums = list(range(1, _MAX_NUM + 1))
    rng.shuffle(all_nums)
    anchors = sorted(all_nums[:k_anchors])
    remaining_pool = all_nums[k_anchors:]
    unique_per_bet = 6 - k_anchors

    bets: list[list[int]] = []
    for i in range(n_bets):
        start = i * unique_per_bet
        if start + unique_per_bet <= len(remaining_pool):
            unique = remaining_pool[start : start + unique_per_bet]
        else:
            used = {n for bet in bets for n in bet}
            fallback = [
                n for n in range(1, _MAX_NUM + 1) if n not in set(anchors) and n not in used
            ]
            rng.shuffle(fallback)
            unique = fallback[:unique_per_bet]
        bets.append(sorted(anchors + unique))
    return bets


def _covering_random_baseline(n_bets: int, *, seed: int) -> list[list[int]]:
    """Port of ``main()``'s inline random-baseline comparison arm."""

    rng = random.Random(seed)
    return [sorted(rng.sample(range(1, _MAX_NUM + 1), 6)) for _ in range(n_bets)]


def _covering_cooccurrence_guided(
    history: tuple[Draw, ...], n_bets: int, *, window: int, seed: int
) -> list[list[int]]:
    """Port of ``gen_cooccurrence_guided``."""

    recent = history[-window:] if len(history) >= window else history
    cooc: dict[tuple[int, int], int] = defaultdict(int)
    for row in recent:
        nums = [n for n in row.numbers[:_PICK] if 1 <= n <= _MAX_NUM]
        for i in range(len(nums)):
            for j in range(i + 1, len(nums)):
                cooc[(nums[i], nums[j])] += 1
                cooc[(nums[j], nums[i])] += 1

    rng = random.Random(seed)
    used: set[int] = set()
    bets: list[list[int]] = []
    for _ in range(n_bets):
        candidates = [n for n in range(1, _MAX_NUM + 1) if n not in used]
        if len(candidates) < 6:
            rng.shuffle(candidates)
            bets.append(sorted(candidates[:6]))
            break

        avail = set(candidates)
        bet: list[int] = []
        scores = {n: sum(cooc.get((n, m), 0) for m in avail if m != n) for n in avail}
        first = max(avail, key=lambda x: scores[x])
        bet.append(first)
        avail.remove(first)
        while len(bet) < 6 and avail:
            pair_scores = {n: sum(cooc.get((n, b), 0) for b in bet) for n in avail}
            nxt = max(avail, key=lambda x: pair_scores[x])
            bet.append(nxt)
            avail.remove(nxt)
        bets.append(sorted(bet))
        used.update(bet)
    return bets


def _covering_fourier_rank(history: tuple[Draw, ...], *, window: int = 500) -> list[int]:
    """Port of ``gen_signal_guided``'s inner ``fourier_rhythm_bet`` --
    descending-by-score ranking of all 49 numbers via a periodicity score
    derived from each number's own binary appearance signal. See module
    docstring NUMPY_SUBSTITUTION note for the hand-rolled-DFT rationale."""

    recent = history[-window:] if len(history) >= window else history
    width = len(recent)
    max_positive_bin = (width - 1) // 2
    scores: dict[int, float] = {}

    if max_positive_bin >= 1:
        # Trig values depend only on (k, t), never on which number is being
        # scored -- hoisted out of the per-number loop below and computed
        # once (an exact reformulation, not an approximation: this is the
        # same direct-summation DFT, just without redundant `cos`/`sin`
        # calls repeated per number).
        cos_table = [[0.0] * width for _ in range(max_positive_bin + 1)]
        sin_table = [[0.0] * width for _ in range(max_positive_bin + 1)]
        for k in range(1, max_positive_bin + 1):
            angle_step = 2.0 * math.pi * k / width
            for t in range(width):
                angle = angle_step * t
                cos_table[k][t] = math.cos(angle)
                sin_table[k][t] = math.sin(angle)

        for number in range(1, _MAX_NUM + 1):
            bits = [1.0 if number in row.numbers else 0.0 for row in recent]
            hits = sum(bits)
            if hits < 2:
                continue
            mean = hits / width
            centered = [b - mean for b in bits]

            best_bin = 0
            best_magnitude = -1.0
            for k in range(1, max_positive_bin + 1):
                cos_row = cos_table[k]
                sin_row = sin_table[k]
                real = sum(centered[t] * cos_row[t] for t in range(width))
                imag = -sum(centered[t] * sin_row[t] for t in range(width))
                magnitude = math.hypot(real, imag)
                if magnitude > best_magnitude:
                    best_magnitude = magnitude
                    best_bin = k

            frequency = best_bin / width
            if frequency == 0:
                continue
            period = 1.0 / frequency
            if not (2 < period < width / 2):
                continue

            last_hit = max(t for t in range(width) if bits[t] == 1.0)
            gap = (width - 1) - last_hit
            scores[number] = 1.0 / (abs(gap - period) + 1.0)

    ranked = sorted(range(1, _MAX_NUM + 1), key=lambda n: scores.get(n, 0.0))
    ranked.reverse()
    return ranked


def _covering_signal_guided(history: tuple[Draw, ...]) -> list[list[int]]:
    """Port of ``gen_signal_guided`` -- the donor's own "already-verified"
    strategy (TS3+M+FO): Fourier rhythm, anti-frequency, tail-group
    round-robin, recent Markov transition, then frequency-sorted leftovers
    -- five sequentially-exclusive 6-number bets."""

    f_rank = _covering_fourier_rank(history)
    bet1 = sorted(f_rank[:6])

    excl = set(bet1)
    freq100 = Counter(n for row in history[-100:] for n in row.numbers[:_PICK] if n <= _MAX_NUM)
    cands = sorted(
        (n for n in range(1, _MAX_NUM + 1) if n not in excl),
        key=lambda x: freq100.get(x, 0),
    )
    bet2 = sorted(cands[:6])

    excl |= set(bet2)
    tail_groups: dict[int, list[tuple[int, int]]] = {i: [] for i in range(10)}
    for n in range(1, _MAX_NUM + 1):
        if n not in excl:
            tail_groups[n % 10].append((n, freq100.get(n, 0)))
    for t in tail_groups:
        tail_groups[t].sort(key=lambda item: -item[1])

    sel3: list[int] = []
    avail_tails = sorted(
        (t for t in range(10) if tail_groups[t]),
        key=lambda t: tail_groups[t][0][1] if tail_groups[t] else 0,
        reverse=True,
    )
    idx_g = {t: 0 for t in range(10)}
    while len(sel3) < _PICK:
        added = False
        for t in avail_tails:
            if len(sel3) >= _PICK:
                break
            if idx_g[t] < len(tail_groups[t]):
                num, _count = tail_groups[t][idx_g[t]]
                if num not in sel3:
                    sel3.append(num)
                    added = True
                idx_g[t] += 1
        if not added:
            break
    if len(sel3) < _PICK:
        rem = [n for n in range(1, _MAX_NUM + 1) if n not in excl and n not in sel3]
        rem.sort(key=lambda x: -freq100.get(x, 0))
        sel3.extend(rem[: _PICK - len(sel3)])
    bet3 = sorted(sel3[:_PICK])

    excl |= set(bet3)
    # Donor: `history[-30:] if len(history) >= 30 else history` -- Python
    # slicing already returns the whole tuple when it is shorter than 30,
    # so the conditional is provably redundant; simplified to the direct
    # slice (same final value in every case, not a behavior change).
    recent30 = history[-30:]
    trans: Counter[tuple[int, int]] = Counter()
    for i in range(len(recent30) - 1):
        for p in recent30[i].numbers:
            for q in recent30[i + 1].numbers:
                trans[(p, q)] += 1
    last_row = history[-1]
    last_nums = last_row.numbers
    mk = {n: sum(trans.get((p, n), 0) for p in last_nums) for n in range(1, _MAX_NUM + 1)}
    mk_cands = sorted((n for n in range(1, _MAX_NUM + 1) if n not in excl), key=lambda x: -mk[x])
    bet4 = sorted(mk_cands[:6])

    excl |= set(bet4)
    left = sorted(
        (n for n in range(1, _MAX_NUM + 1) if n not in excl),
        key=lambda x: -freq100.get(x, 0),
    )
    bet5 = sorted(left[:6])

    return [bet1, bet2, bet3, bet4, bet5]


def _covering_strategy_portfolio(
    history: tuple[Draw, ...],
) -> tuple[tuple[int, ...], ...]:
    """Combine all eight ticket-batches ``main()`` computes for one draw
    into this candidate's native 40-ticket portfolio (see module docstring
    OUTPUT_SHAPE INFERENCE note)."""

    groups: list[list[list[int]]] = [
        _covering_zero_overlap(_COVERING_GROUP_SIZE, seed=42),
        _covering_anchor_k(_COVERING_GROUP_SIZE, 2, seed=42),
        _covering_anchor_k(_COVERING_GROUP_SIZE, 3, seed=42),
        _covering_anchor_k(_COVERING_GROUP_SIZE, 4, seed=42),
        _covering_random_baseline(_COVERING_GROUP_SIZE, seed=42),
        _covering_signal_guided(history),
        _covering_cooccurrence_guided(history, _COVERING_GROUP_SIZE, window=100, seed=42),
        _covering_zero_overlap(_COVERING_GROUP_SIZE, seed=len(history) % 10000),
    ]
    return tuple(tuple(bet) for group in groups for bet in group)


_COVERING_SOURCE_ORDER_ID = (
    "legacy_biglotto__covering_strategy_research__214ecc206fc9__source_order_v1"
)


def _covering_source_order_zero_overlap(n_bets: int, *, seed: int) -> list[list[int]]:
    """Use the donor's seeded NumPy ``RandomState.choice`` and shuffle order."""

    rng = _CoveringLegacyNumpyRandomState(seed)
    take = min(6 * n_bets, _MAX_NUM)
    numbers = rng.choice_without_replacement(list(range(1, _MAX_NUM + 1)), take)
    bets: list[list[int]] = []
    for index in range(n_bets):
        start = index * 6
        if start + 6 <= len(numbers):
            bets.append(sorted(numbers[start : start + 6]))
        else:
            already_used = set(numbers[:start])
            remaining = [number for number in range(1, _MAX_NUM + 1) if number not in already_used]
            remaining[:] = rng.permutation(remaining)
            bets.append(sorted(remaining[:6]))
    return bets


def _covering_source_order_anchor_k(n_bets: int, k_anchors: int, *, seed: int) -> list[list[int]]:
    """Use the donor's seeded NumPy shuffle for anchor and fallback order."""

    rng = _CoveringLegacyNumpyRandomState(seed)
    all_numbers = rng.permutation(list(range(1, _MAX_NUM + 1)))
    anchors = sorted(all_numbers[:k_anchors])
    remaining = all_numbers[k_anchors:]
    unique_per_bet = 6 - k_anchors
    bets: list[list[int]] = []
    for index in range(n_bets):
        start = index * unique_per_bet
        if start + unique_per_bet <= len(remaining):
            unique = remaining[start : start + unique_per_bet]
        else:
            used = {number for bet in bets for number in bet}
            fallback = [
                number
                for number in range(1, _MAX_NUM + 1)
                if number not in set(anchors) and number not in used
            ]
            fallback[:] = rng.permutation(fallback)
            unique = fallback[:unique_per_bet]
        bets.append(sorted(anchors + unique))
    return bets


def _covering_source_order_random_baseline(n_bets: int, *, seed: int) -> list[list[int]]:
    """Port ``main``'s five independent NumPy choice calls in source order."""

    rng = _CoveringLegacyNumpyRandomState(seed)
    population = list(range(1, _MAX_NUM + 1))
    return [sorted(rng.choice_without_replacement(population, 6)) for _ in range(n_bets)]


def _covering_source_order_portfolio(
    history: tuple[Draw, ...],
) -> tuple[tuple[int, ...], ...]:
    """Preserve all eight source groups while matching their NumPy RNG calls."""

    groups = [
        _covering_source_order_zero_overlap(_COVERING_GROUP_SIZE, seed=42),
        _covering_source_order_anchor_k(_COVERING_GROUP_SIZE, 2, seed=42),
        _covering_source_order_anchor_k(_COVERING_GROUP_SIZE, 3, seed=42),
        _covering_source_order_anchor_k(_COVERING_GROUP_SIZE, 4, seed=42),
        _covering_source_order_random_baseline(_COVERING_GROUP_SIZE, seed=42),
        _covering_signal_guided(history),
        _covering_cooccurrence_guided(history, _COVERING_GROUP_SIZE, window=100, seed=42),
        _covering_source_order_zero_overlap(_COVERING_GROUP_SIZE, seed=len(history) % 10000),
    ]
    return tuple(tuple(bet) for group in groups for bet in group)


class BigLottoCoveringStrategyResearchAdapter(PortfolioBetAdapter):
    """Covering-strategy scientific-research portfolio -- a 40-native-ticket
    portfolio. See module docstring OUTPUT_SHAPE INFERENCE note: this
    candidate's 40-ticket composition is a disclosed, evidence-based
    inference (no single donor callable or separate materialization script
    produces 40 tickets directly), not a directly-observed single
    entrypoint.

    ``min_history=200`` matches ``main()``'s own dynamic-backtest default
    (``backtest_dynamic``'s ``min_hist=200``), the only minimum-history
    threshold explicitly present in the donor source.
    """

    strategy_id = _COVERING_STRATEGY_ID
    min_history = _COVERING_MIN_HISTORY
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = _COVERING_NATIVE_TICKET_COUNT

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        return _covering_strategy_portfolio(history)


class BigLottoCoveringStrategyResearchSourceOrderV1Adapter(PortfolioBetAdapter):
    """Versioned port that retains the donor's NumPy RNG call sequence."""

    strategy_id = _COVERING_SOURCE_ORDER_ID
    min_history = _COVERING_MIN_HISTORY
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = _COVERING_NATIVE_TICKET_COUNT

    def _predict_all(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[tuple[int, ...], ...]:
        return _covering_source_order_portfolio(history)
