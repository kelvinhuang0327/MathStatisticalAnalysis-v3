import math
import random
from collections.abc import Callable, Sequence
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import reference
from msa import ranking as ranking_module
from msa.chance import OUTCOMES, luck_chance
from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES
from msa.ranking import (
    BEYOND_LUCK_THRESHOLD,
    Ranking,
    RankingError,
    Row,
    Window,
    measure,
    rank,
)
from msa.scoring import score_version
from msa.store import State, Store
from msa.strategies.lookahead import FUTURE, USES

DAY = "2026-01-01"
WIN, WIN_TOO = pack("T539", [1, 2, 30, 31, 32]), pack("T539", [1, 2, 33, 34, 35])
LOSE = pack("T539", [20, 21, 22, 23, 24])
END, HOLDOUT_END, GAP_END = BOUNDARIES["T539"][1:]
PERIODS = list(range(END - 49, END + 1))
type Results = Sequence[tuple[State, tuple[int, ...]]]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    """T539 剛好 50 期，每期的實際結果都是 1 到 5。"""
    store = Store(tmp_path / "store", create=True)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store.add_periods("T539", [(period, DAY, outcome) for period in PERIODS])
    return store


def add(store: Store, name: str, results: Results, groups: int = 1) -> int:
    version = store.add_version(store.add_strategy("T539", name, groups), "v1", "code", {})
    store.activate(version)
    store.add_results(
        version, [(p, state, g) for p, (state, g) in zip(PERIODS, results, strict=False)]
    )
    score_version(store, version)
    return version


def wins(count: int, group: int = WIN, total: int = 50) -> Results:
    return [(State.COMPLETE, (group if i < count else LOSE,)) for i in range(total)]


def ranked(store: Store, groups: int = 1, window: Window = Window.RECENT_50) -> dict[str, Row]:
    return {row.name: row for row in rank(store, "T539", groups, window).rows}


def test_more_successes_rank_first(store: Store) -> None:
    add(store, "low", wins(5))
    add(store, "high", wins(20))
    result = rank(store, "T539", 1, Window.RECENT_50)
    assert [(row.name, row.rank, row.successes) for row in result.rows] == [
        ("high", 1, 20),
        ("low", 2, 5),
    ]
    row = result.rows[0]
    expected = Fraction(reference.SINGLE["T539-1"], reference.outcomes("T539"))
    assert (row.rate, row.evaluated, row.missing) == (Fraction(20, 50), 50, 0)
    assert result.baseline == row.expected == expected
    assert row.structure_gain == 0
    assert row.difference == row.prediction_gain == Fraction(20, 50) - expected


def test_gains_split_the_difference(store: Store) -> None:
    """兩組號碼分開時，精確期望高於隨機；完全重複時則低於隨機。"""
    add(store, "apart", [(State.COMPLETE, (WIN, LOSE))] * 50, groups=2)
    add(store, "repeated", [(State.COMPLETE, (LOSE, LOSE))] * 50, groups=2)
    for name, packed in {"apart": (WIN, LOSE), "repeated": (LOSE, LOSE)}.items():
        row = ranked(store, 2)[name]
        plain = [(tuple(n + 1 for n in range(39) if g >> n & 1), None) for g in packed]
        ways = reference.count("T539", plain)["T539-1"]
        baseline = reference.random_baseline(["T539-1"], 2)
        assert row.rate is not None and row.expected is not None
        assert row.structure_gain is not None and row.prediction_gain is not None
        assert row.expected == Fraction(ways, reference.outcomes("T539"))
        assert row.structure_gain == row.expected - baseline
        assert row.prediction_gain == row.rate - row.expected
        assert row.difference == row.structure_gain + row.prediction_gain
        assert (row.structure_gain > 0) == (name == "apart")


def test_average_distinct_groups_counts_each_period(store: Store) -> None:
    results = [
        *((State.COMPLETE, (WIN, WIN, LOSE)) for _ in range(25)),
        *((State.COMPLETE, (WIN, WIN_TOO, LOSE)) for _ in range(25)),
    ]
    add(store, "repeated", results, groups=3)
    row = ranked(store, 3)["repeated"]
    assert row.distinct_groups == Fraction(5, 2)


