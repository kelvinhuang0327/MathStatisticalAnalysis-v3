import contextlib
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from legacy_sample import build
from msa import places
from msa.cli import main
from msa.legacy import baseline, migrate
from msa.legacy.baseline import BaselineError
from msa.store import SCHEMA, Store


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """假的舊正式庫，以及一個獨立的專案資料夾。"""
    home = tmp_path / "project"
    home.mkdir()
    monkeypatch.setattr(places, "ROOT", home)
    monkeypatch.setattr(places, "MAIN", home)
    monkeypatch.setattr(places, "DATABASE", home / "data" / "msa.db")
    monkeypatch.setattr(baseline, "check", lambda path, full=False: None)
    monkeypatch.setattr(migrate, "NEEDED_BYTES", 0)
    before = signal.getsignal(signal.SIGINT)
    yield build(tmp_path / "legacy")
    signal.signal(signal.SIGINT, before)


def run(source: Path) -> int:
    return main(["run", "--convert", str(source)])


def test_the_database_appears_only_after_every_check(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(source) == 0
    assert "3 個策略版本" in capsys.readouterr().out
    store = Store(places.DATABASE)
    assert store.db.execute("SELECT count(*) FROM version").fetchone() == (3,)
    assert sorted(p.name for p in places.MAIN.rglob("*")) == ["data", "msa.db", "work"]


def test_an_existing_database_is_never_replaced(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(source) == 0
    before = places.DATABASE.read_bytes()
    assert run(source) == 1
    assert "不會重轉或覆蓋" in capsys.readouterr().err
    assert places.DATABASE.read_bytes() == before


@pytest.mark.parametrize("full_checks_passed", [0, 1])
def test_a_changed_old_database_stops_everything(
    source: Path, monkeypatch: pytest.MonkeyPatch, full_checks_passed: int
) -> None:
    """開始前、或轉換期間變動，都不能啟用新資料庫。"""
    seen: list[Any] = []

    def check(path: Path, *, full: bool = False) -> None:
        seen.append(full)
        if len(seen) > full_checks_passed:
            raise BaselineError("舊正式庫和基準不同")

    monkeypatch.setattr(baseline, "check", check)
    assert run(source) == 1
    assert seen == [True] * (full_checks_passed + 1)
    assert not places.DATABASE.exists()


def test_a_difference_keeps_the_database_out(
    source: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    original = migrate.convert

    def convert_and_damage(path: Path, store: Store, **options: Any) -> int:
        done = original(path, store, **options)
        store.db.execute("DROP TRIGGER result_kept")
        store.db.execute("DELETE FROM score WHERE version=1 AND period=115000011")
        store.db.execute("DELETE FROM result WHERE version=1 AND period=115000011")
        store.db.execute(SCHEMA["result_kept"])  # 結構還原，只留下內容的差異
        return done

    monkeypatch.setattr(migrate, "convert", convert_and_damage)
    assert run(source) == 1
    output = capsys.readouterr()
    assert "少了期數" in output.out
    assert "沒有啟用新資料庫" in output.err
    assert not places.DATABASE.exists()


def test_stopping_halfway_continues_next_time(
    source: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def stop(*args: Any, **options: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(migrate, "_compare_all", stop)
        assert run(source) == 130
    assert "會接續" in capsys.readouterr().err
    draft = places.MAIN / "work" / "convert" / "msa.db"
    assert draft.stat().st_size > 0 and not places.DATABASE.exists()
    assert run(source) == 0


def test_an_empty_file_left_by_an_interruption_is_not_a_problem(source: Path) -> None:
    draft = places.MAIN / "work" / "convert" / "msa.db"
    draft.parent.mkdir(parents=True)
    draft.touch()
    assert run(source) == 0


def test_missing_source_and_low_space_are_explained(
    source: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(source / "nothing") == 1
    assert "找不到舊正式庫" in capsys.readouterr().err
    monkeypatch.setattr(migrate, "NEEDED_BYTES", 10**18)
    assert run(source) == 1
    assert "請先騰出空間" in capsys.readouterr().err


def test_a_draft_that_fails_its_check_is_not_used(
    source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(store: Store) -> None:
        raise migrate.MigrationError("沒有通過檢查")

    monkeypatch.setattr(migrate, "_check_draft", refuse)
    assert run(source) == 1
    assert not places.DATABASE.exists()


def test_periods_outside_the_selection_phase_are_refused(source: Path) -> None:
    assert run(source) == 0
    store = Store(places.DATABASE)
    migrate._check_draft(store)
    (outcome,) = store.db.execute("SELECT outcome FROM period WHERE category='B649'").fetchone()
    store.add_periods("B649", [(115000012, "2026-02-10", outcome)])
    with pytest.raises(migrate.MigrationError, match="挑選期以外的期次 1"):
        migrate._check_draft(store)


def test_ctrl_c_stops_quickly_and_quietly(tmp_path: Path) -> None:
    """真的開一個程序送出兩次停止訊號，和在終端機按 Ctrl+C 時相同。"""
    script = tmp_path / "slow.py"
    script.write_text(
        "import sys,time\n"
        "from pathlib import Path\n"
        "from msa import cli\n"
        "from msa.legacy import convert\n"
        "def slow(key):\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(60)\n"
        "def migrate(source):\n"
        "    convert._start_worker = print_nothing\n"
        "    convert._prepare_in_worker = slow\n"
        "    next(convert._prepare_all(source, list(range(20)), {}, 2))\n"
        "def print_nothing(*_):\n"
        "    import signal\n"
        "    signal.signal(signal.SIGINT, signal.SIG_DFL)\n"
        "if __name__ == '__main__':\n"
        "    cli.migrate = migrate\n"
        "    sys.exit(cli.convert(Path('x')))\n",
        encoding="utf-8",
    )
    with subprocess.Popen(
        [sys.executable, str(script)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    ) as process:  # fmt: skip
        assert process.stdout
        for _ in range(2):  # 兩個計算程序都開始工作了才停止；固定等幾秒，電腦忙時會不夠
            assert process.stdout.readline() == "ready\n"
        started = time.monotonic()
        os.killpg(process.pid, signal.SIGINT)
        time.sleep(0.02)
        with contextlib.suppress(ProcessLookupError, PermissionError):  # 可能已經結束
            os.killpg(process.pid, signal.SIGINT)
        _, errors = process.communicate(timeout=20)
    assert errors == "已停止。重新執行同一個指令會接續。\n"
    assert process.returncode == 130
    assert time.monotonic() - started < 10
