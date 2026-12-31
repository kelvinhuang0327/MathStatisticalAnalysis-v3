import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES
from msa.scoring import score_version
from msa.store import SCHEMA, Awaited, State, Store, StoreError, encode, outdated, upgrade

DAY = "2026-01-01"
A, B = pack("P638", [1, 2, 3, 4, 5, 6], 1), pack("P638", [1, 2, 3, 4, 5, 6], 8)
OUTCOME = pack_outcome("P638", [1, 2, 3, 7, 8, 9], 2)
END, HOLDOUT_END, GAP_END = BOUNDARIES["P638"][1:]
RESULT = "INSERT INTO result VALUES(?,?,?,?)"
SCORE = "INSERT INTO score VALUES(?,?,?,?,?)"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    """P638 一個兩組的策略；期次涵蓋四個分段的邊界。"""
    store = Store(tmp_path / "store", create=True)
    numbers = [END - 1, END, END + 1, HOLDOUT_END, HOLDOUT_END + 1, GAP_END, GAP_END + 1]
    store.add_periods("P638", [(period, DAY, OUTCOME) for period in numbers])
    assert store.add_strategy("P638", "alpha", 2) == 1
    assert store.add_version(1, "v1", "code", {}) == 1
    store.add_results(1, [(END, State.COMPLETE, (A, B))])
    return store


def rows(store: Store, table: str) -> list[tuple[object, ...]]:
    return store.db.execute(f"SELECT * FROM {table}").fetchall()


# 第 1 道：同一版本、同一期只有一筆


def test_identical_result_is_stored_once(store: Store) -> None:
    before = rows(store, "result")
    store.add_results(1, [(END, State.COMPLETE, (A, B))])
    assert rows(store, "result") == before


@pytest.mark.parametrize("groups", [(A, A), (B, A)])
def test_different_result_for_the_same_period_is_refused(store: Store, groups: tuple[int]) -> None:
    before = rows(store, "result")
    with pytest.raises(StoreError, match="已有內容不同的結果"):
        store.add_results(1, [(END, State.COMPLETE, groups)])
    assert rows(store, "result") == before


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT OR REPLACE INTO result VALUES(1,{end},'完成',{other})",
        "INSERT OR IGNORE INTO result VALUES(1,{end},'完成',{other})",
        "INSERT INTO result VALUES(1,{end},'完成',{other}) "
        "ON CONFLICT DO UPDATE SET groups=excluded.groups",
        "UPDATE result SET groups={other}",
        "UPDATE result SET state='失敗',groups=x''",
    ],
)
def test_no_sql_statement_can_overwrite_a_result(store: Store, sql: str) -> None:
    before = rows(store, "result")
    with pytest.raises(sqlite3.IntegrityError, match="已有內容不同的結果|不能覆蓋"):
        store.db.execute(sql.format(end=END, other=f"x'{encode((A, A)).hex()}'"))
    assert rows(store, "result") == before


def test_scores_cannot_be_overwritten_and_keep_their_result(store: Store) -> None:
    assert score_version(store, 1) == 1
    assert score_version(store, 1) == 0
    before = rows(store, "score")
    ((_, _, rule, success, ways),) = before
    store.add_scores(1, [(END, rule, success, ways)])
    with pytest.raises(StoreError, match="已有內容不同的成績"):
        store.add_scores(1, [(END, rule, not success, ways)])
    for sql in ("UPDATE score SET success=1-success", "DELETE FROM result"):
        with pytest.raises(sqlite3.IntegrityError, match="不能覆蓋|要先刪除成績"):
            store.db.execute(sql)
    assert rows(store, "score") == before


# 第 2 道：長度和組數相符


@pytest.mark.parametrize("groups", [(A,), (A, B, A), ()])
def test_wrong_number_of_groups_is_refused(store: Store, groups: tuple[int, ...]) -> None:
    with pytest.raises(StoreError, match="長度和組數不符"):
        store.add_results(1, [(END - 1, State.COMPLETE, groups)])


def test_only_complete_periods_carry_groups(store: Store) -> None:
    store.add_results(1, [(END - 1, State.WARMUP, ())])
    with pytest.raises(StoreError, match="長度和組數不符"):
        store.add_results(1, [(GAP_END + 1, State.FAILED, (A, B))])


