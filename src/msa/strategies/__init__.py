"""策略：輸入目標期以前的期次，輸出目標期的組合。

用法是 find(類別, 名稱).pick(更早的期次, 目標期)。演算法在 b649、p638、t539 與 shared 裡。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from msa.groups import SHAPES, pack
from msa.periods import Phase, phase
from msa.strategies.b649.stream_consensus import StreamConsensus
from msa.strategies.base import (
    Draw,
    InsufficientHistory,
    NoGroups,
    Numbers,
    StrategyError,
    Target,
)
from msa.strategies.catalog import ENTRIES, KEEP_IF_EQUAL, NEWEST_FIRST, PRESERVE_NUMBERS
from msa.strategies.methods import Layout, Method, SourceOrder

LAYOUT = "_layout"
SOURCE_ORDER = "__source_order_v1"
BEST_LAYOUT = "__best_layout_v1"

_BROKEN = (MemoryError, ImportError, OSError)
"""電腦或程式本身的問題，不是策略的結果。直接停下來，不能當成策略失敗。"""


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
        (picked,) = pick_all([self], history, target)
        if isinstance(picked, Exception):
            raise picked
        return picked


def pick_all(
    strategies: Sequence[Strategy], history: tuple[Draw, ...], target: Target
) -> list[tuple[int, ...] | Exception]:
    """一次算同一期的好幾個策略（同一類別）。結構版直接重排母策略的組合，母策略只算一次。

    不能產生組合時，那一項就是原因。
    """
    if any(int(draw.draw) >= int(target.draw) for draw in history):
        raise ValueError("期次必須全部早於目標期")
    known: dict[Method, tuple[Numbers, ...] | Exception] = {}

    def run(category: str, method: Method) -> tuple[Numbers, ...]:
        if method not in known:
            try:
                if isinstance(method, StreamConsensus):
                    outputs: list[tuple[Numbers, ...]] = []
                    group_counts: list[int] = []
                    for name in method.member_names:
                        member = find(category, name)
                        try:
                            outputs.append(run(category, member.method))
                        except _BROKEN:
                            raise
                        except InsufficientHistory as error:
                            raise InsufficientHistory(f"{name}：{error}") from error
                        except Exception as error:
                            if isinstance(error, NoGroups):
                                raise NoGroups(f"{name}：{error}") from error
                            raise StrategyError(f"{name}：失敗：{error}") from error
                        group_counts.append(member.groups)
                    known[method] = method.combine(outputs, group_counts)
                elif len(history) < method.min_history:
                    raise InsufficientHistory(
                        f"需要 {method.min_history} 期，只有 {len(history)} 期"
                    )
                elif isinstance(method, Layout):
                    known[method] = method.arrange(category, run(category, method.parent))
                else:
                    known[method] = method.pick(category, history, target)
            except _BROKEN:
                raise
            except Exception as error:
                known[method] = error
        found = known[method]
        if isinstance(found, Exception):
            raise found
        return found

    def packed(strategy: Strategy) -> tuple[int, ...] | Exception:
        size = SHAPES[strategy.category].size
        try:
            groups = run(strategy.category, strategy.method)
            return tuple(pack(strategy.category, g[:size], *g[size:]) for g in groups)
        except _BROKEN:
            raise
        except Exception as error:
            return error

    return [packed(strategy) for strategy in strategies]


def pick_selection(
    category: str, name: str, history: tuple[Draw, ...], target: Target
) -> tuple[int, ...]:
    """研究用：只在挑選期內計算，且只能使用目標期之前的歷史。"""
    if phase(category, int(target.draw)) != Phase.SELECTION:
        raise ValueError("研究只能計算挑選期")
    return find(category, name).pick(history, target)


@cache
def find(category: str, name: str) -> Strategy:
    return Strategy(category, name, _method(category, name))


def _method(category: str, name: str) -> Method:
    if (method := ENTRIES[category].get(name)) is not None:
        return method
    if name.endswith(BEST_LAYOUT):
        parent = name.removesuffix(BEST_LAYOUT)
        if parent not in PRESERVE_NUMBERS:
            raise KeyError(f"{category} 沒有這個策略：{name}")
        return Layout(_method(category, parent))
    if name.endswith(LAYOUT):
        parent = name.removesuffix(LAYOUT)
        keep = parent.removesuffix(SOURCE_ORDER) in KEEP_IF_EQUAL
        return Layout(_method(category, parent), keep, parent in PRESERVE_NUMBERS)
    if name.endswith(SOURCE_ORDER):
        parent = name.removesuffix(SOURCE_ORDER)
        return SourceOrder(_method(category, parent), parent in NEWEST_FIRST)
    raise KeyError(f"{category} 沒有這個策略：{name}")
