"""補算：只算缺的、可以中斷、不碰保留期與空窗期，程式改變了就不寫。"""

import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from msa import backfill as core
from msa import places
from msa.api import create_app
from msa.backfill import BackfillError, History, Progress, Runner, backfill, missing, plan
from msa.cli import main
from msa.groups import pack_outcome
from msa.periods import BOUNDARIES
from msa.store import State, Store
from msa.strategies import find, pick_all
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
    store.add_periods("T539", [(PERIODS[-1] + 1, "2027-01-01", pack_outcome("T539", range(1, 6)))])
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
