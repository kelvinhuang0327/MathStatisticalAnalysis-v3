"""從資料庫讀取下一期事前固定的組合：狀態、合併、排序與無名次原因。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from msa import upcoming
from msa.chance import OUTCOMES
from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES, closes_at
from msa.scoring import score_version
from msa.store import State, Store
from msa.strategies.lookahead import no_rank_reason

B649_PERIOD = BOUNDARIES["B649"].gap_end + 1
P638_PERIOD = BOUNDARIES["P638"].gap_end + 1


def _add_strategy(store: Store, category: str, name: str, groups: int) -> int:
    strategy = store.add_strategy(category, name, groups)
    version = store.add_version(strategy, "v1", "code", {})
    store.activate(version)
    return version


def _make_b649(path: Path) -> Store:
    store = Store(path, create=True)
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    store.add_periods("B649", [(B649_PERIOD, "2099-01-02", outcome)])
    return store


def _make_levels_store(path: Path) -> Store:
    store = Store(path, create=True)
    end = BOUNDARIES["T539"].selection_end
    periods = tuple(range(end - 749, end + 1))
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store.add_periods("T539", [(period, "2026-01-01", outcome) for period in periods])
    played = pack("T539", [1, 2, 3, 4, 5])

    def strategy(name: str, groups: int, scored: int, ways: int) -> None:
        version = _add_strategy(store, "T539", name, groups)
        joined = (played,) * groups
        store.add_results(version, [(period, State.COMPLETE, joined) for period in periods])
        store.add_scores(
            version,
            [(period, "T539-1", False, ways) for period in periods[:scored]],
        )

    # The first code is barred from ranking. Equal expected values must prefer
    # rankable strategies, then the lowest code (zeta was registered first).
    strategy("t539_biglotto_elite_7bet", 1, 750, 120_000)
    strategy("zeta_1bet", 1, 750, 120_000)
    strategy("alpha_1bet", 1, 750, 120_000)
    # A larger score total must not win when one selected period is missing.
    strategy("incomplete_1bet", 1, 749, 500_000)
    strategy("incomplete_2bet", 2, 749, 500_000)
    return store


def test_no_awaited_period_returns_empty_plan(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        found = upcoming.plan(store, "B649")
        assert found.period is None
        assert found.sizes == ()
        assert found.entries == ()
    finally:
        store.close()


def test_unfixed_awaited_period_and_expired_state(tmp_path: Path) -> None:
    store = _make_b649(tmp_path / "store")
    try:
        awaited = store.awaited("B649")
        assert awaited is not None
        before = closes_at(awaited.date) - timedelta(minutes=1)
        after = closes_at(awaited.date) + timedelta(minutes=1)

        early = upcoming.plan(store, "B649", now=before)
        assert (early.period, early.seen_until, early.fixed_at, early.expired) == (
            awaited.period,
            B649_PERIOD,
            None,
            False,
        )
        assert (early.sizes, early.groups, early.entries, early.skipped) == ((), None, (), {})

        late = upcoming.plan(store, "B649", now=after)
        assert late.expired is True
        assert late.fixed_at is None
    finally:
        store.close()


def test_levels_use_only_complete_750_period_strategies_and_rankable_ties_first(
    tmp_path: Path,
) -> None:
    store = _make_levels_store(tmp_path / "store")
    try:
        found = upcoming.levels(store, "T539")
        assert found.periods == 750
        first, second = found.levels
        assert (first.groups, first.strategies, first.code, first.title, first.note) == (
            1,
            4,
            "T-0002",
            "zeta",
            None,
        )
        assert first.expected == pytest.approx(120_000 / OUTCOMES["T539"])
        assert first.structure_gain == pytest.approx(first.expected - first.baseline)
        assert (second.groups, second.strategies, second.expected, second.note) == (
            2,
            1,
            None,
            "沒有完整的策略",
        )
    finally:
        store.close()


def test_default_group_merge_sort_and_no_rank_reason(tmp_path: Path) -> None:
    store = _make_b649(tmp_path / "store")
    try:
        awaited = store.awaited("B649")
        assert awaited is not None
        # 沒有 5 組時，預設改選最小的（3 組）。
        g1 = pack("B649", [1, 2, 3, 4, 5, 6])
        g2 = pack("B649", [7, 8, 9, 10, 11, 12])
        g3 = pack("B649", [13, 14, 15, 16, 17, 18])
        overlap2 = pack("B649", [1, 2, 3, 4, 5, 19])
        overlap3 = pack("B649", [1, 2, 3, 4, 5, 20])
        spread = (g1, g2, g3)
        clustered = (g1, overlap2, overlap3)

        v_alpha = _add_strategy(store, "B649", "alpha_3bet", 3)
        v_beta = _add_strategy(store, "B649", "beta_3bet", 3)
        v_low = _add_strategy(store, "B649", "gamma_3bet", 3)
        elite_name = "legacy_biglotto__predict_biglotto_elite7__eb46a9856446"
        v_elite = _add_strategy(store, "B649", elite_name, 7)

        store.add_ahead(v_beta, awaited, State.COMPLETE, spread)
        store.add_ahead(v_alpha, awaited, State.COMPLETE, spread)
        store.add_ahead(v_low, awaited, State.COMPLETE, clustered)
        elite_groups = tuple(pack("B649", range(1 + i, 7 + i)) for i in range(7))
        store.add_ahead(v_elite, awaited, State.COMPLETE, elite_groups)

        # 用另一個唯讀連線確認只讀也可以正常運作。
        reader = Store(tmp_path / "store", read_only=True)
        try:
            found = upcoming.plan(reader, "B649", now=datetime(2099, 1, 1, tzinfo=UTC))
            assert found.groups == 3
            assert [(s.groups, s.strategies) for s in found.sizes] == [(3, 3), (7, 1)]
            assert len(found.entries) == 2
            high, low = found.entries
            assert high.expected > low.expected
            assert [s.title for s in high.strategies] == ["alpha", "beta"]
            assert high.code == high.strategies[0].code
            assert high.seconds is None

            seven = upcoming.plan(reader, "B649", 7)
            assert seven.groups == 7
            (elite_entry,) = seven.entries
            assert elite_entry.strategies[0].reason == no_rank_reason("B649", elite_name)

            with pytest.raises(LookupError, match="沒有 99 組"):
                upcoming.plan(reader, "B649", 99)
            with pytest.raises(LookupError, match="沒有 0 組"):
                upcoming.plan(reader, "B649", 0)
        finally:
            reader.close()
    finally:
        store.close()


def test_skipped_states_and_basis_filtering(tmp_path: Path) -> None:
    store = _make_b649(tmp_path / "store")
    try:
        old_awaited = store.awaited("B649")
        assert old_awaited is not None
        g1 = pack("B649", [1, 2, 3, 4, 5, 6])
        g2 = pack("B649", [7, 8, 9, 10, 11, 12])
        v_ok = _add_strategy(store, "B649", "ok_2bet", 2)
        v_fail = _add_strategy(store, "B649", "fail_2bet", 2)
        v_closed = _add_strategy(store, "B649", "closed_2bet", 2)
        v_uneven = _add_strategy(store, "B649", "uneven_2bet", 2)

        # 先在舊的 basis 寫入一筆，更正期次後不能再出現在結果裡。
        store.add_ahead(v_ok, old_awaited, State.COMPLETE, (g1, g2))
        new_outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 8], 9)
        store.correct_period("B649", B649_PERIOD, "2099-01-02", new_outcome)
        new_awaited = store.awaited("B649")
        assert new_awaited is not None and new_awaited.basis != old_awaited.basis

        # 新 basis 只有非完成狀態：fixed_at 仍存在，sizes 為空，skipped 分開計數。
        store.add_ahead(v_fail, new_awaited, State.FAILED, ())
        store.add_ahead(v_closed, new_awaited, State.CLOSED, ())
        store.add_ahead(v_uneven, new_awaited, State.UNEVEN, ())

        found = upcoming.plan(store, "B649")
        assert found.fixed_at is not None
        assert found.sizes == ()
        assert found.entries == ()
        assert found.skipped == {"失敗": 1, "不出組合": 1, "組數不同": 1}
    finally:
        store.close()


def test_p638_keeps_second_zone(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        outcome = pack_outcome("P638", [1, 2, 3, 4, 5, 6], 3)
        store.add_periods("P638", [(P638_PERIOD, "2099-01-01", outcome)])
        awaited = store.awaited("P638")
        assert awaited is not None
        v = _add_strategy(store, "P638", "pair_2bet", 2)
        store.add_ahead(
            v,
            awaited,
            State.COMPLETE,
            (pack("P638", [1, 2, 3, 4, 5, 6], 2), pack("P638", [7, 8, 9, 10, 11, 12], 7)),
        )
        found = upcoming.plan(store, "P638")
        (entry,) = found.entries
        assert entry.numbers == ((1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 12))
        assert entry.seconds == (2, 7)
    finally:
        store.close()


def test_previous_result_uses_only_the_active_version(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
        store.add_periods("B649", [(B649_PERIOD, "2099-01-02", outcome)])
        strategy = store.add_strategy("B649", "alpha_1bet", 1)
        old = store.add_version(strategy, "v1", "old", {})
        store.activate(old)
        old_group = pack("B649", [8, 9, 10, 11, 12, 13])
        store.add_results(old, [(B649_PERIOD, State.COMPLETE, (old_group,))])
        assert score_version(store, old) == 1

        active = store.add_version(strategy, "v2", "new", {})
        store.activate(active)
        current_group = pack("B649", [1, 2, 3, 4, 5, 6])
        store.add_results(active, [(B649_PERIOD, State.COMPLETE, (current_group,))])
        assert score_version(store, active) == 1

        found = upcoming.previous_result(store, "B649")
        assert (found.strategies, found.successes) == (1, 1)
    finally:
        store.close()


def test_previous_result_uses_the_latest_period(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        earlier = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
        latest = pack_outcome("B649", [8, 9, 10, 11, 12, 13], 14)
        store.add_periods(
            "B649",
            [
                (B649_PERIOD, "2099-01-02", earlier),
                (B649_PERIOD + 1, "2099-01-03", latest),
            ],
        )

        found = upcoming.previous_result(store, "B649")
        assert (found.period, found.numbers, found.second) == (
            B649_PERIOD + 1,
            (8, 9, 10, 11, 12, 13),
            14,
        )
    finally:
        store.close()


def test_history_full_page_has_no_more_and_is_newest_first(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
        periods = [
            (B649_PERIOD + offset, "2099-01-02", outcome)
            for offset in range(upcoming.HISTORY_PAGE_SIZE)
        ]
        store.add_periods("B649", periods)

        found = upcoming.history(store, "B649")
        assert len(found.records) == upcoming.HISTORY_PAGE_SIZE
        assert found.more is False
        assert found.records[0].period == B649_PERIOD + upcoming.HISTORY_PAGE_SIZE - 1
        assert found.records[-1].period == B649_PERIOD
    finally:
        store.close()


def test_previous_result_does_not_show_a_gap_period(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
        bounds = BOUNDARIES["B649"]
        store.add_periods(
            "B649",
            [
                (bounds.selection_end, "2099-01-02", outcome),
                (bounds.gap_end, "2099-01-03", outcome),
            ],
        )

        found = upcoming.previous_result(store, "B649")
        assert found.period is None
        assert found.message == "還沒有切換後的期次。"
    finally:
        store.close()


def test_previous_result_sizes_count_only_active_strategies(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        active_strategy = store.add_strategy("B649", "active_2bet", 2)
        active_version = store.add_version(active_strategy, "v1", "active", {})
        store.activate(active_version)
        inactive_strategy = store.add_strategy("B649", "inactive_3bet", 3)
        store.add_version(inactive_strategy, "v1", "inactive", {})

        found = upcoming.previous_result(store, "B649")
        assert found.sizes == ((2, 1),)
    finally:
        store.close()


def test_history_period_lookup_is_scoped_to_its_category(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        period = 116000001
        b649 = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
        t539 = pack_outcome("T539", [8, 9, 10, 11, 12])
        store.add_periods("B649", [(period, "2099-01-02", b649)])
        store.add_periods("T539", [(period, "2099-01-02", t539)])

        found = upcoming.history(store, "B649", period=period)
        assert found.records[0].numbers == (1, 2, 3, 4, 5, 6)
        assert found.records[0].second == 7
    finally:
        store.close()
