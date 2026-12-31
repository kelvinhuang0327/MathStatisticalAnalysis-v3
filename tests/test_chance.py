import random
from fractions import Fraction
from itertools import combinations, product

import pytest

import reference
from msa.chance import OUTCOMES, _misses, exact_ways, luck_chance, random_chance, shape_of
from msa.groups import pack
from msa.rules import RULES


def portfolio(category: str, count: int, highest: int, seed: int) -> list[reference.Group]:
    pick = random.Random(f"{category}|{count}|{highest}|{seed}")
    size = 5 if category == "T539" else 6
    return [
        (
            tuple(sorted(pick.sample(range(1, highest + 1), size))),
            pick.randint(1, 8) if category == "P638" else None,
        )
        for _ in range(count)
    ]


def assert_same(category: str, groups: list[reference.Group]) -> None:
    packed = [pack(category, numbers, second) for numbers, second in groups]
    counted = reference.count(category, groups)
    assert {rule: exact_ways(rule, packed) for rule in counted} == counted


def test_single_group_matches_direct_counting() -> None:
    for category in reference.SHAPES:
        first = portfolio(category, 1, 30, 1)
        counted = reference.count(category, first)
        assert counted == {r: n for r, n in reference.SINGLE.items() if r.startswith(category)}
        assert_same(category, first)
        assert OUTCOMES[category] == reference.outcomes(category)


@pytest.mark.parametrize("category", ["T539", "P638"])
@pytest.mark.parametrize(("count", "highest"), [(2, 38), (3, 9), (5, 38), (10, 12), (25, 38)])
def test_portfolio_matches_direct_counting(category: str, count: int, highest: int) -> None:
    assert_same(category, portfolio(category, count, highest, 2))


def test_b649_portfolios_match_direct_counting() -> None:
    apart = [(tuple(range(n, n + 6)), None) for n in (1, 7, 13, 19, 25)]
    assert_same("B649", apart)
    # 重疊很多、完全相同、互不相干的組混在一起。
    mixed = portfolio("B649", 4, 11, 3) + portfolio("B649", 4, 49, 3)
    assert_same("B649", [*mixed, mixed[0]])


@pytest.mark.parametrize("category", reference.SHAPES)
def test_same_shape_always_has_the_same_expectation(category: str) -> None:
    pool, size, _ = reference.SHAPES[category]
    pick = random.Random(category)
    rule = f"{category}-1"
    known: dict[object, int] = {}
    shapes = 0
    for seed in range(40):
        groups = portfolio(category, 3, pick.choice([size + 2, 15, pool]), seed)
        original = [pack(category, numbers, second) for numbers, second in groups]
        # 號碼與第二區全部重新編號，形狀不變。
        numbers_to = dict(enumerate(pick.sample(range(1, pool + 1), pool), start=1))
        second_to = dict(enumerate(pick.sample(range(1, 9), 8), start=1))
        renamed = [
            pack(category, [numbers_to[n] for n in numbers], second and second_to[second])
            for numbers, second in groups
        ]
        assert shape_of(renamed) == shape_of(original)
        ways = exact_ways(rule, original)
        assert exact_ways(rule, renamed) == ways
        shapes += shape_of(original) not in known
        assert known.setdefault(shape_of(original), ways) == ways
    assert shapes > 5


@pytest.mark.parametrize("limit", [1, 2])
@pytest.mark.parametrize("count", [0, 1, 4, 9, 70, 130])
def test_counting_core_on_small_pools(limit: int, count: int) -> None:
    """小號碼池可以直接列出全部取法；70 與 130 組會用到一個以上的 64 位元欄位。"""
    pick = random.Random(count * 10 + limit)
    pool, size = 15, 7 if limit == 2 else 5
    groups = [tuple(pick.sample(range(pool), pick.choice([3, 5, 6]))) for _ in range(count)]
    expected = sum(
        all(len(set(taken) & set(group)) <= limit for group in groups)
        for taken in combinations(range(pool), size)
    )
    masks = [sum(1 << n for n in group) for group in groups]
    assert _misses(masks, pool, size, limit) == expected


@pytest.mark.parametrize("rule", RULES)
def test_random_baseline_matches_the_independent_program(rule: str) -> None:
    missed = Fraction(1)
    for groups in range(1, 361):
        missed *= 1 - Fraction(reference.SINGLE[rule], reference.outcomes(rule[:4]))
        assert random_chance(rule, groups) == 1 - missed


def test_known_baselines() -> None:
    assert round(float(random_chance("B649-1", 5)) * 100, 2) == 8.98
    assert round(float(random_chance("B649-2", 5)) * 100, 2) == 14.55
    assert round(float(random_chance("B649-2", 10)) * 100, 2) == 26.98


def test_an_empty_portfolio_has_no_chance() -> None:
    with pytest.raises(ValueError):
        exact_ways("T539-1", [])
    with pytest.raises(ValueError):
        random_chance("T539-1", 0)


def _enumerate_tail(total: int, ways: list[int], successes: int) -> float:
    probs = [w / total for w in ways]
    tail = 0.0
    for bits in product((0, 1), repeat=len(probs)):
        if sum(bits) >= successes:
            weight = 1.0
            for bit, prob in zip(bits, probs, strict=True):
                weight *= prob if bit else 1.0 - prob
            tail += weight
    return tail


def test_luck_chance_matches_enumeration_for_small_varying_periods() -> None:
    total = OUTCOMES["T539"]
    distinct = [total // 20 + i * (total // 17) for i in range(10)]
    mixed = [0, total // 10, total // 10, total // 3, total // 3, total // 3, total // 2, total]
    for ways in (distinct, mixed):
        for successes in range(-1, len(ways) + 2):
            expected = _enumerate_tail(total, ways, successes)
            assert abs(luck_chance("T539", ways, successes) - expected) <= 1e-12


def test_luck_chance_handles_2000_periods_and_boundaries() -> None:
    total = OUTCOMES["B649"]
    uniform = [total // 7] * 2000
    varying = [total // 10 + (i % 41) * (total // 200) for i in range(2000)]
    for ways in (uniform, varying):
        assert luck_chance("B649", ways, 0) == 1.0
        assert luck_chance("B649", ways, -3) == 1.0
        assert luck_chance("B649", ways, 2001) == 0.0
        values = [luck_chance("B649", ways, k) for k in (0, 200, 300, 400, 2000)]
        assert all(earlier >= later for earlier, later in zip(values, values[1:], strict=False))
    high = [total - 1000 * (i % 10 + 1) for i in range(2000)]
    expected_all = 1.0
    for w in high:
        expected_all *= w / total
    assert luck_chance("B649", high, 2000) == pytest.approx(expected_all, rel=1e-9, abs=1e-12)
    assert luck_chance("B649", [0] * 5, 1) == 0.0
    assert luck_chance("B649", [total] * 5, 5) == 1.0


def test_luck_chance_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="至少要有一期"):
        luck_chance("T539", [], 0)
    with pytest.raises(ValueError, match="ways 必須介於"):
        luck_chance("T539", [-1, 10], 1)
    with pytest.raises(ValueError, match="ways 必須介於"):
        luck_chance("T539", [OUTCOMES["T539"] + 1], 1)
