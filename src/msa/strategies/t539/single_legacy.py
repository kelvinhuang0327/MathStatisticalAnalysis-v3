"""Pure DAILY_539 ports of the complete P36 single-ticket producers.

These identities are kept separate from the existing PR #85 Markov Cold
adapter because the donor registry treats them as distinct strategies.  The
implementations are intentionally DB-free and use only the immutable causal
history supplied by the caller.

``Daily539Acb1BetAdapter`` is a Wave 3 addition: it aliases the retired P31A
``acb_1bet`` identity onto the same ``_acb_predict`` producer that backs
``acb_single_539``, since both compute the identical ACB formula under
different strategy_ids.

``Daily539Orthogonal3BetAdapter`` is a remaining-5 recovery addition for
``539_3bet_orthogonal``. Its P36 donor (``predict_acb_markov_fourier_bet1`` in
``p36_wave2_daily539_adapters.py``) documents bet-1 of the orthogonal 3-bet
portfolio as literally ``predict_acb_single`` -- the donor never recorded or
implemented bet-2 (Markov) or bet-3 (Fourier) in replay, so only the proven
bet-1 identity is ported here. It reuses the same ``_acb_predict`` producer
for the same reason ``acb_1bet`` does.
"""

from __future__ import annotations

from msa.strategies.base import BetAdapter, Draw, LotteryType

_POOL = 39


_PICK = 5


_MARKOV_WINDOW = 30


_ACB_WINDOW = 100


def _markov_predict(history: tuple[Draw, ...]) -> tuple[int, ...]:
    recent = history[-_MARKOV_WINDOW:] if len(history) >= _MARKOV_WINDOW else history
    transition = [[0.0] * _POOL for _ in range(_POOL)]
    for index in range(len(recent) - 1):
        for current in recent[index].numbers:
            for following in recent[index + 1].numbers:
                transition[current - 1][following - 1] += 1.0
    for row in transition:
        row_sum = sum(row)
        if row_sum != 0:
            for column in range(_POOL):
                row[column] /= row_sum
    scores = [0.0] * _POOL
    for current in recent[-1].numbers:
        for column, score in enumerate(transition[current - 1]):
            scores[column] += score
    ranked = sorted(range(_POOL), key=lambda index: (-scores[index], index))
    return tuple(sorted(index + 1 for index in ranked[:_PICK]))


def _zone(number: int) -> int:
    if number <= 13:
        return 1
    if number <= 26:
        return 2
    return 3


def _acb_predict(history: tuple[Draw, ...]) -> tuple[int, ...]:
    recent = history[-_ACB_WINDOW:] if len(history) >= _ACB_WINDOW else history
    width = len(recent)
    expected = width * _PICK / _POOL
    frequency = {number: 0 for number in range(1, _POOL + 1)}
    last_seen: dict[int, int] = {}
    for index, row in enumerate(recent):
        for number in row.numbers:
            frequency[number] += 1
            last_seen[number] = index

    scores: dict[int, float] = {}
    for number in range(1, _POOL + 1):
        actual = frequency[number]
        deficit = (expected - actual) / max(expected, 1.0)
        gap_index = last_seen.get(number, -1)
        gap_score = (width - 1 - gap_index) / width
        boundary_bonus = 1.2 if number <= 5 or number >= 35 else 1.0
        mod3_bonus = 1.1 if number % 3 == 0 else 1.0
        scores[number] = (deficit * 0.4 + gap_score * 0.6) * boundary_bonus * mod3_bonus

    ranked = sorted(range(1, _POOL + 1), key=lambda number: -scores[number])
    selected = list(ranked[:_PICK])
    zones_present = {_zone(number) for number in selected}
    if len(zones_present) < 2:
        zone_counts: dict[int, int] = {}
        for number in selected:
            zone_counts[_zone(number)] = zone_counts.get(_zone(number), 0) + 1
        dominant_zone = max(zone_counts, key=lambda zone_id: zone_counts[zone_id])
        for missing_zone in (1, 2, 3):
            if missing_zone in zones_present:
                continue
            candidates = [
                number
                for number in ranked
                if _zone(number) == missing_zone and number not in selected
            ]
            if not candidates:
                continue
            dominant_numbers = [number for number in selected if _zone(number) == dominant_zone]
            if dominant_numbers:
                remove = min(dominant_numbers, key=lambda number: scores[number])
                selected = [number for number in selected if number != remove]
                selected.append(candidates[0])
                break
    return tuple(sorted(selected[:_PICK]))


class Daily539Markov1BetAdapter(BetAdapter):
    """Markov transition ranking."""

    strategy_id = "markov_1bet_539"
    min_history = _MARKOV_WINDOW

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        return _markov_predict(history)


class Daily539AcbSingleAdapter(BetAdapter):
    """ACB ranking."""

    strategy_id = "acb_single_539"
    min_history = _ACB_WINDOW

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        return _acb_predict(history)


class Daily539Acb1BetAdapter(BetAdapter):
    """Same formula as ``acb_single_539`` under its own original name."""

    strategy_id = "acb_1bet"
    min_history = _ACB_WINDOW

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        return _acb_predict(history)


class Daily539Orthogonal3BetAdapter(BetAdapter):
    """First ticket of the orthogonal portfolio; the donor defines it as the ACB ranking."""

    strategy_id = "539_3bet_orthogonal"
    min_history = _ACB_WINDOW

    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[int, ...]:
        return _acb_predict(history)
