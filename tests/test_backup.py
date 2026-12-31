"""備份與還原：完整步驟、內容核對、中斷復原、損壞偵測、空間檢查與不覆蓋保護。"""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest

from msa import backfill as core
from msa import backup as mod
from msa import places
from msa.backup import (
    BackupError,
    backup,
    format_backup,
    format_restore,
    latest_backup,
    restore,
    verify_equal,
)
from msa.cli import main
from msa.groups import SHAPES, pack, pack_outcome
from msa.intake import Intake
from msa.periods import BOUNDARIES
from msa.places import PlaceError
from msa.store import SCHEMA, State, Store
from msa.strategies import find


class _Usage(NamedTuple):
    total: int
    used: int
    free: int


def _outcome(category: str, index: int) -> int:
    shape = SHAPES[category]
    numbers = [(index * 5 + k * 6) % shape.pool + 1 for k in range(shape.size)]
    second = next(x for x in range(1, 9) if x not in numbers) if category != "T539" else None
    return pack_outcome(category, numbers, second)


def _group(category: str, index: int) -> int:
    shape = SHAPES[category]
    numbers = [(index * 3 + k * 5) % shape.pool + 1 for k in range(shape.size)]
    second = next(x for x in range(1, 9) if x not in numbers) if category != "T539" else None
    return pack(category, numbers, second)


def _add_sample_period(store: Store, category: str, offset: int) -> tuple[int, str, int]:
    period = BOUNDARIES[category].selection_end - 2 + offset
    day = (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=offset)).date().isoformat()
    outcome = _outcome(category, offset + 1)
    store.add_periods(category, [(period, day, outcome)])
    return period, day, outcome


def _seed(path: Path) -> None:
    store = Store(path, create=True)
    for category in BOUNDARIES:
        for offset in range(3):
            _add_sample_period(store, category, offset)
    name = "t539_biglotto_smart_2bet"
    strategy = store.add_strategy("T539", name, find("T539", name).groups)
    version = store.add_version(strategy, "v1", "code", {})
    store.activate(version)
    first = BOUNDARIES["T539"].selection_end - 2
    g = [_group("T539", 1), _group("T539", 2)]
    store.add_results(version, [(first, State.COMPLETE, g)])
    store.add_scores(version, [(first, "T539-1", False, 100)])
    store.close()


