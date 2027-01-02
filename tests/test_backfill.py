"""補算：只算缺的、可以中斷、不碰保留期與空窗期，程式改變了就不寫。"""

import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from msa import backfill as core
from msa import places
from msa.api import create_app
from msa.backfill import (
    BackfillError,
    History,
    Progress,
    Runner,
    ahead,
    backfill,
    missing,
    plan,
)
from msa.cli import main
from msa.details import find as detail
from msa.details import records, segments
from msa.groups import pack_outcome
from msa.periods import BOUNDARIES
from msa.store import State, Store, StoreError
from msa.strategies import BEST_LAYOUT, find, pick_all
from msa.strategies.base import Draw, Target
from msa.strategies.methods import Formula
from test_strategies import draws

EARLY = 45
BOUNDS = BOUNDARIES["T539"]
# 挑選期的頭尾、保留期、空窗期與切換後各有幾期。
PERIODS = [
    *range(BOUNDS.first, BOUNDS.first + EARLY),
    *range(BOUNDS.selection_end - 4, BOUNDS.selection_end + 4),
    BOUNDS.holdout_end + 1,
    BOUNDS.gap_end + 1,
    BOUNDS.gap_end + 2,
]
ALLOWED = [p for p in PERIODS if p <= BOUNDS.selection_end or p > BOUNDS.gap_end]
NAMES = ("t539_biglotto_smart_2bet", "t539_biglotto_smart_2bet_layout", "t539_biglotto_dms_1bet")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """獨立的專案資料夾，裡面有還沒計算過的三個策略。"""
    monkeypatch.setattr(places, "ROOT", tmp_path)
    monkeypatch.setattr(places, "MAIN", tmp_path)
    monkeypatch.setattr(places, "DATABASE", tmp_path / "data" / "msa.db")
    monkeypatch.setattr(core, "NEEDED_BYTES", 0)
    monkeypatch.setattr(core, "ADDED", dict.fromkeys(BOUNDARIES, ()))
    monkeypatch.setattr(core, "WORKERS", 2)
    monkeypatch.setattr(core, "PIECES_PER_WORKER", 2)  # 分成好幾批
    monkeypatch.setattr(core, "PERIODS_PER_PIECE", 10)
    places.DATABASE.parent.mkdir()
    store = Store(places.DATABASE, create=True)
    rows = draws("T539", len(PERIODS))
    store.add_periods(
        "T539",
        [
            (period, row.date, pack_outcome("T539", row.numbers))
            for period, row in zip(PERIODS, rows, strict=True)
        ],
    )
    for name in NAMES:
        version = store.add_version(
            store.add_strategy("T539", name, find("T539", name).groups), "v1", "code", {}
        )
        store.activate(version)
    store.close()
    before = signal.getsignal(signal.SIGINT)
    yield tmp_path
    signal.signal(signal.SIGINT, before)


def run(stop: threading.Event | None = None) -> list[Progress]:
    seen: list[Progress] = []
    backfill(["T539"], seen.append, stop)
    return seen


def contents() -> dict[str, list[Any]]:
    store = Store(places.DATABASE, read_only=True)
    try:
        return {
            table: store.db.execute(f"SELECT * FROM {table} ORDER BY version,period").fetchall()
            for table in ("result", "score")
        }
    finally:
        store.close()


def test_everything_missing_is_computed_once(home: Path) -> None:
    assert run()[-1] == Progress(len(ALLOWED) * 3, len(ALLOWED) * 3, ())
    rows = contents()
    assert {period for _, period, _, _ in rows["result"]} == set(ALLOWED)
    complete = [row[:2] for row in rows["result"] if row[2] == State.COMPLETE]
    assert len(complete) > len(ALLOWED) and [row[:2] for row in rows["score"]] == complete
    assert run() == [Progress(0, 0, ())]
    assert contents() == rows
    assert list((home / "work").iterdir()) == []  # 沒有留下暫存