def test_p638_second_zone_shares_the_same_eight_bytes(store: Store) -> None:
    ((_, _, _, blob),) = rows(store, "result")
    assert len(blob) == 16
    assert (blob[7], blob[15]) == (1, 8)


@pytest.mark.parametrize("group", [0, pack("B649", [1, 2, 3, 4, 5, 6]), A | 1 << 40])
def test_groups_of_another_shape_are_refused(store: Store, group: int) -> None:
    with pytest.raises(StoreError, match="不合規則的組合"):
        store.add_results(1, [(END - 1, State.COMPLETE, (A, group))])


# 第 3 道：期號存在、規則正確


def test_unknown_period_is_refused(store: Store) -> None:
    store.add_periods("T539", [(100000001, DAY, pack_outcome("T539", [1, 2, 3, 4, 5]))])
    for period in (END - 2, 100000001):  # 後者只存在於另一個類別
        with pytest.raises(StoreError, match="沒有這一期"):
            store.add_results(1, [(period, State.COMPLETE, (A, B))])


def test_unknown_version_is_refused(store: Store) -> None:
    with pytest.raises(StoreError, match="沒有這個策略版本"):
        store.add_results(2, [(END, State.COMPLETE, (A, B))])
    with pytest.raises(sqlite3.IntegrityError, match="沒有這個策略版本"):
        store.db.execute(RESULT, (2, END, "完成", encode((A, B))))


@pytest.mark.parametrize("rule", ["B649-1", "B649-2", "T539-1", "P638-2", ""])
def test_wrong_rule_is_refused(store: Store, rule: str) -> None:
    with pytest.raises(StoreError, match="不是這一期的規則"):
        store.add_scores(1, [(END, rule, True, 1)])


def test_rule_and_phase_come_from_the_period_number(store: Store) -> None:
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    store.add_periods("B649", [(103000080, DAY, outcome), (103000081, DAY, outcome)])
    found = store.db.execute("SELECT rule FROM period WHERE category='B649' ORDER BY period")
    assert [rule for (rule,) in found] == ["B649-1", "B649-2"]
    with pytest.raises(sqlite3.OperationalError, match="generated column"):
        store.db.execute(
            "INSERT INTO period(category,period,date,outcome,fingerprint,phase) "
            "VALUES('P638',?,?,?,?,'挑選期')",
            (GAP_END + 2, DAY, OUTCOME, "0" * 64),
        )


def test_scores_need_a_complete_result(store: Store) -> None:
    store.add_results(1, [(END - 1, State.FAILED, ())])
    for period in (END - 1, GAP_END + 1):
        with pytest.raises(StoreError, match="不能計分"):
            store.add_scores(1, [(period, "P638-1", True, 1)])


@pytest.mark.parametrize("ways", [0, 22085449])
def test_impossible_expectation_is_refused(store: Store, ways: int) -> None:
    with pytest.raises(StoreError, match="超出範圍"):
        store.add_scores(1, [(END, "P638-1", True, ways)])


# 第 4 道：保留期與空窗期


@pytest.mark.parametrize(
    ("period", "phase"),
    [
        (END + 1, "保留期"),
        (HOLDOUT_END, "保留期"),
        (HOLDOUT_END + 1, "空窗期"),
        (GAP_END, "空窗期"),
    ],
)
def test_sealed_periods_are_refused(store: Store, period: int, phase: str) -> None:
    for state, groups in ((State.COMPLETE, (A, B)), (State.FAILED, ())):
        with pytest.raises(StoreError, match=f"{phase}的結果不能存放"):
            store.add_results(1, [(period, state, groups)])
    with pytest.raises(StoreError, match="不能計分"):
        store.add_scores(1, [(period, "P638-1", True, 1)])


def test_periods_on_both_sides_of_the_sealed_range_are_accepted(store: Store) -> None:
    store.add_results(1, [(p, State.COMPLETE, (A, B)) for p in (END - 1, GAP_END + 1)])
    assert [row[1] for row in rows(store, "result")] == [END - 1, END, GAP_END + 1]


# 第 5 道：事前固定的組合


