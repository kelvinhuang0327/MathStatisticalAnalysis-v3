import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from msa import scoring as scoring_module
from msa import store as sm
from msa.chance import exact_ways
from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES, closes_at
from msa.scoring import score_periods, score_version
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


def test_a_period_succeeds_when_any_played_group_wins() -> None:
    period = BOUNDARIES["T539"].selection_end
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    winning = pack("T539", [1, 2, 10, 11, 12])
    losing = pack("T539", [6, 7, 8, 9, 10])

    (scored,) = score_periods(
        {period: ("T539-1", outcome)},
        [(period, (winning, losing))],
    )
    assert scored[:3] == (period, "T539-1", True)


def test_known_expectations_are_separate_for_different_rules() -> None:
    b649_period = BOUNDARIES["B649"].selection_end
    p638_period = BOUNDARIES["P638"].selection_end
    b649_group = pack("B649", [1, 2, 3, 4, 5, 6])
    p638_group = pack("P638", [1, 2, 3, 4, 5, 6], 1)
    played = [(b649_period, (b649_group,)), (p638_period, (p638_group,))]
    periods = {
        b649_period: ("B649-2", pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)),
        p638_period: ("P638-1", pack_outcome("P638", [1, 2, 3, 4, 5, 6], 1)),
    }

    found = score_periods(periods, played, {})
    assert {rule: ways for _, rule, _, ways in found} == {
        "B649-2": exact_ways("B649-2", [b649_group]),
        "P638-1": exact_ways("P638-1", [p638_group]),
    }