def _snapshot(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        tables = [
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {table: db.execute(f'SELECT * FROM "{table}"').fetchall() for table in tables}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in {
        "ROOT": tmp_path,
        "MAIN": tmp_path,
        "DATABASE": tmp_path / "data" / "msa.db",
        "UPLOAD": tmp_path / "data" / "upload",
    }.items():
        monkeypatch.setattr(places, name, value)
    monkeypatch.setattr(mod, "EXTRA_SPACE", 0)
    places.DATABASE.parent.mkdir(parents=True)
    places.UPLOAD.mkdir(parents=True)
    _seed(places.DATABASE)
    return tmp_path


def test_backup_skip_rotate_and_restore_roundtrip(home: Path) -> None:
    t1 = datetime(2026, 12, 31, 14, 5, 12, tzinfo=UTC)  # 台灣時間 22:05:12
    t2 = datetime(2026, 12, 31, 14, 6, 0, tzinfo=UTC)
    t3 = datetime(2026, 12, 31, 14, 7, 30, tzinfo=UTC)

    first = backup(now=lambda: t1)
    assert not first.skipped
    assert first.path.name == "msa-20261231-220512.db.gz"
    assert "備份完成：" in format_backup(first)
    assert "已還原核對" in format_backup(first)
    assert not (home / "work" / "backup").exists()

    # 內容沒變時跳過，保留原本那份
    skipped = backup(now=lambda: t2)
    assert skipped.skipped
    assert skipped.path == first.path
    assert "略過備份" in format_backup(skipped)

    # 資料庫更新後重做備份，最後才刪掉前一份
    store = Store(places.DATABASE)
    _add_sample_period(store, "T539", 3)
    store.close()
    second = backup(now=lambda: t3)
    assert not second.skipped
    assert second.path.name == "msa-20261231-220730.db.gz"
    assert list(places.backup_folder().glob("msa-*.db.gz")) == [second.path]
    assert latest_backup() == second.path

    # 刪除正式資料庫後還原，內容與期數都完整
    expected = _snapshot(places.DATABASE)
    places.DATABASE.unlink()
    restored = restore()
    assert restored.destination == places.DATABASE
    assert "還原完成：" in format_restore(restored)
    assert not (home / "work" / "backup").exists()
    with closing(Store(places.DATABASE, read_only=True)) as check:
        assert check.db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    assert _snapshot(places.DATABASE) == expected


def test_interrupted_backup_keeps_previous_and_next_run_recovers(home: Path) -> None:
    t1 = datetime(2026, 12, 31, 14, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 31, 14, 1, 0, tzinfo=UTC)
    previous = backup(now=lambda: t1)
    previous_bytes = previous.path.read_bytes()

    work = home / "work" / "backup"
    work.mkdir(parents=True)
    script = (
        "import fcntl,sys;from pathlib import Path;"
        "d=Path(sys.argv[1]);"
        "f=open(d/'lock','w');fcntl.flock(f,fcntl.LOCK_EX);"
        "(d/'copy.db').write_bytes(b'partial');"
        "(d/'archive.db.gz').write_bytes(b'partial-gz');"
        "print('ready',flush=True);sys.stdin.read()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", script, str(work)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        assert proc.stdout and proc.stdout.readline() == b"ready\n"
        proc.kill()
        proc.wait()

    # 前一份備份完好無損
    assert previous.path.read_bytes() == previous_bytes

    # 下一次備份可以清掉殘留並正常完成
    store = Store(places.DATABASE)
    _add_sample_period(store, "B649", 3)
    store.close()
    recovered = backup(now=lambda: t2)
    assert not recovered.skipped
    assert not work.exists()
    assert list(places.backup_folder().glob("msa-*.db.gz")) == [recovered.path]


def test_corrupted_source_fails_and_keeps_previous(home: Path) -> None:
    previous = backup(now=lambda: datetime(2026, 12, 31, 14, 0, 0, tzinfo=UTC))
    previous_bytes = previous.path.read_bytes()

    # 來源完全不是 SQLite
    places.DATABASE.write_bytes(b"not a sqlite database")
    with pytest.raises(BackupError):
        backup(now=lambda: datetime(2026, 12, 31, 14, 1, 0, tzinfo=UTC))
    assert previous.path.read_bytes() == previous_bytes

    # 來源是損壞資料頁的 SQLite 檔
    bad_db = home / "corrupt.db"
    _seed(bad_db)
    data = bytearray(bad_db.read_bytes())
    assert len(data) > 4096 * 2
    for offset in range(4096 * 2, len(data), 16):
        data[offset] ^= 0xFF
    bad_db.write_bytes(data)
    with pytest.raises(BackupError):
        backup(
            source=bad_db,
            now=lambda: datetime(2026, 12, 31, 14, 2, 0, tzinfo=UTC),
        )
    assert previous.path.read_bytes() == previous_bytes


@pytest.mark.parametrize("where", ["header", "middle", "tail"])
def test_corrupted_archive_byte_is_rejected_on_restore(home: Path, where: str) -> None:
    created = backup()
    raw = bytearray(created.path.read_bytes())
    index = {"header": 2, "middle": len(raw) // 2, "tail": len(raw) - 2}[where]
    raw[index] ^= 0x01
    created.path.write_bytes(raw)
    places.DATABASE.unlink()

    with pytest.raises(BackupError):
        restore()
    assert not places.DATABASE.exists()


def test_insufficient_space_refuses_before_starting(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = backup()
    monkeypatch.setattr(shutil, "disk_usage", lambda _: _Usage(1000, 999, 1))

    with pytest.raises(BackupError, match="還需要"):
        backup()
    assert created.path.exists()

    places.DATABASE.unlink()
    with pytest.raises(BackupError, match="還需要"):
        restore()
    assert not places.DATABASE.exists()


def test_concurrent_backup_and_restore_are_refused(home: Path) -> None:
    created = backup()
    work = home / "work" / "backup"
    work.mkdir(parents=True)
    hold = (
        "import fcntl,sys;f=open(sys.argv[1],'w');fcntl.flock(f,fcntl.LOCK_EX);"
        "print('ready',flush=True);sys.stdin.read()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", hold, str(work / "lock")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as other:
        assert other.stdout and other.stdout.readline() == b"ready\n"
        with pytest.raises(PlaceError, match="已經有一份"):
            backup()
        target = home / "other.db"
        with pytest.raises(PlaceError, match="已經有一份"):
            restore(source=created.path, destination=target)
        other.kill()
        other.wait()


def test_restore_refuses_existing_database(home: Path) -> None:
    backup()
    before = places.DATABASE.read_bytes()
    with pytest.raises(PlaceError, match="不會覆蓋"):
        restore()
    assert places.DATABASE.read_bytes() == before


def test_restore_refuses_a_journal_left_by_a_crash(home: Path) -> None:
    """備份後又更新過，更新途中當掉，只刪掉 msa.db。留下的日誌檔會弄壞還原好的資料庫。"""
    script = (
        "import os,sqlite3,sys;"
        "db=sqlite3.connect(sys.argv[1],isolation_level=None);"
        "db.execute('PRAGMA cache_size=5');db.execute('BEGIN');"
        "db.executemany(\"INSERT INTO strategy(category,name,groups,code) VALUES('B649',?,5,?)\","
        "[(f'{sys.argv[2]}-{n}',f'{sys.argv[2]}{n}') for n in range(int(sys.argv[3]))]);"
        "db.execute('COMMIT') if sys.argv[4]=='done' else os._exit(1)"
    )

    def write(name: str, count: int, end: str) -> None:
        command = [sys.executable, "-c", script, str(places.DATABASE), name, str(count), end]
        subprocess.run(command, check=end == "done")

    write("a", 2000, "done")
    backup()
    expected = _snapshot(places.DATABASE)
    write("b", 4000, "done")
    write("c", 9000, "crash")
    journal = places.DATABASE.with_name("msa.db-journal")
    assert journal.stat().st_size > 0
    places.DATABASE.unlink()

    with pytest.raises(PlaceError, match="msa.db-journal"):
        restore()
    assert not places.DATABASE.exists()
    assert journal.exists()  # 只說明，不替使用者刪

    journal.rename(home / "moved")
    restore()
    assert _snapshot(places.DATABASE) == expected


def test_cli_update_keeps_periods_when_backup_fails(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(core, "NEEDED_BYTES", 0)
    monkeypatch.setattr(core, "ADDED", dict.fromkeys(BOUNDARIES, ()))
    monkeypatch.setattr(core, "WORKERS", 1)

    next_period = BOUNDARIES["T539"].selection_end + 1
    next_day = "2026-01-10"
    shape = SHAPES["T539"]
    numbers = [(5 + k * 6) % shape.pool + 1 for k in range(shape.size)]

    def fake_download(url: str) -> bytes:
        category, key = {
            "Lotto649Result": ("B649", "lotto649Res"),
            "SuperLotto638Result": ("P638", "superLotto638Res"),
            "Daily539Result": ("T539", "daily539Res"),
        }[url.split("/")[-1].partition("?")[0]]
        listed = (
            [
                {
                    "period": next_period,
                    "lotteryDate": f"{next_day}T00:00:00",
                    "drawNumberSize": numbers,
                }
            ]
            if category == "T539"
            else []
        )
        return json.dumps({"rtCode": 0, "content": {key: listed}}).encode()

    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(fake_download))
    monkeypatch.setattr(shutil, "disk_usage", lambda _: _Usage(1000, 999, 1))

    assert main(["run", "--update"]) == 1
    err = capsys.readouterr().err
    assert re.search(r"備份失敗.*還需要", err)

    with closing(Store(places.DATABASE, read_only=True)) as store:
        periods = [
            p
            for (p,) in store.db.execute(
                "SELECT period FROM period WHERE category='T539' ORDER BY period"
            )
        ]
    assert next_period in periods


def test_content_difference_is_detected(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    previous = backup(now=lambda: datetime(2026, 12, 31, 14, 0, 0, tzinfo=UTC))
    previous_bytes = previous.path.read_bytes()

    altered = home / "altered.db"
    shutil.copy2(places.DATABASE, altered)
    with closing(sqlite3.connect(altered)) as db:
        db.execute("DROP TRIGGER period_fixed")
        first = BOUNDARIES["T539"].selection_end - 2
        row = db.execute(
            "SELECT outcome FROM period WHERE category='T539' AND period=?", (first,)
        ).fetchone()
        new_outcome = _outcome("T539", 99)
        assert new_outcome != row[0]
        db.execute(
            "UPDATE period SET outcome=? WHERE category='T539' AND period=?",
            (new_outcome, first),
        )
        db.execute(SCHEMA["period_fixed"])
        db.commit()
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]

    with pytest.raises(BackupError, match="內容與複本不同"):
        verify_equal(places.DATABASE, altered)

    # 讓備份流程解壓縮出內容被改掉的資料庫，必須失敗且保留前一份
    store = Store(places.DATABASE)
    _add_sample_period(store, "P638", 3)
    store.close()
    shutil.copy2(places.DATABASE, altered)
    with closing(sqlite3.connect(altered)) as db:
        db.execute("DROP TRIGGER period_fixed")
        first = BOUNDARIES["T539"].selection_end - 2
        db.execute(
            "UPDATE period SET outcome=? WHERE category='T539' AND period=?",
            (_outcome("T539", 99), first),
        )
        db.execute(SCHEMA["period_fixed"])
        db.commit()

    def fake_decompress(source: Path, destination: Path) -> str:
        shutil.copy2(altered, destination)
        return "ignored"

    monkeypatch.setattr(mod, "_decompress", fake_decompress)
    with pytest.raises(BackupError, match="內容與複本不同"):
        backup(now=lambda: datetime(2026, 12, 31, 14, 5, 0, tzinfo=UTC))
    assert previous.path.read_bytes() == previous_bytes


def test_cli_restore_recovers_full_database(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    backup()
    expected = _snapshot(places.DATABASE)
    places.DATABASE.unlink()
    assert main(["run", "--restore"]) == 0
    assert "還原完成：" in capsys.readouterr().out
    assert _snapshot(places.DATABASE) == expected
