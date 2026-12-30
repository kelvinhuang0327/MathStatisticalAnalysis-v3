"""策略：輸入目標期以前的期次，輸出目標期的組合。

用法是 find(類別, 名稱).pick(更早的期次, 目標期)。演算法在 b649、p638、t539 與 shared 裡。
"""

from dataclasses import dataclass
from functools import cache

from msa.groups import SHAPES, pack
from msa.strategies.base import Draw, InsufficientHistory, Target
from msa.strategies.catalog import ENTRIES, KEEP_IF_EQUAL, NEWEST_FIRST
from msa.strategies.methods import Layout, Method, SourceOrder

LAYOUT = "_layout"
SOURCE_ORDER = "__source_order_v1"


@dataclass(frozen=True)
class Strategy:
    category: str
    name: str
    method: Method

    @property
    def groups(self) -> int:
        """最多幾組。少數策略每期的組數不同。"""
        return self.method.groups

    @property
    def min_history(self) -> int:
        """至少要有幾期才會產生組合。"""
        return self.method.min_history

    def pick(self, history: tuple[Draw, ...], target: Target) -> tuple[int, ...]:
        """目標期的各組，存法見 msa.groups。history 由舊到新，只能有比目標期更早的期次。"""
        if history and int(history[-1].draw) >= int(target.draw):
            raise ValueError("期次必須全部早於目標期")
        if len(history) < self.min_history:
            raise InsufficientHistory(f"需要 {self.min_history} 期，只有 {len(history)} 期")
        size = SHAPES[self.category].size
        return tuple(
            pack(self.category, group[:size], *group[size:])
            for group in self.method.pick(self.category, history, target)
        )


@cache
def find(category: str, name: str) -> Strategy:
    return Strategy(category, name, _method(category, name))


def _method(category: str, name: str) -> Method:
    if (method := ENTRIES[category].get(name)) is not None:
        return method
    if name.endswith(LAYOUT):
        parent = name.removesuffix(LAYOUT)
        keep = parent.removesuffix(SOURCE_ORDER) in KEEP_IF_EQUAL
        return Layout(_method(category, parent), keep)
    if name.endswith(SOURCE_ORDER):
        parent = name.removesuffix(SOURCE_ORDER)
        return SourceOrder(_method(category, parent), parent in NEWEST_FIRST)
    raise KeyError(f"{category} 沒有這個策略：{name}")