@pytest.fixture
def target(store: Store) -> Awaited:
    """最後一期在明天，所以下一期還沒過截止時間。"""
    tomorrow = (date.today() + timedelta(1)).isoformat()
    store.add_periods("P638", [(GAP_END + 2, tomorrow, OUTCOME)])
    found = store.awaited("P638")
    assert found and found.open
    return found


def test_groups_can_be_fixed_once_for_the_next_period(store: Store, target: Awaited) -> None:
    store.add_ahead(1, target, State.COMPLETE, (A, B))
    before = rows(store, "ahead")
    store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert rows(store, "ahead") == before and len(before) == 1
    with pytest.raises(StoreError, match="已經固定了不同的組合"):
        store.add_ahead(1, target, State.COMPLETE, (B, A))
    for sql in (
        "UPDATE ahead SET made=made-9",
        "DELETE FROM ahead",
        f"INSERT OR REPLACE INTO ahead(version,period,basis,date,made,state,groups,verified) "
        f"SELECT version,period,basis,date,made,state,x'{encode((A, A)).hex()}',verified "
        "FROM ahead",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="事前固定的組合不能|已經固定了不同"):
            store.db.execute(sql)
    assert rows(store, "ahead") == before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"period": GAP_END + 2}, "已經有結果"),
        ({"basis": "0" * 64}, "沒有用到最新的期次"),
        ({"period": GAP_END}, "只有切換後"),
        ({"date": DAY}, "過了截止時間"),
        ({"date": "不是日期"}, "過了截止時間"),
    ],
)
def test_groups_that_are_not_ahead_are_refused(
    store: Store, target: Awaited, change: dict[str, object], message: str
) -> None:
    with pytest.raises(StoreError, match=message):
        store.add_ahead(1, target._replace(**change), State.COMPLETE, (A, B))
    assert rows(store, "ahead") == []


def test_the_time_cannot_be_made_up(store: Store, target: Awaited) -> None:
    for minutes in (-10, 10):
        with pytest.raises(sqlite3.IntegrityError, match="過了截止時間"):
            store.db.execute(
                "INSERT INTO ahead(version,period,basis,date,made,state,groups,verified) "
                "VALUES(1,?,?,?,unixepoch()+?,'暖機',x'',0)",
                (target.period, target.basis, target.date, minutes * 60),
            )


def test_fixed_groups_have_the_same_shape_as_results(store: Store, target: Awaited) -> None:
    with pytest.raises(StoreError, match="長度和組數不符"):
        store.add_ahead(1, target, State.COMPLETE, (A,))
    with pytest.raises(StoreError, match="不合規則的組合"):
        store.add_ahead(1, target, State.COMPLETE, (A, 0))
    with pytest.raises(StoreError, match="沒有這個策略版本"):
        store.add_ahead(2, target, State.WARMUP, ())
    store.add_ahead(1, target, State.WARMUP, ())


def test_only_periods_after_the_sealed_range_are_awaited(tmp_path: Path) -> None:
    store = Store(tmp_path / "early", create=True)
    assert store.awaited("P638") is None
    store.add_periods("P638", [(GAP_END - 1, "2026-12-03", OUTCOME)])
    assert store.awaited("P638") is None  # 下一期還在空窗期
    store.add_periods("P638", [(GAP_END, "2026-12-07", OUTCOME)])
    found = store.awaited("P638")
    assert found and (found.period, found.date) == (GAP_END + 1, "2026-12-10")