@pytest.mark.parametrize(
    ("period", "sealed_phase"),
    [(END + 1, "保留期"), (GAP_END, "空窗期")],
)
def test_score_periods_rejects_sealed_periods_before_calculation(
    period: int, sealed_phase: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def called(name: str) -> None:
        calls.append(name)
        raise AssertionError(f"{name} must not run for a sealed period")

    monkeypatch.setattr(scoring_module, "mark", lambda *args: called("mark"))
    monkeypatch.setattr(scoring_module, "exact_ways", lambda *args: called("exact_ways"))
    with pytest.raises(ValueError, match=rf"第 {period} 期屬於{sealed_phase}"):
        score_periods({period: ("P638-1", OUTCOME)}, [(period, [A, B])])
    assert calls == []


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
        f"INSERT OR REPLACE INTO ahead SELECT version,period,basis,date,made,state,"
        f"x'{encode((A, A)).hex()}',verified FROM ahead",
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
                "INSERT INTO ahead VALUES(1,?,?,?,unixepoch()+?,'暖機',x'',0)",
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


@pytest.mark.parametrize("had_ahead", [False, True])
def test_an_older_file_only_gains_the_new_table(
    store: Store, tmp_path: Path, had_ahead: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "store"
    assert not outdated(path)
    target = store.awaited("P638")
    assert target is not None
    store.add_ahead(1, target._replace(date="2099-01-01"), State.WARMUP, ())
    fixed = [row[:7] for row in rows(store, "ahead")]
    for table in ("ahead", "clock_guard", "pending_conflict"):
        store.db.execute(f"DROP TABLE {table}")
    if had_ahead:  # 目前正式庫的樣子：有事前固定，但沒有 verified 欄
        for statement in sm._AHEAD_V1.values():
            store.db.execute(statement)
        store.db.execute("INSERT INTO ahead VALUES(?,?,?,?,?,?,?)", fixed[0])
    before = {table: rows(store, table) for table in ("period", "strategy", "version", "result")}
    store.close()
    assert outdated(path)
    connect = sqlite3.connect
    timeouts: list[float] = []

    def tracked_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        timeouts.append(float(kwargs["timeout"]))
        return connect(*args, **kwargs)

    monkeypatch.setattr(sm.sqlite3, "connect", tracked_connect)
    upgrade(path)
    assert timeouts == [sm.WRITE_TIMEOUT_SECONDS]
    assert not outdated(path)
    again = Store(path)
    assert {table: rows(again, table) for table in before} == before
    assert rows(again, "ahead") == ([(*fixed[0], 1)] if had_ahead else [])  # 原本的照樣算數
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


def clock(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    class Fake(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return moment

    monkeypatch.setattr(sm, "datetime", Fake)


def test_only_a_clock_that_goes_back_refuses_ahead(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    store.remember_time()
    clock(monkeypatch, now + timedelta(days=3))  # 隔幾天、重新開機或睡眠醒來
    assert not store.clock_behind()
    store.remember_time()
    clock(monkeypatch, now)
    assert store.clock_behind()
    with pytest.raises(StoreError, match="電腦時間早於資料庫已記錄的時間"):
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert rows(store, "ahead") == []


def test_fixed_only_counts_when_committed_before_the_cutoff(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    with store.writing():
        store.add_ahead(1, target, State.COMPLETE, (A, B))
    with monkeypatch.context() as late:  # 提交前睡著，醒來已經過了截止
        clock(late, closes_at(target.date) + timedelta(seconds=1))
        assert not store.verify_ahead(target)
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(0,)]
    assert store.verify_ahead(target)
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(1,)]


def test_busy_write_waits_past_five_seconds_and_cutoff_without_blocking_reads(
    store: Store, target: Awaited, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cutoff = closes_at(target.date)
    moments = [cutoff - timedelta(seconds=10)]

    class Fake(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return moments[0]

    monkeypatch.setattr(sm, "datetime", Fake)
    ready = threading.Event()
    write_started = threading.Event()
    verified: list[bool] = []
    errors: list[Exception] = []
    elapsed: list[float] = []

    def hold_read_lock() -> None:
        reader = sqlite3.connect(tmp_path / "store")
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM period").fetchone()
        ready.set()
        time.sleep(6)
        moments[0] = cutoff + timedelta(seconds=1)
        reader.close()

    def write_ahead() -> None:
        writer = Store(tmp_path / "store")
        writer.db.create_function("unixepoch", 0, lambda: int(moments[0].timestamp()))
        started = time.monotonic()
        write_started.set()
        try:
            with writer.writing():
                writer.add_ahead(1, target, State.COMPLETE, (A, B))
            verified.append(writer.verify_ahead(target))
        except Exception as error:
            errors.append(error)
        finally:
            elapsed.append(time.monotonic() - started)
            writer.close()

    reader = threading.Thread(target=hold_read_lock)
    reader.start()
    assert ready.wait(timeout=2)
    writer = threading.Thread(target=write_ahead)
    writer.start()
    assert write_started.wait(timeout=2)
    time.sleep(0.2)
    read_started = time.monotonic()
    readonly = Store(tmp_path / "store", read_only=True)
    try:
        readonly.db.execute("SELECT count(*) FROM strategy").fetchone()
    finally:
        readonly.close()
    read_elapsed = time.monotonic() - read_started
    writer.join(timeout=7)
    reader.join(timeout=2)
    assert not writer.is_alive()
    assert not reader.is_alive()
    assert errors == []
    assert elapsed[0] > 5
    assert verified == [False]
    assert read_elapsed < 1
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(0,)]


def test_overlapping_readers_cannot_starve_a_write(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sm, "WRITE_TIMEOUT_SECONDS", 5)
    done = threading.Event()
    reads: list[float] = []
    errors: list[Exception] = []

    def keep_reading(delay: float) -> None:
        time.sleep(delay)
        while not done.is_set():
            started = time.monotonic()
            try:
                with closing(sqlite3.connect(tmp_path / "store", timeout=5)) as reader:
                    reader.execute("BEGIN")
                    reader.execute("SELECT count(*) FROM period").fetchone()
                    reads.append(time.monotonic() - started)
                    time.sleep(0.3)
            except sqlite3.Error as error:
                errors.append(error)

    readers = [threading.Thread(target=keep_reading, args=(n * 0.1,)) for n in range(3)]
    for reader in readers:
        reader.start()
    try:
        time.sleep(0.5)
        store.add_strategy("T539", "between readers", 1)
    finally:
        done.set()
        for reader in readers:
            reader.join(timeout=10)
    assert errors == []
    assert len(reads) >= 3
    assert max(reads) < sm.READ_TIMEOUT_SECONDS


def test_the_longest_wait_can_still_fix_the_next_period(
    store: Store, target: Awaited, monkeypatch: pytest.MonkeyPatch
) -> None:
    began = closes_at(target.date) - timedelta(hours=1)

    class Fake(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return began

    monkeypatch.setattr(sm, "datetime", Fake)
    written = int(began.timestamp()) + sm.WRITE_TIMEOUT_SECONDS + 5
    store.db.create_function("unixepoch", 0, lambda: written)
    store.add_ahead(1, target, State.COMPLETE, (A, B))
    assert store.db.execute("SELECT verified FROM ahead").fetchall() == [(1,)]


def test_read_only_connection_keeps_five_second_timeout(store: Store, tmp_path: Path) -> None:
    assert store.db.execute("PRAGMA busy_timeout").fetchone() == (sm.WRITE_TIMEOUT_SECONDS * 1000,)
    readonly = Store(tmp_path / "store", read_only=True)
    try:
        assert readonly.db.execute("PRAGMA busy_timeout").fetchone() == (
            sm.READ_TIMEOUT_SECONDS * 1000,
        )
    finally:
        readonly.close()


def test_a_busy_database_is_explained(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = sqlite3.connect(tmp_path / "store")
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM period").fetchone()
    monkeypatch.setattr(sm, "WRITE_TIMEOUT_SECONDS", 0.05)
    with pytest.raises(StoreError, match="正在被其他程式使用"):
        store.add_strategy("T539", "blocked", 1)
    assert not store.db.in_transaction
    assert store.db.execute("SELECT count(*) FROM strategy WHERE name='blocked'").fetchone() == (0,)
    reader.close()
    store.add_strategy("T539", "blocked", 1)  # 放開之後可以照常寫