def test_average_distinct_groups_includes_p638_second_zone(store: Store) -> None:
    end = BOUNDARIES["P638"][1]
    periods = list(range(end - 49, end + 1))
    draw = pack_outcome("P638", [1, 2, 3, 4, 5, 6], 1)
    store.add_periods("P638", [(period, DAY, draw) for period in periods])
    first = pack("P638", [1, 2, 3, 4, 5, 6], 1)
    second = pack("P638", [1, 2, 3, 4, 5, 6], 2)
    version = store.add_version(store.add_strategy("P638", "second zone", 3), "v1", "code", {})
    store.activate(version)
    store.add_results(
        version,
        [(period, State.COMPLETE, (first, second, first)) for period in periods],
    )
    score_version(store, version)
    result = rank(store, "P638", 3, Window.RECENT_50)
    assert result.rows[0].distinct_groups == 2


def test_average_distinct_groups_does_not_require_scores(store: Store) -> None:
    version = add(store, "unscored", wins(50))
    store.db.execute("DELETE FROM score WHERE version=? AND period=?", (version, PERIODS[20]))
    row = ranked(store)["unscored"]
    assert row.rank is None
    assert row.distinct_groups == 1


# 第 5 道：缺期不給名次，並說明原因


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda r: r[:47], "期數不足 47 / 50（沒有結果 3 期）"),
        (lambda r: [(State.WARMUP, ())] * 23 + r[23:], "期數不足 27 / 50（暖機 23 期）"),
        (lambda r: [*r[:25], (State.FAILED, ()), *r[26:]], "期數不足 49 / 50（失敗 1 期）"),
        (lambda r: [*r[:25], (State.CLOSED, ()), *r[26:]], "期數不足 49 / 50（不出組合 1 期）"),
    ],
)
def test_missing_periods_mean_no_rank(
    store: Store, change: Callable[[list[object]], Results], reason: str
) -> None:
    """命中率再高，缺期就沒有名次；其他策略的名次也不受影響。"""
    add(store, "first", wins(20))
    add(store, "second", wins(10))
    add(store, "short", change(list(wins(50))))
    rows = ranked(store)
    short = rows["short"]
    assert (short.rank, short.reason) == (None, reason)
    assert (short.rate, short.successes, short.prediction_gain) == (None, None, None)
    assert short.distinct_groups == 1
    assert short.evaluated + short.missing == 50
    assert (rows["first"].rank, rows["second"].rank) == (1, 2)


def test_a_missing_middle_period_means_no_rank(store: Store) -> None:
    add(store, "first", wins(20))
    add(store, "second", wins(10))
    version = store.add_version(store.add_strategy("T539", "hole", 1), "v1", "code", {})
    store.activate(version)
    complete = zip(PERIODS, wins(50), strict=True)
    store.add_results(version, [(p, s, g) for p, (s, g) in complete if p != PERIODS[30]])
    assert ranked(store)["hole"].reason == "期數不足 0 / 50（尚未計分 49 期、沒有結果 1 期）"
    score_version(store, version)
    assert ranked(store)["hole"].reason == "期數不足 49 / 50（沒有結果 1 期）"


# 參數用到未來資料：保留成績，不給名次

_B = "legacy_biglotto__predict_biglotto_elite7__eb46a9856446"
NO_RANK = {
    "B649": (
        _B,
        f"{_B}_layout",
        f"{_B}__disjoint_repair_v1",
        f"{_B}__disjoint_repair_v1_layout",
        "legacy_composite__quick_predict_5bet_ts3_markov_freqort",
        "legacy_composite__quick_predict_5bet_ts3_markov_freqort_layout",
        "research_k5_switch_r9_orthogonal_quick_251",
        "research_k5_switch_r9_orthogonal_quick_251_layout",
        "legacy_biglotto__backtest_biglotto_7bet_optimized__2881417de6f8",
        "legacy_biglotto__verify_elite7_claim__937afa8d6133",
        "legacy_biglotto__backtest_p0p1_upgrade__15e895017d2f",
        "biglotto_p0_2bet_bet1",
        "biglotto_p0_2bet_bet1_layout",
        "biglotto_p0_2bet_bet2",
        "biglotto_p0_2bet_bet2_layout",
    ),
    "P638": (
        "power_biglotto_elite_7bet",
        "power_biglotto_elite_7bet_layout",
        "power_biglotto_p0_echo_2bet",
        "power_biglotto_p0_echo_2bet_layout",
    ),
    "T539": ("t539_biglotto_elite_7bet", "t539_biglotto_elite_7bet_layout"),
}
"""逐一寫出來，不從名單推算，才看得出名單少了誰。"""


