"""演算法怎麼執行。登記表裡的每個策略都是這裡的其中一種，對外的用法完全相同。

groups 是最多幾組，min_history 是至少要有幾期；pick 產生目標期的組合。
"""

from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from importlib import import_module
from json import dumps
from random import Random
from typing import Any, Protocol

from msa.strategies.base import (
    BetAdapter,
    Draw,
    InvalidOutput,
    LotteryType,
    NoGroups,
    Numbers,
    PortfolioBetAdapter,
    SourceNativePortfolioClosure,
    StrategyError,
    Target,
    checked,
    source_order,
)
from msa.strategies.layouts import (
    best_layouts,
    fixed_layout,
    improved,
    on_best_layout,
    preserved_layout,
)

type History = tuple[Draw, ...]

LOTTERY = {
    "B649": LotteryType.BIG_LOTTO,
    "P638": LotteryType.POWER_LOTTO,
    "T539": LotteryType.DAILY_539,
}


class Method(Protocol):
    @property
    def groups(self) -> int: ...
    @property
    def min_history(self) -> int: ...
    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]: ...


def _load(path: str) -> Any:
    """路徑寫成「資料夾.檔名:名稱」。用到才載入，啟動時不必讀進全部策略。"""
    module, _, name = path.partition(":")
    return getattr(import_module(f"msa.strategies.{module}"), name)


@dataclass(frozen=True)
class Adapter:
    """一般策略：演算法寫成一個類別。"""

    path: str
    warmup: int = 0  # 最早幾期算不出組合時，在登記表裡寫明要等到第幾期

    @cached_property
    def adapter(self) -> BetAdapter | PortfolioBetAdapter:
        return _load(self.path)()

    @property
    def groups(self) -> int:
        return self.adapter.native_ticket_count

    @property
    def min_history(self) -> int:
        return max(self.warmup, self.adapter.min_history)

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        return self.adapter.pick(history, target, LOTTERY[category])


@dataclass(frozen=True)
class Seeded:
    """需要亂數的策略：種子只由策略名稱與更早的期次決定，重算一定相同。"""

    path: str
    groups: int = 1

    @property
    def min_history(self) -> int:
        return _load(self.path).min_history

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        algorithm = _load(self.path)
        content = {
            "contract": "seeded-single-causal-history-sha256-v1",
            "strategy_id": algorithm.strategy_id,
            "history": [[d.draw, d.date, list(d.numbers), d.second_number] for d in history],
        }
        text = dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        seed = int.from_bytes(sha256(text.encode()).digest(), "big")
        return algorithm(Random(seed)).pick(history, target, LOTTERY[category])


@dataclass(frozen=True)
class Formula:
    """演算法是一個函式：輸入更早的期次，輸出第一區的各組號碼。"""

    path: str
    groups: int
    min_history: int

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        lottery = LOTTERY[category]
        algorithm = _load(self.path)
        if category == "T539":
            with _load("shared.portable_core:daily539_game")():
                raw = algorithm(history)
        else:
            raw = algorithm(history)
        if len(raw) < self.groups:
            raise SourceNativePortfolioClosure(
                strategy_id=self.path,
                expected_ticket_count=self.groups,
                actual_ticket_count=len(raw),
            )
        groups = tuple(checked(group, self.path, lottery) for group in raw)
        if category == "P638":
            second = second_zone(history)
            groups = tuple((*group, second) for group in groups)
        return groups


def second_zone(history: History) -> int:
    """P638 的第二區：最近 100 期裡，出現次數最接近平均的那一個；一樣近就取小的。"""
    recent = [draw.second_number for draw in history[-100:]]
    expected = len(recent) / 8
    return min(range(1, 9), key=lambda number: (abs(recent.count(number) - expected), number))


@dataclass(frozen=True)
class Source:
    """照原始程式檔移植的策略：一個模組可以重現好幾個原始程式。"""

    module: str
    method: str  # 原始程式的位置，也是亂數種子的一部分
    groups: int
    min_history: int
    newest_first: bool = False

    # 這兩種代表移植有問題，不是原始程式自己決定不出組合。
    _BROKEN = (
        "FROZEN_SOURCE_NATIVE_TICKET_COUNT_CHANGED",
        "FROZEN_SUPPORT_CONFIGURATION_LAYOUT_MISMATCH",
    )

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        from msa.strategies.b649.source_history import LegacyHistoryDraw

        module = import_module(f"msa.strategies.{self.module}")
        rows = tuple(LegacyHistoryDraw(draw.draw, draw.numbers) for draw in history)
        request = module.REQUEST(
            legacy_method_id=self.method, target_draw_number=target.draw, history=rows
        )
        try:
            tickets: tuple[Numbers, ...] = module.GENERATE(request).tickets
        except module.SOURCE_ERROR as error:
            if str(error) in self._BROKEN:
                raise StrategyError(str(error)) from error
            raise NoGroups(str(error)) from error
        if not 0 < len(tickets) <= self.groups:
            raise InvalidOutput(f"{self.method}：產生了 {len(tickets)} 組")
        return tickets


@dataclass(frozen=True)
class Fixed:
    """對照用：每一期都是同一份排法，不看期次。"""

    groups: int
    own: str | None = None  # 自己的排法，在 tables/fixed.json；沒寫就是已知最好的排法
    min_history: int = 0

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        if self.own:
            return fixed_layout(category, self.own)
        return best_layouts(category)[self.groups]


@dataclass(frozen=True)
class Layout:
    """結構版。keep 表示原本的排法已經一樣好就不更動；preserve 表示只重排母策略原本的號碼。"""

    parent: Method
    keep: bool = False
    preserve: bool = False

    @property
    def groups(self) -> int:
        return self.parent.groups

    @property
    def min_history(self) -> int:
        return self.parent.min_history

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        return self.arrange(category, self.parent.pick(category, history, target))

    def arrange(self, category: str, groups: tuple[Numbers, ...]) -> tuple[Numbers, ...]:
        """重新排列母策略的組合。"""
        if self.preserve:
            return preserved_layout(category, groups)
        return improved(category, groups) if self.keep else on_best_layout(category, groups)


@dataclass(frozen=True)
class SourceOrder:
    """期序修正版：照原始程式的方式判斷期次先後，再執行同一個演算法。"""

    parent: Method
    newest_first: bool  # 原始程式把期次由新到舊傳進演算法

    @property
    def groups(self) -> int:
        return self.parent.groups

    @property
    def min_history(self) -> int:
        return self.parent.min_history

    def pick(self, category: str, history: History, target: Target) -> tuple[Numbers, ...]:
        with source_order():
            if not isinstance(self.parent, Adapter):
                rows = history[::-1] if self.newest_first else history
                return self.parent.pick(category, rows, target)
            adapter, lottery = self.parent.adapter, LOTTERY[category]
            rows = adapter.rows(history)
            if self.newest_first:
                rows = rows[::-1]
            try:
                return adapter.run(rows, lottery)
            except (ValueError, InvalidOutput) as error:
                if not str(error).endswith(self._INVALID):
                    raise
                raise NoGroups(str(error)) from error

    # 原始程式自己產生了不合法的組合。
    _INVALID = (
        "FROZEN_UNIFIED_INVALID_TICKET",
        "frozen donor emitted fewer than six legal candidates",
    )
