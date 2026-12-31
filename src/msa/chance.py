"""隨機基準與精確期望值。全部用整數計數，沒有抽樣，也沒有捨入誤差。

一期有固定數量的可能結果。精確期望值 = 至少一組達標的結果數 ÷ 全部結果數，
做法是反過來數「每一組都沒達標」的結果。三個類別都能化成同一個問題：
從號碼池取 m 個號碼，每一組最多被取到 limit 個，有幾種取法？

- T539：取 5 個，每組最多 1 個。
- B649 舊規則：取 6 個，每組最多 2 個；另外的號碼有 43 種，不影響結果。
- B649 新規則：把另外的號碼也算進來，取 7 個，每組最多 2 個。某組在 7 個裡有 3 個時，
  不論另外的號碼是哪一個，都是「3 個」或「2 個加另外的號碼」，一定達標。
  每 7 個號碼對應 7 種結果（其中任何一個都可能是另外的號碼）。
- P638：第二區開出 z 時，選了 z 的組一個號碼都不能中，其他組最多 2 個。
"""

import heapq
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from fractions import Fraction
from functools import cache, reduce
from itertools import combinations
from math import comb
from operator import or_

import numpy as np
import numpy.typing as npt

from msa.groups import SHAPES, first_zone, second_zone
from msa.rules import RULES

type _Words = npt.NDArray[np.uint64]

OUTCOMES = {
    "B649": comb(49, 6) * 43,
    "P638": comb(38, 6) * 8,
    "T539": comb(39, 5),
}
_ONE = np.uint64(1)


def _bits(mask: int) -> list[int]:
    return [n for n in range(mask.bit_length()) if mask >> n & 1]


class _Sets:
    """目前取到的號碼集合，一列一個。只記兩件事就足以判斷還能取什麼。"""

    def __init__(self, blocked: _Words, partial: _Words) -> None:
        self.blocked = blocked  # 不能再取的號碼（所屬的組已到上限）
        self.partial = partial  # 哪些組差一個就到上限；每 64 組一欄

    def __len__(self) -> int:
        return len(self.blocked)