@pytest.fixture(scope="module")
def crowded(tmp_path_factory: pytest.TempPathFactory) -> Store:
    """每個類別 910 期。名單裡的策略每期都達標，另外兩個普通策略分別達標一半與三分之一。"""
    store = Store(tmp_path_factory.mktemp("crowded") / "store", create=True)
    drawn = {"B649": ([1, 2, 3, 4, 5, 6], 7), "P638": ([1, 2, 3, 4, 5, 6], 1)}
    for category, names in NO_RANK.items():
        end = BOUNDARIES[category].selection_end
        numbers, second = drawn.get(category, ([1, 2, 3, 4, 5], None))
        periods = list(range(end - 909, end + 1))
        actual = pack_outcome(category, numbers, second)
        store.add_periods(category, [(period, DAY, actual) for period in periods])
        extra = [] if category != "P638" else [1]
        win = pack(category, numbers, *extra)
        lose = pack(category, [n + 20 for n in numbers], *([2] if extra else []))
        for groups in (1, 5, 7):
            for name, every in [*((name, 1) for name in names), ("half", 2), ("third", 3)]:
                version = store.add_version(
                    store.add_strategy(category, name, groups), "v1", "code", {}
                )
                store.activate(version)
                played = ((win,) * groups, (lose,) * groups)
                store.add_results(
                    version,
                    [(p, State.COMPLETE, played[i % every > 0]) for i, p in enumerate(periods)],
                )
                score_version(store, version)
    return store


@pytest.mark.parametrize("window", Window)
@pytest.mark.parametrize("groups", [1, 5, 7])
@pytest.mark.parametrize("category", NO_RANK)
def test_parameters_from_future_data_never_get_a_rank(
    crowded: Store, category: str, groups: int, window: Window
) -> None:
    """成績再好也沒有名次；成績照樣看得到，其他策略的名次就像它們不存在。"""
    result = rank(crowded, category, groups, window)
    rows = {row.name: row for row in result.rows}
    assert set(rows) == {*NO_RANK[category], "half", "third"}
    assert [(row.name, row.rank) for row in result.rows[:2]] == [("half", 1), ("third", 2)]
    for name in NO_RANK[category]:
        row = rows[name]
        assert (row.rank, row.same_as) == (None, None)
        assert "參數用到未來資料" in (row.reason or "")
        assert (row.rate, row.evaluated, row.missing) == (1, len(result.periods), 0)
        assert measure(crowded, row.code, window) == row


def test_a_strategy_using_a_listed_one_says_which(crowded: Store) -> None:
    rows = {row.name: row for row in rank(crowded, "B649", 5, Window.RECENT_50).rows}
    reason = rows["research_k5_switch_r9_orthogonal_quick_251_layout"].reason
    assert reason is not None
    assert reason.startswith("參數用到未來資料：這個策略用了「五段互斥混合」的結果。")
    assert reason.count("參數用到未來資料：") == 1
    listed = {(c, name) for table in (FUTURE, USES) for c, names in table.items() for name in names}
    plain = {(c, n) for c, names in NO_RANK.items() for n in names if not n.endswith("_layout")}
    assert listed == plain


def test_the_reason_stays_when_periods_are_missing_too(store: Store) -> None:
    add(store, "t539_biglotto_elite_7bet", wins(40)[:40])
    row = ranked(store)["t539_biglotto_elite_7bet"]
    assert (row.rank, row.rate, row.missing) == (None, None, 10)
    assert "參數用到未來資料" in (row.reason or "")


def test_ties_share_a_rank_and_identical_groups_are_pointed_out(store: Store) -> None:
    add(store, "best", wins(9))
    add(store, "tied", wins(7))
    add(store, "tied-too", wins(7, WIN_TOO))
    add(store, "copy", wins(7))
    add(store, "last", wins(3))
    rows = ranked(store)
    assert {name: row.rank for name, row in rows.items()} == {
        "best": 1, "tied": 2, "tied-too": 2, "copy": 2, "last": 4,
    }  # fmt: skip
    assert {name for name, row in rows.items() if row.same_as} == {"copy"}
    assert rows["copy"].same_as == rows["tied"].code


def test_one_strategy_alone_gets_no_first_place(store: Store) -> None:
    add(store, "alone", wins(9))
    assert (ranked(store)["alone"].rank, ranked(store)["alone"].rate) == (None, Fraction(9, 50))
    add(store, "copy", wins(9))
    rows = ranked(store)
    assert [rows["alone"].rank, rows["copy"].rank] == [None, None]
    assert rows["copy"].same_as == rows["alone"].code
    assert "沒有比較對象" in (rows["copy"].reason or "")