def test_a_new_period_only_adds_its_own_results(home: Path) -> None:
    run()
    before = contents()
    store = Store(places.DATABASE)
    store.add_periods("T539", [(PERIODS[-1] + 1, "2026-12-01", pack_outcome("T539", range(1, 6)))])
    assert missing(store, "T539") == 3
    store.close()
    assert run()[-1].done == 3
    after = contents()
    assert [row for row in after["result"] if row[1] <= PERIODS[-1]] == before["result"]
    assert len(after["result"]) == len(before["result"]) + 3


def test_added_strategies_are_registered_once(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """名單上、資料庫裡還沒有的策略：先登記並啟用，結構版接在母策略後面，再補算。"""
    run()
    before = contents()
    mother, layout = "t539_biglotto_cold_hunter_1bet", "t539_biglotto_dms_1bet_layout"
    monkeypatch.setattr(core, "ADDED", {"T539": (mother, layout, NAMES[0])})
    store = Store(places.DATABASE, read_only=True)
    assert missing(store, "T539") == len(ALLOWED) * 2
    store.close()
    assert run()[-1] == Progress(len(ALLOWED) * 2, len(ALLOWED) * 2, ())
    after = contents()
    assert run() == [Progress(0, 0, ())]
    store = Store(places.DATABASE, read_only=True)
    known = {
        name: (version, active, parent, groups)
        for name, groups, version, active, parent in store.db.execute(
            "SELECT s.name,s.groups,v.id,v.active,v.parent "
            "FROM strategy s JOIN version v ON v.strategy=s.id"
        )
    }
    store.close()
    assert known.keys() == {*NAMES, mother, layout}
    assert known[mother][1:] == (1, None, find("T539", mother).groups)
    assert known[layout][1:] == (1, known["t539_biglotto_dms_1bet"][0], 1)
    for table, rows in before.items():  # 原本的結果沒有變
        assert rows == [row for row in after[table] if row[0] <= len(NAMES)]


def test_stopping_and_continuing_gives_the_same_results(home: Path, tmp_path: Path) -> None:
    whole = tmp_path / "whole"
    whole.write_bytes(places.DATABASE.read_bytes())
    run()
    expected = contents()
    places.DATABASE.write_bytes(whole.read_bytes())

    stop = threading.Event()

    def stop_soon(progress: Progress) -> None:
        if progress.done:
            stop.set()

    partial = backfill(["T539"], stop_soon, stop)
    assert 0 < partial.done < partial.total
    assert run()[-1].done == partial.total - partial.done
    assert contents() == expected


def test_a_killed_run_leaves_only_complete_batches(home: Path) -> None:
    """強制結束整組程序，再重新執行。"""
    script = home / "run.py"
    script.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "from msa import backfill, places\n"
        "if __name__ == '__main__':\n"
        "    places.ROOT = places.MAIN = Path(sys.argv[1])\n"
        "    places.DATABASE = places.MAIN / 'data' / 'msa.db'\n"
        "    backfill.NEEDED_BYTES, backfill.WORKERS, backfill.PERIODS_PER_PIECE = 0, 1, 5\n"
        "    backfill.ADDED = {'T539': ()}\n"
        "    backfill.backfill(['T539'], lambda p: print(p.done, flush=True))\n",
        encoding="utf-8",
    )
    with subprocess.Popen(
        [sys.executable, str(script), str(home)],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True,
    ) as process:  # fmt: skip
        assert process.stdout
        assert process.stdout.readline() == "0\n"
        assert int(process.stdout.readline()) > 0
        os.killpg(process.pid, signal.SIGKILL)
    assert places.work_states() == {"backfill": False}  # 畫面會顯示已中斷
    left = len(contents()["result"])
    assert 0 < left <= len(ALLOWED) * 3
    finished = run()[-1]
    assert finished.done == finished.total == len(ALLOWED) * 3 - left
    assert places.work_states() == {}


def test_strategies_never_see_a_period_that_is_not_earlier(home: Path) -> None:
    store = Store(places.DATABASE)
    history = History(store, "T539")
    for period in ALLOWED:
        rows, target = history.before(period)
        assert int(target.draw) == period
        assert [int(row.draw) for row in rows] == [p for p in PERIODS if p < period]
    pieces, _ = plan(store, "T539")
    chosen = {period for piece in pieces for period in piece.periods}
    assert chosen == set(ALLOWED)
    assert sorted(len(piece.members) for piece in pieces) == [1] * 6 + [2] * 6  # 和母策略一起算
    assert pieces[0].periods[-1] == ALLOWED[-1]  # 最新的先算


