"""下一期的組合：來源要提供的內容，以及這些組合的精確期望達標率。"""

from collections.abc import Callable
from datetime import datetime
from typing import NamedTuple

from msa.chance import OUTCOMES, exact_ways, random_chance
from msa.rules import rule_for


class ForecastError(Exception):
    """下期組合的來源不完整或格式不同，不顯示。"""


class Proposal(NamedTuple):
    label: str | None  # 不屬於任何策略時的名稱
    strategy: str | None  # 策略的原始名稱
    groups: tuple[int, ...]


class Forecast(NamedTuple):
    source: str
    period: int
    scheduled_at: datetime
    produced_at: datetime
    seen_until: int  # 產生時看過的最後一期
    proposals: tuple[Proposal, ...]


type Source = Callable[[str], Forecast | None]
"""傳入類別，回傳最近一期的組合；還沒有產生就是空的。"""


def chances(category: str, period: int, groups: tuple[int, ...]) -> tuple[float, float]:
    """（這些組合的精確期望達標率、隨機選同樣組數的基準）。"""
    rule = rule_for(category, period)
    expected = exact_ways(rule, groups) / OUTCOMES[category]
    return expected, float(random_chance(rule, len(groups)))
