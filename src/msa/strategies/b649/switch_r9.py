"""Causal 251-outcome selector between the frozen K5 Orthogonal and Quick donors.

Both donors are replayed on each of the latest 251 earlier periods; the one that
reached the goal more often plays the target period. Ties keep Orthogonal.
"""

from collections import OrderedDict
from itertools import accumulate

from msa.rules import RULES, rule_for
from msa.strategies.b649.composite_quick_predict_5bet import (
    BigLottoCompositeQuickPredict5BetAdapter,
)
from msa.strategies.b649.orthogonal_5bet import BigLottoOrthogonal5BetAdapter
from msa.strategies.base import Draw, LotteryType, Numbers, PortfolioBetAdapter

_LOOKBACK_OUTCOMES = 251
_MOTHER_MIN_HISTORY = 500
_CACHE_LIMIT = 4096

_ORTHOGONAL = BigLottoOrthogonal5BetAdapter()
_QUICK = BigLottoCompositeQuickPredict5BetAdapter()

_reached: OrderedDict[int, tuple[bool, bool]] = OrderedDict()
"""Whether each donor reached the goal, keyed by everything up to and including that period."""


def _success(tickets: tuple[Numbers, ...], outcome: Draw) -> bool:
    rule = RULES[rule_for("B649", int(outcome.draw))]
    drawn = set(outcome.numbers)
    for ticket in tickets:
        hits = len(drawn.intersection(ticket))
        if hits >= rule.hits or (outcome.second_number in ticket and hits >= rule.second_hits):
            return True
    return False


def _donors_reached(key: int, history: tuple[Draw, ...], index: int) -> tuple[bool, bool]:
    if key not in _reached:
        earlier = history[:index]
        _reached[key] = (
            _success(_ORTHOGONAL.get_bets(earlier, LotteryType.BIG_LOTTO), history[index]),
            _success(_QUICK.get_bets(earlier, LotteryType.BIG_LOTTO), history[index]),
        )
        if len(_reached) > _CACHE_LIMIT:
            _reached.popitem(last=False)
    return _reached[key]


class BigLottoSwitchR9Adapter(PortfolioBetAdapter):
    """Choose the better donor from exactly 251 prior official outcomes."""

    strategy_id = "research_k5_switch_r9_orthogonal_quick_251"
    min_history = _MOTHER_MIN_HISTORY + _LOOKBACK_OUTCOMES
    supported_lottery_types = (LotteryType.BIG_LOTTO,)
    native_ticket_count = 5

    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        keys = list(accumulate(history, lambda key, draw: hash((key, draw)), initial=0))
        start = len(history) - _LOOKBACK_OUTCOMES
        reached = [_donors_reached(keys[i + 1], history, i) for i in range(start, len(history))]
        orthogonal, quick = (sum(each) for each in zip(*reached, strict=True))
        chosen = _QUICK if quick > orthogonal else _ORTHOGONAL
        return chosen.get_bets(history, lottery_type)