class _Counter:
    def __init__(self, groups: Sequence[int], limit: int) -> None:
        """limit 是每組最多能取幾個：1 或 2。groups 不可重複。"""
        self.limit = limit
        self.groups = groups
        self.words = max(1, (len(groups) + 63) // 64)
        self.numbers = _bits(int(np.bitwise_or.reduce(np.array([0, *groups], dtype=np.uint64))))
        self.member = {
            n: self._words(i for i, g in enumerate(groups) if g >> n & 1) for n in self.numbers
        }
        # 有兩組以上同時包含的號碼對，下面用「逐組加總」時會重複計算，要扣回來。
        owners: defaultdict[tuple[int, int], list[int]] = defaultdict(list)
        for i, group in enumerate(groups):
            for pair in combinations(_bits(group), 2):
                owners[pair].append(i)
        self.shared = [(a, b, self._words(o)) for (a, b), o in owners.items() if len(o) > 1]

    def _words(self, indexes: Iterable[int]) -> _Words:
        words = [0] * self.words
        for index in indexes:
            words[index // 64] |= 1 << index % 64
        return np.array(words, dtype=np.uint64)

    def _is_partial(self, sets: _Sets, index: int) -> _Words:
        return sets.partial[:, index // 64] >> np.uint64(index % 64) & _ONE

    def _take(self, sets: _Sets, number: int) -> _Sets:
        """在每個還能取 number 的集合裡加上 number。"""
        free = np.flatnonzero((sets.blocked >> np.uint64(number) & _ONE) == 0)
        kept = _Sets(sets.blocked[free], sets.partial[free])
        blocked = kept.blocked.copy()
        for index, group in enumerate(self.groups):
            if group >> number & 1:
                full = _ONE if self.limit == 1 else self._is_partial(kept, index)
                blocked |= full * np.uint64(group)
        partial = kept.partial if self.limit == 1 else kept.partial ^ self.member[number]
        return _Sets(blocked, partial)

    def _last_two(self, sets: _Sets, after: int) -> int:
        """再取兩個比 after 大的號碼，全部集合共有幾種取法。"""
        rest = sum(1 << n for n in self.numbers if n > after)
        if rest.bit_count() < 2 or not len(sets):
            return 0
        free = ~sets.blocked & np.uint64(rest)
        count = np.bitwise_count(free).astype(np.int64)
        total = int((count * (count - 1) // 2).sum())
        # 差一個就到上限的組，不能再從裡面取兩個。
        for index, group in enumerate(self.groups):
            if (group & rest).bit_count() >= 2:
                inside = np.bitwise_count(free & np.uint64(group)).astype(np.int64)
                pairs = inside * (inside - 1) // 2
                if self.limit == 2:
                    pairs *= self._is_partial(sets, index).astype(np.int64)
                total -= int(pairs.sum())
        for a, b, owner in self.shared:
            if a <= after:
                continue
            both = free >> np.uint64(a) & free >> np.uint64(b) & _ONE
            if self.limit == 1:
                total += int(both.sum()) * (int(np.bitwise_count(owner).sum()) - 1)
            else:
                times = np.bitwise_count(sets.partial & owner).sum(axis=1, dtype=np.int64)
                total += int((np.maximum(times - 1, 0) * both.astype(np.int64)).sum())
        return total

    def _next_level(self, level: Iterable[tuple[int, _Sets]]) -> Iterator[tuple[int, _Sets]]:
        """每個集合多取一個更大的號碼。依最後取的號碼分批，同一個集合就不會出現兩次。"""
        previous = list(level)
        for number in self.numbers:
            parts = [self._take(sets, number) for last, sets in previous if last < number]
            if parts:
                yield (
                    number,
                    _Sets(
                        np.concatenate([part.blocked for part in parts]),
                        np.concatenate([part.partial for part in parts]),
                    ),
                )

    def by_size(self, largest: int) -> list[int]:
        """只用出現在組合裡的號碼，取 0、1、…、largest 個各有幾種取法。"""
        counts = [1, len(self.numbers)]
        empty = _Sets(np.zeros(1, np.uint64), np.zeros((1, self.words), np.uint64))
        level: list[tuple[int, _Sets]] = [(-1, empty)]
        for size in range(2, largest):
            counts.append(sum(self._last_two(sets, last) for last, sets in level))
            if size < largest - 1:
                level = list(self._next_level(level))
        # 最後一批最大，算完一批就丟掉一批，不必全部放在記憶體。
        counts.append(sum(self._last_two(sets, last) for last, sets in self._next_level(level)))
        return counts


def _misses(groups: Iterable[int], pool: int, size: int, limit: int) -> int:
    """從 pool 個號碼取 size 個，每一組最多被取到 limit 個，有幾種取法。"""
    counter = _Counter(sorted(set(groups)), limit)
    unused = pool - len(counter.numbers)
    counts = counter.by_size(size)
    return sum(count * comb(unused, size - n) for n, count in enumerate(counts))


def exact_ways(rule: str, groups: Iterable[int]) -> int:
    """全部可能的結果中，至少一組達標的有幾種。除以 OUTCOMES 就是精確期望值。"""
    chosen = set(groups)
    if not chosen:
        raise ValueError("至少要有一組")
    category = RULES[rule].category
    pool, size = SHAPES[category].pool, SHAPES[category].size
    if rule == "T539-1":
        missed = _misses(chosen, pool, size, 1)
    elif rule == "B649-1":
        missed = 43 * _misses(chosen, pool, size, 2)
    elif rule == "B649-2":
        missed = 7 * _misses(chosen, pool, size + 1, 2)
    else:
        missed = _p638_misses(chosen, pool, size)
    return OUTCOMES[category] - missed


def shape_of(groups: Sequence[int]) -> tuple[object, ...]:
    """排法的形狀：每個號碼屬於哪幾組，不管是幾號。形狀相同，精確期望值就相同。

    很多策略每期號碼不同、形狀卻不變，同一種形狀只需要算一次。
    """
    owners = Counter(
        sum(1 << i for i, group in enumerate(groups) if group >> number & 1)
        for number in _bits(reduce(or_, map(first_zone, groups)))
    )
    seconds: dict[int | None, int] = {}
    order = tuple(seconds.setdefault(second_zone(group), len(seconds)) for group in groups)
    return (order, *sorted(owners.items()))


def _p638_misses(groups: set[int], pool: int, size: int) -> int:
    banned = [0] * 8  # 第二區開出 z 時，選了 z 的組一個都不能中
    for group in groups:
        second = second_zone(group)
        assert second is not None
        banned[second - 1] |= first_zone(group)
    first = {first_zone(group) for group in groups}
    return sum(
        times * _misses(
            {left for g in first if (left := g & ~mask).bit_count() > 2},
            pool - mask.bit_count(), size, 2,
        )
        for mask, times in {m: banned.count(m) for m in banned}.items()
    )  # fmt: skip


@cache
def _single_ways(rule: str) -> int:
    """單獨一組的達標結果數，用組合公式直接算。"""
    category, needed, second_needed = RULES[rule]
    pool, size, *_ = SHAPES[category]
    ways = 0
    for hits in range(size + 1):
        if category == "B649":
            # 其餘號碼與另外的號碼，都從沒開出的號碼裡來。
            draws = comb(size, hits) * comb(pool - size, size - hits)
            second_yes = size - hits
            second_no = pool - size - second_yes
        else:
            draws = comb(size, hits) * comb(pool - size, size - hits)
            second_yes, second_no = (1, 7) if category == "P638" else (0, 1)
        ways += draws * (second_no * (hits >= needed) + second_yes * (hits >= second_needed))
    return ways


@cache
def random_chance(rule: str, groups: int) -> Fraction:
    """隨機基準：groups 組各自獨立隨機產生，至少一組達標的機率。"""
    if groups < 1:
        raise ValueError("至少要有一組")
    return 1 - (1 - Fraction(_single_ways(rule), OUTCOMES[RULES[rule].category])) ** groups


def _binomial_pmf(count: int, prob: float) -> npt.NDArray[np.float64]:
    """二項分布的精確機率質量。從眾數往兩側用對數比值展開，不會溢位。"""
    mode = min(count, int((count + 1) * prob))
    odds = prob / (1.0 - prob)
    log_r = np.zeros(count + 1, dtype=np.float64)
    if mode < count:
        k = np.arange(mode, count, dtype=np.float64)
        log_r[mode + 1 :] = np.cumsum(np.log((count - k) / (k + 1.0) * odds))
    if mode > 0:
        k = np.arange(mode, 0, -1, dtype=np.float64)
        log_r[mode - 1 :: -1] = np.cumsum(np.log(k / (count - k + 1.0) / odds))
    pmf = np.exp(log_r)
    pmf /= pmf.sum()
    return pmf


def _singles_pmfs(probs: npt.NDArray[np.float64]) -> list[npt.NDArray[np.float64]]:
    """只出現一次的機率，分批用動態規劃算出小段分布。"""
    polys: list[npt.NDArray[np.float64]] = []
    chunk = 32
    full = (len(probs) // chunk) * chunk
    if full:
        mat = probs[:full].reshape(-1, chunk)
        dp = np.zeros((mat.shape[0], chunk + 1), dtype=np.float64)
        dp[:, 0] = 1.0
        for j in range(chunk):
            pj = mat[:, j]
            qj = 1.0 - pj
            dp[:, 1 : j + 2] = dp[:, 1 : j + 2] * qj[:, None] + dp[:, : j + 1] * pj[:, None]
            dp[:, 0] *= qj
        polys.extend(dp[i] for i in range(dp.shape[0]))
    if full < len(probs):
        dist = np.array([1.0], dtype=np.float64)
        for p in probs[full:]:
            nxt = np.empty(len(dist) + 1, dtype=np.float64)
            nxt[0] = dist[0] * (1.0 - p)
            nxt[1:-1] = dist[1:] * (1.0 - p) + dist[:-1] * p
            nxt[-1] = dist[-1] * p
            dist = nxt
        polys.append(dist)
    return polys


def luck_chance(category: str, ways: Iterable[int], successes: int) -> float:
    """沒有預測能力時，達標期數大於或等於 successes 的精確機率（卜瓦松二項分布右尾）。"""
    total = OUTCOMES[category]
    values = list(ways)
    if not values:
        raise ValueError("至少要有一期")
    counts = Counter(values)
    for w in counts:
        if not 0 <= w <= total:
            raise ValueError(f"ways 必須介於 0 和 {total} 之間：{w}")
    if successes <= 0:
        return 1.0
    if successes > len(values):
        return 0.0
    sure = counts.pop(total, 0)
    counts.pop(0, None)
    needed = successes - sure
    if needed <= 0:
        return 1.0
    if needed > sum(counts.values()):
        return 0.0
    polys: list[npt.NDArray[np.float64]] = []
    singles: list[float] = []
    for w, count in counts.items():
        prob = w / total
        if count == 1:
            singles.append(prob)
        else:
            polys.append(_binomial_pmf(count, prob))
    if singles:
        polys.extend(_singles_pmfs(np.array(singles, dtype=np.float64)))
    heap: list[tuple[int, int, npt.NDArray[np.float64]]] = []
    seq = 0
    for poly in polys:
        heapq.heappush(heap, (len(poly), seq, poly))
        seq += 1
    while len(heap) > 1:
        _, _, first = heapq.heappop(heap)
        _, _, second = heapq.heappop(heap)
        merged = np.convolve(first, second)
        heapq.heappush(heap, (len(merged), seq, merged))
        seq += 1
    dist = heap[0][2]
    return float(min(1.0, max(0.0, dist[needed:].sum())))