def test_an_older_file_only_gains_the_new_table(store: Store, tmp_path: Path) -> None:
    from msa import store as sm

    path = tmp_path / "store"
    assert not outdated(path)
    target = store.awaited("P638")
    assert target is not None
    store.add_ahead(1, target._replace(date="2027-01-01"), State.WARMUP, ())
    before_ahead = [row[:7] for row in rows(store, "ahead")]
    for name in ("ahead_checked", "ahead_fixed", "ahead_kept"):
        store.db.execute(f"DROP TRIGGER {name}")
    store.db.execute("DROP TABLE ahead")
    store.db.execute("DROP TABLE clock_guard")
    store.db.execute("DROP TABLE pending_conflict")
    for statement in sm._AHEAD_LEGACY.values():
        store.db.execute(statement)
    for row in before_ahead:
        store.db.execute("INSERT INTO ahead VALUES(?,?,?,?,?,?,?)", row)
    before = {table: rows(store, table) for table in ("period", "strategy", "version", "result")}
    store.close()
    assert outdated(path)
    upgrade(path)
    assert not outdated(path)
    again = Store(path)
    assert {table: rows(again, table) for table in before} == before
    assert [row[:7] for row in rows(again, "ahead")] == before_ahead
    assert again.db.execute("SELECT DISTINCT verified FROM ahead").fetchall() == [(0,)]
    again.db.execute("DROP TABLE ahead")
    again.db.execute("DROP TRIGGER score_fixed")  # 不是已知的舊結構，就不補
    again.close()
    assert not outdated(path)
    upgrade(path)
    with pytest.raises(StoreError, match="結構和目前的程式不同"):
        Store(path)


# 其他


def test_a_failed_batch_leaves_nothing_behind(store: Store) -> None:
    before = rows(store, "result")
    with pytest.raises(StoreError):
        store.add_results(1, [(END - 1, State.COMPLETE, (A, B)), (END + 1, State.COMPLETE, (A, B))])
    assert rows(store, "result") == before


def test_period_fingerprints_chain(tmp_path: Path) -> None:
    def build(name: str, middle: int) -> list[tuple[object, ...]]:
        store = Store(tmp_path / name, create=True)
        store.add_periods("P638", [(END - 2, DAY, A), (END - 1, DAY, middle), (END, DAY, A)])
        return store.db.execute("SELECT fingerprint FROM period ORDER BY period").fetchall()

    first, second = build("first", A), build("second", B)
    assert first[0] == second[0]
    assert first[1] != second[1] and first[2] != second[2]
    assert build("again", A) == first


CHANGES: list[tuple[str, Callable[[Store], object]]] = [
    ("已有內容不同的資料", lambda s: s.add_periods("P638", [(END, DAY, A)])),
    ("不能從中間插入", lambda s: s.add_periods("P638", [(END - 2, DAY, A)])),
]


@pytest.mark.parametrize(("message", "change"), CHANGES)
def test_periods_only_grow_at_the_end(
    store: Store, message: str, change: Callable[[Store], object]
) -> None:
    before = rows(store, "period")
    store.add_periods("P638", [(END, DAY, OUTCOME)])
    with pytest.raises(StoreError, match=message):
        change(store)
    for sql in ("UPDATE period SET outcome=1", "DELETE FROM period"):
        with pytest.raises(sqlite3.IntegrityError, match="期次資料不能"):
            store.db.execute(sql)
    assert rows(store, "period") == before


def test_any_change_makes_a_new_version_and_one_is_active(store: Store) -> None:
    assert store.add_version(1, "v1", "code", {}) == 1
    others = [
        store.add_version(1, "v1", "other code", {}),
        store.add_version(1, "v1", "code", {"window": 5}),
        store.add_version(1, "v1", "code", {}, seed=7),
        store.add_version(1, "v1", "code", {}, parent=1),
    ]
    assert others == [2, 3, 4, 5]
    for version in (1, 4):
        store.activate(version)
        assert store.db.execute("SELECT id FROM version WHERE active=1").fetchall() == [(version,)]
    with pytest.raises(StoreError):
        store.activate(9)
    assert store.db.execute("SELECT id FROM version WHERE active=1").fetchall() == [(4,)]
    with pytest.raises(sqlite3.IntegrityError, match="就是新版本"):
        store.db.execute("UPDATE version SET seed=1 WHERE id=1")


def test_group_count_is_part_of_the_strategy(store: Store) -> None:
    assert store.add_strategy("P638", "alpha", 2) == 1
    assert store.add_strategy("P638", "alpha", 3) == 2
    assert store.add_strategy("T539", "alpha", 2) == 3
    codes = store.db.execute("SELECT code FROM strategy ORDER BY id").fetchall()
    assert codes == [("P-0001",), ("P-0002",), ("T-0001",)]
    with pytest.raises(sqlite3.IntegrityError, match="不能修改"):
        store.db.execute("UPDATE strategy SET groups=3 WHERE id=1")