def test_group_counts_are_never_mixed(store: Store) -> None:
    add(store, "alpha", wins(9))
    add(store, "beta", wins(8))
    add(store, "alpha", [(State.COMPLETE, (WIN, WIN_TOO))] * 50, groups=2)
    assert set(ranked(store)) == {"alpha", "beta"}
    assert [row.successes for row in rank(store, "T539", 2, Window.RECENT_50).rows] == [50]


def test_only_the_active_version_is_ranked(store: Store) -> None:
    old = add(store, "alpha", wins(9))
    add(store, "beta", wins(8))
    new = store.add_version(store.add_strategy("T539", "alpha", 1), "v2", "code", {})
    store.add_results(new, [(p, s, g) for p, (s, g) in zip(PERIODS, wins(3), strict=True)])
    score_version(store, new)
    assert ranked(store)["alpha"].successes == 9
    store.activate(new)
    assert ranked(store)["alpha"].successes == 3
    store.activate(old)
    assert ranked(store)["alpha"].successes == 9


def test_later_periods_never_change_the_ranking(store: Store) -> None:
    version = add(store, "alpha", wins(9))
    add(store, "beta", wins(8))
    before = rank(store, "T539", 1, Window.RECENT_50)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    later = [END + 1, HOLDOUT_END, HOLDOUT_END + 1, GAP_END, GAP_END + 1]
    store.add_periods("T539", [(period, DAY, outcome) for period in later])
    store.add_results(version, [(GAP_END + 1, State.COMPLETE, (WIN,))])
    score_version(store, version)
    assert rank(store, "T539", 1, Window.RECENT_50) == before