def test_layout_version_reuses_its_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    original = Formula.pick

    def counted(self: Formula, *args: Any) -> Any:
        calls.append(self)
        return original(self, *args)

    monkeypatch.setattr(Formula, "pick", counted)
    rows = draws("T539", 200)
    strategies = [find("T539", name) for name in NAMES]
    history, target = rows[:-1], Target(rows[-1].draw, rows[-1].date)
    together = pick_all(strategies, history, target)
    assert len(calls) == 1  # 三個策略裡，兩個用到同一個演算法
    assert together == [strategy.pick(history, target) for strategy in strategies]


def test_best_layout_registers_under_its_parent_and_shares_backfill_work(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run()  # 完成既有策略，讓下方工作只含母策略與新版本
    parent = "t539_biglotto_mwsc_3bet__source_parity_v1"
    best = parent + BEST_LAYOUT
    store = Store(places.DATABASE)
    parent_id = store.add_strategy("T539", parent, find("T539", parent).groups)
    parent_version = store.add_version(parent_id, "v1", "code", {})
    store.activate(parent_version)
    monkeypatch.setattr(core, "ADDED", {"T539": (best,)})
    core.register(store, "T539")
    child_version, linked_parent = store.db.execute(
        "SELECT v.id,v.parent FROM version v JOIN strategy s ON s.id=v.strategy WHERE s.name=?",
        (best,),
    ).fetchone()
    pieces, problems = plan(store, "T539")
    store.close()

    assert linked_parent == parent_version
    assert not problems and pieces
    assert all({member.name for member in piece.members} == {parent, best} for piece in pieces)
    assert all(
        {member.version for member in piece.members} == {parent_version, child_version}
        for piece in pieces
    )

    calls = []
    original = Formula.pick

    def counted(self: Formula, *args: Any) -> Any:
        calls.append(self)
        return original(self, *args)

    monkeypatch.setattr(Formula, "pick", counted)
    rows = draws("T539", 200)
    strategies = [find("T539", name) for name in (parent, best)]
    target = Target(rows[-1].draw, rows[-1].date)
    picked = pick_all(strategies, rows[:-1], target)
    assert len(calls) == 1
    assert picked == [strategy.pick(rows[:-1], target) for strategy in strategies]


def test_a_changed_program_is_not_mixed_with_stored_results(home: Path) -> None:
    """存好的組合和現在算出來的不同時，不補算這個策略，其他的照常。"""
    store = Store(places.DATABASE)
    (version, groups) = store.db.execute(
        "SELECT v.id,s.groups FROM version v JOIN strategy s ON s.id=v.strategy WHERE s.name=?",
        (NAMES[0],),
    ).fetchone()
    wrong = [pack_outcome("T539", range(k + 1, k + 6)) for k in range(groups)]
    store.add_results(version, [(ALLOWED[-1], State.COMPLETE, wrong)])
    store.close()
    finished = run()[-1]
    assert len(finished.problems) == 1 and NAMES[0] in finished.problems[0]
    assert finished.done == finished.total - (len(ALLOWED) - 1)
    assert [row[0] for row in contents()["result"]].count(version) == 1


def test_a_strategy_without_a_program_is_reported(home: Path) -> None:
    store = Store(places.DATABASE)
    version = store.add_version(store.add_strategy("T539", "未登記", 1), "v1", "code", {})
    store.activate(version)
    store.close()
    finished = run()[-1]
    assert finished.done == finished.total == len(ALLOWED) * 3
    assert finished.problems == ("T539 未登記：還沒有這個策略的程式",)


@pytest.mark.parametrize("error", [MemoryError, ImportError, OSError])
def test_a_broken_computer_is_not_a_failed_strategy(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    def broken(*_: object) -> None:
        raise error

    monkeypatch.setattr(Formula, "pick", broken)
    rows: tuple[Draw, ...] = draws("T539", 200)
    with pytest.raises(error):
        pick_all([find("T539", NAMES[1])], rows[:-1], Target(rows[-1].draw, rows[-1].date))


def test_missing_database_low_space_and_a_second_run_are_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with places.working("backfill"), pytest.raises(places.PlaceError, match="已經有一份"):
        run()
    monkeypatch.setattr(core, "NEEDED_BYTES", 10**18)
    with pytest.raises(BackfillError, match="可用空間不足"):
        run()
    places.DATABASE.unlink()
    with pytest.raises(BackfillError, match="還沒有資料"):
        run()


def test_the_command_fills_and_reports(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--backfill"]) == 0
    assert "補算完成" in capsys.readouterr().out
    assert main(["run", "--backfill"]) == 0
    assert "沒有缺少的期數" in capsys.readouterr().out


def test_the_page_can_start_follow_and_stop(home: Path) -> None:
    runner = Runner()
    app = create_app(home, places.DATABASE, runner=runner)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        status = client.get("/api/status").json()
        assert [item["missing"] for item in status["categories"]] == [0, 0, len(ALLOWED) * 3]
        assert status["backfill"]["running"] is False and status["backfill"]["total"] is None
        assert client.post("/api/backfill").status_code == 403  # 別的網站送來的要求
        assert not runner.running
        headers = {"X-MSA": "1"}
        assert client.post("/api/backfill", headers=headers).json()["running"] is True
        assert client.post("/api/backfill", headers=headers).status_code == 409
        deadline = time.monotonic() + 60
        while runner.running and time.monotonic() < deadline:
            time.sleep(0.1)
        body = client.get("/api/status").json()
        assert body["backfill"] == {
            "running": False, "stopping": False, "done": len(ALLOWED) * 3,
            "total": len(ALLOWED) * 3, "problems": [], "error": None,
        }  # fmt: skip
        assert body["categories"][2]["missing"] == 0
        assert client.delete("/api/backfill", headers=headers).status_code == 202


def test_closing_the_service_stops_the_work(home: Path) -> None:
    runner = Runner()
    with TestClient(create_app(home, places.DATABASE, runner=runner)):
        runner.start()
    assert not runner.running
    with contextlib.suppress(BackfillError):
        run()
    assert len(contents()["result"]) == len(ALLOWED) * 3


# 事前固定


def add_period(days: int, *, period: int | None = None) -> int:
    """加入一期，日期是今天的幾天後。這樣就能決定下一期過了截止時間沒有。"""
    store = Store(places.DATABASE)
    (last,) = store.db.execute("SELECT max(period) FROM period").fetchone()
    if not period:
        assert last is not None
        period = last + 1
    assert period is not None
    day = (date.today() + timedelta(days)).isoformat()
    store.add_periods("T539", [(period, day, pack_outcome("T539", range(1, 6)))])
    store.close()
    return period


def fixed() -> list[tuple[Any, ...]]:
    store = Store(places.DATABASE, read_only=True)
    try:
        return store.db.execute("SELECT * FROM ahead ORDER BY period,version").fetchall()
    finally:
        store.close()


def test_the_next_period_is_fixed_ahead_and_never_changes(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last = add_period(1)
    store = Store(places.DATABASE, read_only=True)
    target = store.awaited("T539")
    known = ahead(store, "T539")
    store.close()
    assert target and target.period > last and target.open
    assert known and (known.fixed, known.strategies, known.waiting) == (0, 3, 3)

    total = (len(ALLOWED) + 1) * 3 + 3
    assert run()[-1] == Progress(total, total, ())
    rows = fixed()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        (version, target.period, target.basis) for version in (1, 2, 3)
    ]
    assert {period for _, period, _, _ in contents()["result"]} == {*ALLOWED, last}  # 不當成結果
    assert run() == [Progress(0, 0, ())]
    assert fixed() == rows  # 連時間也不變

    assert main(["run", "--backfill"]) == 0
    line = f"下一期 T539 {target.period}（{target.date}）：3 / 3 個策略已事前固定\n"
    assert line in capsys.readouterr().out


def test_fixed_groups_become_the_result_of_that_period(home: Path) -> None:
    """下一期有結果之後：重算的組合和事前固定的相同，標成事前固定；其他仍是事後重算。"""
    first = add_period(1)
    run()
    (_, period, *_), *_ = fixed()
    add_period(2, period=period)
    assert run()[-1].problems == ()
    store = Store(places.DATABASE, read_only=True)
    strategy = detail(store, "T-0001")
    found = {row.period: row.origin for row in records(store, strategy, 10)}
    note = segments(store, strategy)[-1].note
    store.close()
    assert (found[period], found[first]) == ("事前固定", "事後重算")
    assert found[BOUNDS.selection_end] is None
    assert note.startswith("事前固定：完成 1 期，其中達標 ")
    assert "；事後重算：完成 3 期，其中達標 " in note


def test_groups_made_after_the_real_date_do_not_count(home: Path) -> None:
    """春節加開時，實際日期可能比預定的早。固定的時間要早於實際日期才算。"""
    add_period(1)
    run()
    (_, period, *_), *_ = fixed()
    add_period(-1, period=period)
    run()
    store = Store(places.DATABASE, read_only=True)
    assert records(store, detail(store, "T-0001"), 1)[0].origin == "事後重算"
    store.close()


def test_nothing_is_fixed_after_the_cutoff(home: Path) -> None:
    add_period(-10)
    assert run()[-1].problems == ()
    assert fixed() == []


def test_the_cutoff_passing_while_computing_is_reported(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_period(1)
    store = Store(places.DATABASE)
    pieces, _ = plan(store, "T539")
    history = History(store, "T539")
    computed = core.compute(history, pieces[0], {})
    assert computed.ahead
    target, results = computed.ahead
    late = computed._replace(ahead=(target._replace(date="2026-01-01"), results))
    _, problems = core._write(store, late)
    (guard,) = store.db.execute("SELECT max(max_wall) FROM clock_guard").fetchone()
    store.close()
    assert problems == [f"T539 第 {target.period} 期過了截止時間，沒有全部固定"]
    assert fixed() == []
    assert guard is not None  # 已記住看過截止後的時間，往回調也不能補固定


def test_a_correction_needs_new_groups_and_keeps_the_old_ones(home: Path) -> None:
    last = add_period(1)
    run()
    before = fixed()
    store = Store(places.DATABASE)
    store.correct_period("T539", last, date.today().isoformat(), pack_outcome("T539", range(5, 10)))
    store.close()
    run()
    after = fixed()
    assert len(after) == 6 and set(before) < set(after)
    assert len({row[2] for row in after}) == 2


def test_different_groups_for_the_same_data_are_reported(home: Path) -> None:
    """用同樣的資料，事後算出來的卻和事前固定的不同：要列出來，也不能算是事前固定。"""
    add_period(1)
    store = Store(places.DATABASE)
    target = store.awaited("T539")
    assert target
    wrong = [pack_outcome("T539", range(k + 1, k + 6)) for k in range(2)]
    store.add_ahead(1, target, State.COMPLETE, wrong)
    store.close()
    assert run()[-1].problems == ()
    add_period(2, period=target.period)
    message = f"T539 {NAMES[0]}：第 {target.period} 期重算的組合和事前固定的不同"
    assert run()[-1].problems == (message,)
    store = Store(places.DATABASE, read_only=True)
    assert records(store, detail(store, "T-0001"), 1)[0].origin == "事後重算"
    store.close()


def test_the_status_page_counts_the_next_period(home: Path) -> None:
    add_period(1)
    client = TestClient(create_app(home, places.DATABASE), base_url="http://127.0.0.1")
    before = client.get("/api/status").json()["categories"]
    assert [(item["ahead"], item["waiting"]) for item in before] == [(0, 0), (0, 0), (0, 3)]
    run()
    found = client.get("/api/status").json()["categories"][2]
    assert (found["missing"], found["ahead"], found["waiting"]) == (0, 3, 0)
    assert found["next_period"] == fixed()[0][1]


def test_an_older_database_gets_the_new_table_once(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run()
    before = contents()
    store = Store(places.DATABASE)
    for table in ("ahead", "clock_guard", "pending_conflict"):
        store.db.execute(f"DROP TABLE {table}")
    store.close()
    with pytest.raises(StoreError, match="結構和目前的程式不同"):
        Store(places.DATABASE)
    assert main(["run", "--backfill"]) == 0
    assert "已補上" in capsys.readouterr().out
    assert contents() == before
    assert main(["run", "--backfill"]) == 0
    assert "已補上" not in capsys.readouterr().out


def test_setting_the_clock_back_after_the_cutoff_fixes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_period(-2)  # 下一期的截止時間已經過了
    run()
    assert fixed() == []

    class Earlier(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return datetime.now(UTC) - timedelta(days=3)

    monkeypatch.setattr("msa.store.datetime", Earlier)
    finished = run()[-1]
    assert any("電腦時間早於資料庫已記錄的時間" in text for text in finished.problems)
    assert fixed() == []


# 卡住保護與失敗原因


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _record_pid(prefix: str) -> None:
    folder = os.environ.get("MSA_TEST_PID_DIR")
    if folder:
        target = Path(folder) / f"{prefix}-{os.getpid()}"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(str(os.getpid()), encoding="utf-8")
        os.replace(tmp, target)


def _stuck_worker_hook(piece: core.Piece) -> core.Computed:
    mode = os.environ.get("MSA_TEST_STUCK_MODE", "")
    target = os.environ.get("MSA_TEST_STUCK_TARGET", "")
    names = {member.name for member in piece.members}
    is_target = mode in ("all", "pause_all") or (target and target in names)
    if is_target:
        _record_pid("stuck")
        if mode == "ignore_term":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            while True:
                time.sleep(0.05)
        if mode in ("loop", "all"):
            while True:
                pass
        if mode in ("pause", "pause_all"):
            # 等父程序送 SIGSTOP；若還沒收到就繼續睡著。
            while True:
                time.sleep(0.05)
    if mode == "slow":
        if os.environ.get("MSA_TEST_SLOW_WARMUP") == "1" and not getattr(
            _stuck_worker_hook, "_warmed", False
        ):
            _stuck_worker_hook._warmed = True  # type: ignore[attr-defined]
        else:
            time.sleep(float(os.environ.get("MSA_TEST_SLOW_SECONDS", "0")))
    if mode == "fail" and target in names:
        results: dict[int, list[Any]] = {}
        failures: list[core.Failure] = []
        for member in piece.members:
            if member.name == target:
                results[member.version] = [(p, State.FAILED, ()) for p in piece.periods]
                failures.extend(
                    core.Failure(piece.category, member.code, p, "ValueError：測試失敗")
                    for p in piece.periods
                )
        return core.Computed(results, {v: [] for v in results}, [], None, tuple(failures))
    return core._compute_in_worker(piece)


def _setup_stuck_env(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mode: str,
    target: str = "",
    stall_seconds: float = 0.55,
    workers: int = 2,
    pieces_per_worker: int = 2,
) -> Path:
    pid_dir = home / "pids"
    pid_dir.mkdir(exist_ok=True)
    monkeypatch.setenv("MSA_TEST_PID_DIR", str(pid_dir))
    monkeypatch.setenv("MSA_TEST_STUCK_MODE", mode)
    monkeypatch.setenv("MSA_TEST_STUCK_TARGET", target)
    monkeypatch.setattr(core, "_compute_in_worker", _stuck_worker_hook)
    monkeypatch.setattr(core, "STALL_SECONDS", stall_seconds)
    monkeypatch.setattr(core, "_TERMINATE_GRACE", 0.05)
    monkeypatch.setattr(core, "WORKERS", workers)
    monkeypatch.setattr(core, "PIECES_PER_WORKER", pieces_per_worker)
    monkeypatch.setattr(core, "PERIODS_PER_PIECE", 100)
    return pid_dir


def _assert_pids_gone(pid_dir: Path) -> list[int]:
    pids = [int(p.read_text(encoding="utf-8")) for p in sorted(pid_dir.glob("stuck-*"))]
    assert pids
    for pid in pids:
        assert not _pid_alive(pid), f"計算程序 {pid} 沒有結束"
    return pids


def test_stuck_infinite_loop_is_skipped_and_others_finish(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_period(1)
    target = "t539_biglotto_dms_1bet"
    pid_dir = _setup_stuck_env(home, monkeypatch, mode="loop", target=target, stall_seconds=0.55)

    assert main(["run", "--backfill"]) == 1
    captured = capsys.readouterr()
    assert "還沒有完成，這次先跳過" in captured.err
    assert "T539 T-0003" in captured.err
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)

    store = Store(places.DATABASE, read_only=True)
    # 跳過的不能存成「失敗」；其他策略都算完並固定。
    (stuck_count,) = store.db.execute(
        "SELECT count(*) FROM result r JOIN version v ON v.id=r.version "
        "JOIN strategy s ON s.id=v.strategy WHERE s.name=?",
        (target,),
    ).fetchone()
    (other_count,) = store.db.execute(
        "SELECT count(*) FROM result r JOIN version v ON v.id=r.version "
        "JOIN strategy s ON s.id=v.strategy WHERE s.name<>?",
        (target,),
    ).fetchone()
    (fixed_count,) = store.db.execute("SELECT count(*) FROM ahead WHERE verified=1").fetchone()
    store.close()
    assert stuck_count == 0
    assert other_count == (len(ALLOWED) + 1) * 2
    assert fixed_count == 2

    # 拿掉卡住原因後再跑一次：缺期 0，原本結果不變。
    before = contents()
    monkeypatch.delenv("MSA_TEST_STUCK_MODE")
    monkeypatch.setattr(core, "STALL_SECONDS", 60.0)
    assert main(["run", "--backfill"]) == 0
    after = contents()
    store = Store(places.DATABASE, read_only=True)
    assert missing(store, "T539") == 0
    store.close()
    assert all(row in after["result"] for row in before["result"])


def test_sigterm_ignoring_worker_is_force_killed(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_dir = _setup_stuck_env(
        home, monkeypatch, mode="ignore_term", target="t539_biglotto_dms_1bet", stall_seconds=0.55
    )
    started = time.monotonic()
    finished = run()[-1]
    assert time.monotonic() - started < 5
    assert any("還沒有完成，這次先跳過" in p for p in finished.problems)
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)


def test_sigstop_paused_worker_is_force_killed(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pid_dir = _setup_stuck_env(
        home, monkeypatch, mode="pause", target="t539_biglotto_dms_1bet", stall_seconds=0.55
    )
    stop_sender = threading.Event()
    paused: set[int] = set()

    def pause_worker() -> None:
        while not stop_sender.is_set():
            for path in pid_dir.glob("stuck-*"):
                with contextlib.suppress(FileNotFoundError, ValueError):
                    pid = int(path.read_text(encoding="utf-8"))
                    if pid not in paused:
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(pid, signal.SIGSTOP)
                            paused.add(pid)
            time.sleep(0.02)

    sender = threading.Thread(target=pause_worker, daemon=True)
    sender.start()
    try:
        finished = run()[-1]
    finally:
        stop_sender.set()
        sender.join(timeout=2)
    assert paused
    assert any("還沒有完成，這次先跳過" in p for p in finished.problems)
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)


def test_three_consecutive_stalls_stop_backfill_and_update_still_backs_up(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pid_dir = _setup_stuck_env(
        home, monkeypatch, mode="all", stall_seconds=0.5, workers=1, pieces_per_worker=1
    )
    monkeypatch.setattr(core, "PERIODS_PER_PIECE", 10)
    backed_up = False

    def fake_backup() -> int:
        nonlocal backed_up
        backed_up = True
        return 0

    class DummyIntake:
        def update(self) -> Any:
            from msa.intake import Updated

            return Updated({"T539": 0}, (), {}, ())

    monkeypatch.setattr("msa.cli.Intake", DummyIntake)
    monkeypatch.setattr("msa.cli.make_backup", fake_backup)
    assert main(["run", "--update"]) == 1
    assert "計算卡住：連續 3 次" in capsys.readouterr().err
    assert backed_up is True
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)


def test_solo_retry_total_budget_skips_remaining_pieces(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 讓全部 4 份都在主階段同時卡住（workers=2, max_in_flight=4），進入單獨重試後觸發總上限。
    store = Store(places.DATABASE)
    store.add_periods("T539", [(PERIODS[-1] + 1, "2026-12-01", pack_outcome("T539", range(1, 6)))])
    store.close()
    pid_dir = _setup_stuck_env(
        home, monkeypatch, mode="all", stall_seconds=0.5, workers=2, pieces_per_worker=2
    )
    monkeypatch.setattr(core, "MAX_STALLS", 5)
    monkeypatch.setattr(core, "RETRY_BUDGET_FACTOR", 2)
    finished = run()[-1]
    assert any("單獨重試已達" in p and "這次先跳過" in p for p in finished.problems)
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)


def test_slow_normal_pieces_at_eighty_percent_are_not_misclassified(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 先用 1 份暖機讓子程序就緒，再連續 5 份每份花上限 80% 時間，不應被誤判成卡住。
    monkeypatch.setattr(core, "PERIODS_PER_PIECE", 10)
    monkeypatch.setattr(core, "WORKERS", 1)
    monkeypatch.setattr(core, "PIECES_PER_WORKER", 10)
    monkeypatch.setattr(core, "STALL_SECONDS", 0.5)
    monkeypatch.setenv("MSA_TEST_STUCK_MODE", "slow")
    monkeypatch.setenv("MSA_TEST_SLOW_WARMUP", "1")
    monkeypatch.setenv("MSA_TEST_SLOW_SECONDS", "0.4")
    monkeypatch.setattr(core, "_compute_in_worker", _stuck_worker_hook)
    store = Store(places.DATABASE)
    pieces, _ = plan(store, "T539")
    store.close()
    sample = pieces[:6]
    assert len(sample) == 6
    with places.working("backfill"):
        results = list(core._computed(sample, threading.Event()))
    assert len(results) == 6
    assert all(not r.problems for r in results)


def test_web_backfill_skips_stuck_strategy_and_keeps_serving(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_dir = _setup_stuck_env(
        home, monkeypatch, mode="loop", target="t539_biglotto_dms_1bet", stall_seconds=0.55
    )
    runner = Runner()
    app = create_app(home, places.DATABASE, runner=runner)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        headers = {"X-MSA": "1"}
        assert client.post("/api/backfill", headers=headers).status_code == 202
        deadline = time.monotonic() + 10
        while runner.running and time.monotonic() < deadline:
            time.sleep(0.05)
        assert client.get("/api/health").status_code == 200
        status = client.get("/api/status").json()["backfill"]
    assert status["running"] is False
    assert status["error"] is None
    assert any("還沒有完成，這次先跳過" in p for p in status["problems"])
    assert places.work_states() == {}
    _assert_pids_gone(pid_dir)


def test_failure_reasons_are_grouped_capped_and_do_not_change_exit_code(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = "t539_biglotto_dms_1bet"
    monkeypatch.setenv("MSA_TEST_STUCK_MODE", "fail")
    monkeypatch.setenv("MSA_TEST_STUCK_TARGET", target)
    monkeypatch.setattr(core, "_compute_in_worker", _stuck_worker_hook)
    monkeypatch.setattr(core, "PERIODS_PER_PIECE", 100)

    assert main(["run", "--backfill"]) == 0
    captured = capsys.readouterr()
    assert f"T539 T-0003：失敗 {len(ALLOWED)} 期（第 {ALLOWED[0]} 期起）：ValueError：測試失敗" in (
        captured.out
    )

    counts = {("B649", f"B-{i:04d}", "ValueError：err"): (2, 115000001) for i in range(25)}
    lines = core._format_failures(counts)
    assert len(lines) == 21
    assert lines[-1] == "另有 5 項"
