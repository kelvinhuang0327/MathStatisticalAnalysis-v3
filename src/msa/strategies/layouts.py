"""結構版：保留策略偏好的號碼，換成同樣組數裡精確期望值最高的已知排法。

排法只看組與組之間怎麼共用號碼，不看期次，所以結構版的增益來自排法，不是預測。
"""

import json
from collections import Counter
from collections.abc import Sequence
from functools import cache

from msa.chance import exact_ways
from msa.groups import SHAPES, pack
from msa.places import ROOT
from msa.strategies.base import Numbers

_TABLE = ROOT / "src/msa/strategies/tables/layouts.json"
_FIXED = _TABLE.with_name("fixed.json")
_RULE = {"B649": "B649-2", "T539": "T539-1"}


@cache
def best_layouts(category: str) -> dict[int, tuple[Numbers, ...]]:
    """每種組數已知最好的排法。P638 每組最後一個號碼是第二區。"""
    layouts = json.loads(_TABLE.read_text(encoding="utf-8"))[category]
    return {int(count): tuple(map(tuple, groups)) for count, groups in layouts.items()}


@cache
def fixed_layout(category: str, key: str) -> tuple[Numbers, ...]:
    """固定不變的排法。不受已知最好的排法更新影響，存好的結果才不會對不上。"""
    groups = json.loads(_FIXED.read_text(encoding="utf-8"))[category][key]
    return tuple(map(tuple, groups))


def _remapped(groups: Sequence[Numbers], layout: Sequence[Numbers], pool: int) -> list[Numbers]:
    """策略用得最多的號碼，放到排法裡用得最多的位置；一樣多時，先出現的優先。"""
    used = Counter(number for group in groups for number in group)
    preferred = [number for number, _ in used.most_common()]
    preferred += [number for number in range(1, pool + 1) if number not in used]
    places = Counter(number for group in layout for number in group)
    order = sorted(range(1, pool + 1), key=lambda number: (-places[number], number))
    chosen = dict(zip(order, preferred, strict=True))
    return [tuple(sorted(chosen[number] for number in group)) for group in layout]


def on_best_layout(category: str, groups: Sequence[Numbers]) -> tuple[Numbers, ...]:
    layout = best_layouts(category).get(len(groups))
    if layout is None:
        raise ValueError(f"{category} 沒有 {len(groups)} 組的已知排法")
    shape = SHAPES[category]
    if not shape.second_pool:
        return tuple(_remapped(groups, layout, shape.pool))
    first, second = (
        _remapped([g[part] for g in groups], [g[part] for g in layout], pool)
        for part, pool in ((slice(6), shape.pool), (slice(6, 7), shape.second_pool))
    )
    return tuple(a + b for a, b in zip(first, second, strict=True))


def improved(category: str, groups: Sequence[Numbers]) -> tuple[Numbers, ...]:
    """原本的排法已經一樣好就保留原本的組合，不更動。"""
    layout = best_layouts(category).get(len(groups))
    if layout is None:
        raise ValueError(f"{category} 沒有 {len(groups)} 組的已知排法")
    if _ways(category, tuple(groups)) >= _ways(category, layout):
        return tuple(groups)
    return on_best_layout(category, groups)


@cache
def _layout_ways(category: str, count: int) -> int:
    return exact_ways(_RULE[category], [pack(category, g) for g in best_layouts(category)[count]])


def _ways(category: str, groups: tuple[Numbers, ...]) -> int:
    if groups == best_layouts(category).get(len(groups)):
        return _layout_ways(category, len(groups))
    return exact_ways(_RULE[category], [pack(category, group) for group in groups])