def test_creating_never_replaces_a_file_and_opening_checks_the_structure(
    store: Store, tmp_path: Path
) -> None:
    with pytest.raises(FileExistsError):
        Store(tmp_path / "store", create=True)
    with pytest.raises(sqlite3.OperationalError):
        Store(tmp_path / "missing")
    assert len(rows(Store(tmp_path / "store"), "result")) == 1
    assert "result_checked" in SCHEMA
    store.db.execute("DROP TRIGGER result_checked")
    with pytest.raises(StoreError, match="結構和目前的程式不同"):
        Store(tmp_path / "store")


def test_clock_rollback_refuses_ahead_without_changing_schema(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from msa import store as sm

    before_schema = dict(
        store.db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL")
    )
    assert before_schema == SCHEMA

    store.add_ahead(1, target, State.COMPLETE, (A, B))
    recorded = store.recorded_time()
    assert recorded is not None

    class FakeDateTime(datetime):
        current = datetime.fromtimestamp(recorded - 60, tz=UTC)

        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return cls.current

    monkeypatch.setattr(sm, "datetime", FakeDateTime)
    assert store.clock_behind()
    with pytest.raises(StoreError, match="電腦時間早於資料庫已記錄的時間"):
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert len(rows(store, "ahead")) == 1
    after_schema = dict(
        store.db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL")
    )
    assert after_schema == SCHEMA


def test_changed_boot_identity_fails_closed_even_when_wall_is_above_watermark(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from msa import store as sm

    wall = int(datetime.now(UTC).timestamp())
    old_continuous = 300_000_000_000
    watermark = wall - 120

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return datetime.fromtimestamp(wall, tz=UTC)

    monkeypatch.setattr(sm, "datetime", FakeDateTime)
    monkeypatch.setattr(sm, "_boot_id", lambda: "new-boot")
    monkeypatch.setattr(sm, "_continuous_ns", lambda: 1_000_000)
    store.db.execute(
        "INSERT INTO clock_guard(singleton,max_wall,boot_id,continuous_ns) VALUES(1,?,?,?)",
        (watermark, "previous-boot", old_continuous),
    )

    assert wall > watermark
    assert target.open  # 截止日在明天，wall 仍在有效期限內。
    assert store.clock_behind()
    with pytest.raises(StoreError, match="重開機後的連續時鐘無法驗證"):
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert rows(store, "ahead") == []


def test_suspend_aware_clock_rejects_unobserved_sleep_and_rollback(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import store as sm

    wall = int(datetime.now(UTC).timestamp())
    continuous = 100_000_000_000
    monkeypatch.setattr(sm, "_boot_id", lambda: "synthetic-boot")
    monkeypatch.setattr(sm, "_continuous_ns", lambda: continuous)
    store.db.execute(
        "INSERT INTO clock_guard(singleton,max_wall,boot_id,continuous_ns) VALUES(1,?,?,?)",
        (wall - 120, "synthetic-boot", continuous),
    )

    # The wall clock advanced normally by two minutes; the next two minutes pass
    # on the sleep-aware clock while wall time rolls back to the previous value.
    continuous += 120_000_000_000
    assert not store.clock_behind()
    continuous += 120_000_000_000
    assert store.clock_behind()
    with pytest.raises(StoreError, match="早於資料庫已記錄的時間"):
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert rows(store, "ahead") == []


def test_unknown_suspend_clock_fails_closed(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import store as sm

    monkeypatch.setattr(sm, "_boot_id", lambda: None)
    monkeypatch.setattr(sm, "_continuous_ns", lambda: None)
    assert store.clock_behind()
    with pytest.raises(StoreError, match="早於資料庫已記錄的時間"):
        store.add_ahead(1, target, State.COMPLETE, (A, B))


def test_candidate_ahead_is_not_verified_when_commit_crosses_cutoff(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import store as sm

    base_continuous = 300_000_000_000
    monkeypatch.setattr(sm, "_boot_id", lambda: "synthetic-boot")
    monotonic = {"value": base_continuous}
    monkeypatch.setattr(sm, "_continuous_ns", lambda: monotonic["value"])
    assert not store.clock_behind()

    with store.writing():
        store.add_results(1, [(END - 1, State.COMPLETE, (A, B))])
        score_version(store, 1)
    old_results = rows(store, "result")
    old_scores = rows(store, "score")

    original_check = Store._check_pending_ahead

    class AfterCutoff(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            from msa.periods import closes_at

            return closes_at(target.date) + timedelta(seconds=1)

    def after_final_check(self: Store) -> None:
        original_check(self)
        if self._pending_ahead:
            monkeypatch.setattr(sm, "datetime", AfterCutoff)
            monotonic["value"] += 5 * 24 * 60 * 60 * 1_000_000_000

    monkeypatch.setattr(Store, "_check_pending_ahead", after_final_check)
    # A commit can be delayed after its last in-transaction check. The committed
    # row remains a candidate, and the post-commit verifier must reject it.
    with store.writing():
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert store.verify_ahead(1, target) is False
    assert rows(store, "result") == old_results
    assert rows(store, "score") == old_scores
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(0,)]


def test_reader_held_commit_crossing_cutoff_leaves_candidate_unverified(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time
    from datetime import timezone

    from msa import periods

    # Make a short, real wall-clock deadline. SQLite's held read transaction
    # lets the candidate writes finish but blocks their COMMIT until released.
    local_now = datetime.now(UTC).astimezone(timezone(timedelta(hours=8)))
    deadline = local_now.replace(microsecond=0) + timedelta(seconds=3)
    monkeypatch.setattr(periods, "CUTOFF", deadline.strftime("T%H:%M:%S+08:00"))
    target = target._replace(date=deadline.date().isoformat())
    assert target.open

    score_version(store, 1)
    history_before = {name: rows(store, name) for name in ("result", "score")}
    path = Path(str(store.db.execute("PRAGMA database_list").fetchone()[2]))
    reader = sqlite3.connect(str(path))
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM period").fetchone()

    ready = threading.Event()
    outcome: list[BaseException] = []
    original_check = Store._check_pending_ahead

    def observed_check(self: Store) -> None:
        original_check(self)
        if self._pending_ahead:
            ready.set()

    monkeypatch.setattr(Store, "_check_pending_ahead", observed_check)

    def write_candidate() -> None:
        writer_store = Store(path)
        try:
            with writer_store.writing():
                writer_store.add_ahead(1, target, State.COMPLETE, (A, B))
        except BaseException as error:
            outcome.append(error)
        finally:
            writer_store.close()

    writer = threading.Thread(target=write_candidate)
    writer.start()
    try:
        assert ready.wait(5)
        # Leave the reader lock in place through the cutoff; the writer's
        # transaction cannot return from COMMIT until this connection ends it.
        current = datetime.now(UTC).astimezone(timezone(timedelta(hours=8)))
        wait = (deadline - current).total_seconds()
        if wait > 0:
            time.sleep(wait + 0.15)
    finally:
        reader.rollback()
        reader.close()
    writer.join(5)
    assert not writer.is_alive()
    assert outcome == []
    assert not target.open
    assert store.verify_ahead(1, target) is False
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(0,)]
    assert {name: rows(store, name) for name in ("result", "score")} == history_before


def test_locked_database_raises_plain_store_error(tmp_path: Path) -> None:
    import os
    import select

    path = tmp_path / "locked.db"
    store = Store(path, create=True)
    store.close()

    ready_read, ready_write = os.pipe()
    release_read, release_write = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(ready_read)
            os.close(release_write)
            reader = sqlite3.connect(str(path))
            reader.execute("BEGIN")
            reader.execute("SELECT count(*) FROM period").fetchone()
            os.write(ready_write, b"G")
            os.read(release_read, 1)
        finally:
            os._exit(0)
    os.close(ready_write)
    os.close(release_read)
    try:
        ready, _, _ = select.select([ready_read], [], [], 30)
        assert ready and os.read(ready_read, 1) == b"G"
        writer = Store(path)
        try:
            with pytest.raises(StoreError, match="被其他程式占用"):
                writer.add_strategy("T539", "blocked", 1)
        finally:
            writer.close()
    finally:
        os.write(release_write, b"R")
        os.waitpid(pid, 0)
        os.close(ready_read)
        os.close(release_write)