def test_a_window_is_the_most_recent_part(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    numbers = list(range(END - 59, END + 1))
    store.add_periods("T539", [(period, DAY, outcome) for period in numbers])
    for name, count in (("early", 10), ("early-more", 12)):  # 達標都集中在最早的期數
        version = store.add_version(store.add_strategy("T539", name, 1), "v1", "code", {})
        store.activate(version)
        results = zip(numbers, wins(count, total=60), strict=True)
        store.add_results(version, [(p, state, groups) for p, (state, groups) in results])
        score_version(store, version)
    result = rank(store, "T539", 1, Window.RECENT_50)
    assert result.periods == tuple(numbers[-50:])
    assert [row.successes for row in result.rows] == [2, 0]


def test_full_window_skips_the_warmup(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    numbers = list(range(END - 151, END + 1))
    store.add_periods("T539", [(period, DAY, outcome) for period in numbers])
    assert rank(store, "T539", 1, Window.FULL).periods == (END - 1, END)


def test_too_few_periods_means_no_ranking_at_all(store: Store) -> None:
    with pytest.raises(RankingError, match="只有 50 期"):
        rank(store, "T539", 1, Window.RECENT_300)
    for category, count in (("T539", 50), ("B649", 0)):
        with pytest.raises(RankingError, match=f"只有 {count} 期"):
            rank(store, category, 1, Window.FULL)


def test_baseline_follows_the_rule_of_each_period(tmp_path: Path) -> None:
    """期間跨過 B649 規則變更：基準要逐期計算再平均，和獨立程式相同。"""
    store = Store(tmp_path / "store", create=True)
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    numbers = range(103000081 - 20, 103000081 + 30)
    store.add_periods("B649", [(period, DAY, outcome) for period in numbers])
    # 只中 2 個加上另外的號碼：舊規則不算達標，新規則才算。
    group = pack("B649", [1, 2, 7, 40, 41, 42])
    version = store.add_version(store.add_strategy("B649", "alpha", 1), "v1", "code", {})
    store.activate(version)
    store.add_results(version, [(period, State.COMPLETE, (group,)) for period in numbers])
    score_version(store, version)

    result: Ranking = rank(store, "B649", 1, Window.RECENT_50)
    rules = ["B649-1"] * 20 + ["B649-2"] * 30
    assert result.baseline == reference.random_baseline(rules, 1)
    (row,) = result.rows
    assert row.successes == 30
    assert row.expected == result.baseline  # 只有一組時，沒有排法可言
    for groups in (5, 360):
        assert rank(store, "B649", groups, Window.RECENT_50).baseline == (
            reference.random_baseline(rules, groups)
        )


def test_random_strategies_average_out_to_the_baseline(tmp_path: Path) -> None:
    """100 個隨機策略：平均差值、結構增益與預測增益都接近 0。"""
    pick = random.Random(20261230)
    store = Store(tmp_path / "store", create=True)
    store.add_periods(
        "T539", [(p, DAY, pack_outcome("T539", pick.sample(range(1, 40), 5))) for p in PERIODS]
    )
    for number in range(100):
        results = [
            (State.COMPLETE, tuple(pack("T539", pick.sample(range(1, 40), 5)) for _ in range(2)))
            for _ in PERIODS
        ]
        add(store, f"random-{number}", results, groups=2)
    rows = rank(store, "T539", 2, Window.RECENT_50).rows
    assert len(rows) == 100 and all(row.rank for row in rows)
    structure = prediction = Fraction()
    for row in rows:
        assert row.structure_gain is not None and row.prediction_gain is not None
        structure += row.structure_gain
        prediction += row.prediction_gain
    assert abs(structure / 100) < 0.001
    assert abs(prediction / 100) < 0.02
    assert OUTCOMES["T539"] == reference.outcomes("T539")


def test_luck_chance_excludes_unranked_and_shares_across_twins(store: Store) -> None:
    """組合相同的策略共用同一個修正機率且 m 只算一次；缺期與未來資料策略不計算也不列入 m。"""
    add(store, "alpha", wins(20))
    add(store, "alpha-copy", wins(20))
    add(store, "beta", wins(10, WIN_TOO))
    add(store, "short", wins(50)[:45])
    add(store, "t539_biglotto_elite_7bet", wins(50))

    result = rank(store, "T539", 1, Window.RECENT_50)
    rows = {row.name: row for row in result.rows}
    single_ways = [int(reference.SINGLE["T539-1"])] * 50
    p_alpha = luck_chance("T539", single_ways, 20)
    adjusted_alpha = -math.expm1(2 * math.log1p(-p_alpha))

    assert rows["alpha"].luck_chance == pytest.approx(adjusted_alpha, rel=1e-12)
    assert rows["alpha-copy"].same_as == rows["alpha"].code
    assert rows["alpha-copy"].luck_chance == rows["alpha"].luck_chance
    assert rows["short"].luck_chance is None
    assert rows["t539_biglotto_elite_7bet"].luck_chance is None
    assert result.beyond_luck == 1


def test_single_strategy_group_has_no_luck_chance(store: Store) -> None:
    add(store, "alone", wins(20))
    result = rank(store, "T539", 1, Window.RECENT_50)
    assert result.beyond_luck == 0
    assert result.rows[0].luck_chance is None
    add(store, "copy", wins(20))
    result_pair = rank(store, "T539", 1, Window.RECENT_50)
    assert result_pair.beyond_luck == 0
    assert all(row.luck_chance is None for row in result_pair.rows)


def test_exact_five_percent_boundary_is_not_marked(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    add(store, "edge", wins(20))
    add(store, "other", wins(10, WIN_TOO))
    monkeypatch.setattr(ranking_module, "_adjust_luck", lambda _p, _m: BEYOND_LUCK_THRESHOLD)
    exact = rank(store, "T539", 1, Window.RECENT_50)
    assert exact.beyond_luck == 0
    assert all(row.luck_chance == BEYOND_LUCK_THRESHOLD for row in exact.rows)

    just_below = math.nextafter(BEYOND_LUCK_THRESHOLD, 0.0)
    monkeypatch.setattr(ranking_module, "_adjust_luck", lambda _p, _m: just_below)
    below = rank(store, "T539", 1, Window.RECENT_50)
    assert below.beyond_luck == 2


def test_null_simulation_false_positive_rate_and_strong_strategy(store: Store) -> None:
    """沒有預測能力的 2,000 張模擬排行，出現標示的比例應落在 3% 到 6% 之間；強策略必須被標示。"""
    rng = np.random.default_rng(20261231)
    total = OUTCOMES["T539"]
    trials = 2000
    strategies = 5
    periods = 300
    ways = rng.integers(int(total * 0.35), int(total * 0.45), size=periods)
    probs = ways / total
    table = [luck_chance("T539", ways.tolist(), k) for k in range(periods + 1)]
    flagged = 0
    for _ in range(trials):
        hits = (rng.random((strategies, periods)) < probs).sum(axis=1)
        if any(
            ranking_module._adjust_luck(table[int(h)], strategies) < BEYOND_LUCK_THRESHOLD
            for h in hits
        ):
            flagged += 1
    ratio = flagged / trials
    assert 0.03 <= ratio <= 0.06

    add(store, "strong", wins(35))
    add(store, "weak-a", wins(5, WIN_TOO))
    add(store, "weak-b", wins(4))
    result = rank(store, "T539", 1, Window.RECENT_50)
    rows = {row.name: row for row in result.rows}
    assert result.beyond_luck == 1
    assert rows["strong"].luck_chance is not None
    assert rows["strong"].luck_chance < BEYOND_LUCK_THRESHOLD
