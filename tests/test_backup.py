"""備份與還原：完整步驟、內容核對、中斷復原、損壞偵測、空間檢查與不覆蓋保護。"""

import json
import os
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
from msa.cli import main, make_backup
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


def _fake_rclone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    binary_dir = tmp_path / "fake-bin"
    binary_dir.mkdir()
    binary = binary_dir / "rclone"
    script = f"""#!{sys.executable}
import os
import shutil
import sys
import time

mode = os.environ.get("FAKE_RCLONE_MODE", "ok")
cmd, *rest = sys.argv[1:]
values = {{"--include": None, "--tpslimit": None, "--retries": None}}
flags, paths = set(), []
while rest:
    item = rest.pop(0)
    if item in values:
        values[item] = rest.pop(0)
    elif item.startswith("--"):
        flags.add(item)
    else:
        paths.append(item)


def fail(code, text):
    # 真的 rclone 會在錯誤裡寫出目的地，所以這裡也寫。
    print("ERROR :", paths[-1], text, file=sys.stderr)
    sys.exit(code)


if mode == "timeout":
    time.sleep(30)
if mode == cmd:
    fail(1, os.environ.get("FAKE_RCLONE_ERROR", "something new"))
if cmd == "copyto":  # 單檔複製不理會 --immutable，直接蓋掉
    shutil.copyfile(*paths)
elif cmd == "copy":
    name = values["--include"]
    src, dst = (os.path.join(folder, name) for folder in paths)
    os.makedirs(paths[1], exist_ok=True)
    if not os.path.exists(dst):
        shutil.copyfile(src, dst)
    elif "--size-only" not in flags:
        fail(6, "Timestamp mismatch between immutable objects: immutable file modified")
    elif os.path.getsize(src) != os.path.getsize(dst):
        if "--immutable" in flags:
            fail(6, "Source and destination exist but do not match: immutable file modified")
        shutil.copyfile(src, dst)
elif cmd == "check":
    src, dst = (open(os.path.join(folder, values["--include"]), "rb").read() for folder in paths)
    if len(src) != len(dst) or ("--download" in flags and src != dst):
        fail(1, "contents differ")
elif cmd == "lsf":
    if not os.path.isdir(paths[0]):
        fail(3, "error listing: directory not found")
    print("\\n".join(sorted(os.listdir(paths[0]))))
elif cmd == "deletefile":
    os.unlink(paths[0])
else:
    sys.exit(2)
"""
    binary.write_text(script, encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary_dir))
    monkeypatch.setenv("MSA_BACKUP_COPY", str(tmp_path / "copy-target"))
    return binary


def _seed_remote_backup(folder: Path, name: str = "msa-20261230-010203.db.gz") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"previous backup")
    return path


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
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
    places.DATABASE.write_bytes(places.DATABASE.read_bytes() + b"changed-after-backup")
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


def test_remote_copy_disabled_does_not_require_rclone(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
    monkeypatch.setattr(mod.shutil, "which", lambda _: None)
    assert backup().path.is_file()


def test_remote_copy_missing_rclone_keeps_local_and_remote_backup(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    previous = _seed_remote_backup(tmp_path / "copy-target")
    monkeypatch.setenv("MSA_BACKUP_COPY", str(previous.parent))
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    assert make_backup() == 1
    assert "找不到 rclone" in capsys.readouterr().err
    assert latest_backup() is not None
    assert previous.read_bytes() == b"previous backup"


@pytest.mark.parametrize(
    ("mode", "error", "reason"),
    [
        (
            "copy",
            "dial tcp: lookup example.invalid: no such host",
            "複製到目的地時出錯：網路連不上",
        ),
        ("copy", "tls: failed to verify certificate: x509: unknown authority", "攔截加密連線"),
        ("copy", "couldn't fetch token: invalid_grant", "登入已失效"),
        ("copy", "The user's Drive storage quota has been exceeded.", "空間或配額不足"),
        ("copy", "open: permission denied", "沒有權限"),
        ("copy", "didn't find section in config file", "找不到這個目的地的 rclone 設定"),
        ("copy", "something new", "原因不明（rclone 結束代碼 1）"),
        ("check", "contents differ", "核對目的地的內容時出錯：內容和本機備份不同"),
    ],
)
def test_remote_failure_says_the_local_backup_is_done_and_why(
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    error: str,
    reason: str,
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    remote = tmp_path / "copy-target"
    old = [_seed_remote_backup(remote, f"msa-2026122{day}-010203.db.gz") for day in range(4)]
    monkeypatch.setenv("FAKE_RCLONE_MODE", mode)
    monkeypatch.setenv("FAKE_RCLONE_ERROR", error)
    assert make_backup() == 1
    shown = capsys.readouterr()
    assert "備份完成：" in shown.out and "已另存" not in shown.out
    assert shown.err.startswith("另存失敗：") and reason in shown.err
    assert shown.err.endswith("本機備份已完成，不受影響。\n")
    assert str(remote) not in shown.err and error not in shown.err
    assert latest_backup() is not None
    assert all(path.read_bytes() == b"previous backup" for path in old)


def test_remote_cleanup_failure_says_the_new_copy_is_saved(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    remote = tmp_path / "copy-target"
    old = [_seed_remote_backup(remote, f"msa-2026122{day}-010203.db.gz") for day in range(3)]
    monkeypatch.setenv("FAKE_RCLONE_MODE", "deletefile")
    assert make_backup() == 1
    shown = capsys.readouterr()
    local = latest_backup()
    assert local is not None and (remote / local.name).read_bytes() == local.read_bytes()
    assert "已另存一份並核對內容。" in shown.out
    assert "清理舊的另存備份失敗：刪除舊備份時出錯" in shown.err and "新的一份已存好" in shown.err
    assert "另存失敗" not in shown.err
    assert all(path.exists() for path in old)


def test_remote_timeout_stops_rclone_and_keeps_backups(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    previous = _seed_remote_backup(tmp_path / "copy-target")
    monkeypatch.setenv("FAKE_RCLONE_MODE", "timeout")
    monkeypatch.setattr(mod, "RCLONE_TIMEOUT", 0.3)
    real_popen = subprocess.Popen
    started: list[subprocess.Popen[str]] = []

    def remember(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        started.append(real_popen(*args, **kwargs))  # type: ignore[call-overload]
        return started[-1]

    monkeypatch.setattr(mod.subprocess, "Popen", remember)
    assert make_backup() == 1
    assert "超過 10 分鐘。本機備份已完成" in capsys.readouterr().err
    assert started and started[0].poll() is not None
    assert latest_backup() is not None
    assert previous.read_bytes() == b"previous backup"


def test_remote_interrupt_stops_rclone_and_keeps_backups(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    previous = _seed_remote_backup(tmp_path / "copy-target")
    real_popen = subprocess.Popen
    started: list[subprocess.Popen[str]] = []

    class Interrupted:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self.child = real_popen(*args, **kwargs)  # type: ignore[arg-type]
            started.append(self.child)

        @property
        def pid(self) -> int:
            return self.child.pid

        @property
        def returncode(self) -> int | None:
            return self.child.returncode

        def poll(self) -> int | None:
            return self.child.poll()

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            raise KeyboardInterrupt

        def wait(self, timeout: float | None = None) -> int:
            return self.child.wait(timeout=timeout)

    monkeypatch.setattr(mod.subprocess, "Popen", Interrupted)
    assert make_backup() == 1
    assert "另存失敗：已由使用者停止。本機備份已完成" in capsys.readouterr().err
    assert started and started[0].poll() is not None
    assert latest_backup() is not None
    assert previous.read_bytes() == b"previous backup"


def test_interrupt_between_rclone_calls_still_reports_the_local_backup(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)

    def stopped(*_: object) -> list[str]:
        raise KeyboardInterrupt

    monkeypatch.setattr(mod, "_remote_backups", stopped)
    assert make_backup() == 1
    shown = capsys.readouterr()
    assert "備份完成：" in shown.out and "已另存一份並核對內容。" in shown.out
    assert "已由使用者停止。新的一份已存好。" in shown.err


@pytest.mark.parametrize("same_size", [False, True])
def test_remote_same_name_different_contents_is_never_replaced(
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    same_size: bool,
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    _check_same_name_is_never_replaced(tmp_path / "copy-target", monkeypatch, capsys, same_size)


def _check_same_name_is_never_replaced(
    remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    same_size: bool,
) -> None:
    with monkeypatch.context() as patch:
        patch.delenv("MSA_BACKUP_COPY")
        local = backup().path
    remote.mkdir(exist_ok=True)
    other = b"x" * local.stat().st_size if same_size else b"different content"
    conflict = remote / local.name
    conflict.write_bytes(other)
    assert make_backup() == 1
    reason = "內容和本機備份不同" if same_size else "已有同名但內容不同的備份，沒有覆蓋"
    assert reason in capsys.readouterr().err
    assert conflict.read_bytes() == other
    assert latest_backup() == local


def test_remote_same_file_skips_and_is_checked(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    first = backup(now=lambda: datetime(2026, 12, 31, 14, 5, 12, tzinfo=UTC))
    second = backup(now=lambda: datetime(2026, 12, 31, 14, 6, 12, tzinfo=UTC))
    assert second.skipped and second.path == first.path
    assert first.copied and second.copied and second.copy_error is None
    assert (tmp_path / "copy-target" / first.path.name).read_bytes() == first.path.read_bytes()
    assert make_backup() == 0
    assert "已另存一份並核對內容。" in capsys.readouterr().out


def test_remote_retains_three_matching_backups_and_preserves_other_files(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    remote = tmp_path / "copy-target"
    old = [_seed_remote_backup(remote, f"msa-202612{day}-010203.db.gz") for day in (29, 30, 31)]
    unrelated = [remote / name for name in ("keep-me.txt", "msa-old.db.gz")]
    for path in unrelated:
        path.write_text("untouched", encoding="utf-8")
    backup(now=lambda: datetime(2026, 12, 31, 14, 5, 12, tzinfo=UTC))
    assert not old[0].exists()
    assert all(path.exists() for path in old[1:])
    assert all(path.read_text(encoding="utf-8") == "untouched" for path in unrelated)
    assert len(list(remote.glob("msa-????????-??????.db.gz"))) == 3


def test_the_copy_just_saved_is_never_removed(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    remote = tmp_path / "copy-target"
    newer = [_seed_remote_backup(remote, f"msa-2027010{day}-010203.db.gz") for day in (1, 2, 3)]
    oldest = _seed_remote_backup(remote, "msa-20261201-010203.db.gz")
    saved = backup(now=lambda: datetime(2026, 12, 31, 14, 5, 12, tzinfo=UTC))
    assert saved.copied and saved.copy_error is None
    assert (remote / saved.path.name).read_bytes() == saved.path.read_bytes()
    assert all(path.exists() for path in newer)
    assert not oldest.exists()


def test_restore_downloads_latest_remote_backup_and_matches_all_tables(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    _check_restore_from_remote()


def _check_restore_from_remote() -> None:
    created = backup()
    assert created.copied
    expected = _snapshot(places.DATABASE)
    places.DATABASE.unlink()
    created.path.unlink()
    restored = restore()
    assert restored.source.name == created.path.name
    assert _snapshot(places.DATABASE) == expected


def test_restore_failure_explains_without_the_destination(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_rclone(tmp_path, monkeypatch)
    places.DATABASE.unlink()
    assert main(["run", "--restore"]) == 1
    shown = capsys.readouterr().err
    assert "讀取目的地的清單時出錯：找不到目的地的資料夾。" in shown
    assert str(tmp_path / "copy-target") not in shown
    assert not places.DATABASE.exists()


# 假的 rclone 只會照我們以為的方式運作。有安裝真的 rclone 時，用本機資料夾再驗一次。
@pytest.fixture
def real_rclone(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if shutil.which("rclone") is None:
        pytest.skip("沒有安裝 rclone")
    for name in [name for name in os.environ if name.startswith("RCLONE_")]:
        monkeypatch.delenv(name)
    empty = tmp_path / "rclone.conf"  # 不讀使用者的設定，也就連不到任何雲端
    empty.touch()
    monkeypatch.setenv("RCLONE_CONFIG", str(empty))
    remote = tmp_path / "copy-target"
    monkeypatch.setenv("MSA_BACKUP_COPY", str(remote))
    return remote


@pytest.mark.parametrize("same_size", [False, True])
def test_real_rclone_never_replaces_the_same_name(
    real_rclone: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    same_size: bool,
) -> None:
    _check_same_name_is_never_replaced(real_rclone, monkeypatch, capsys, same_size)


def test_real_rclone_skips_the_same_contents_with_another_time(real_rclone: Path) -> None:
    first = backup()
    saved = real_rclone / first.path.name
    os.utime(saved, (1_700_000_000, 1_700_000_000))
    assert first.copied and backup().copied
    assert saved.stat().st_mtime == 1_700_000_000


def test_real_rclone_keeps_three_and_restores(real_rclone: Path) -> None:
    old = [_seed_remote_backup(real_rclone, f"msa-2026120{n}-010203.db.gz") for n in range(1, 4)]
    unrelated = _seed_remote_backup(real_rclone, "keep-me.txt")
    _check_restore_from_remote()
    assert [path.exists() for path in old] == [False, True, True]
    assert unrelated.exists()


def test_real_rclone_finds_damage_in_an_encrypted_destination(
    real_rclone: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hidden = subprocess.run(
        ["rclone", "obscure", "only-for-this-test"], capture_output=True, text=True, check=True
    ).stdout.strip()
    options = f'remote="{real_rclone}",filename_encryption=off,password={hidden}'
    monkeypatch.setenv("MSA_BACKUP_COPY", f":crypt,{options}:")
    assert make_backup() == 0
    (encrypted,) = real_rclone.iterdir()
    before = encrypted.stat()
    content = bytearray(encrypted.read_bytes())
    content[len(content) // 2] ^= 0xFF
    encrypted.write_bytes(content)
    os.utime(encrypted, ns=(before.st_atime_ns, before.st_mtime_ns))
    capsys.readouterr()
    assert make_backup() == 1
    assert "內容已損壞，或加密密碼不對" in capsys.readouterr().err


# F1, F4, F5 回歸測試


def test_clock_rollback_and_crash_still_selects_newest_backup(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import select
    import signal

    original = backup(now=lambda: datetime(2026, 12, 31, 14, 0, 0, tzinfo=UTC))
    future = places.backup_folder() / "msa-20261231-235959.db.gz"
    original.path.rename(future)
    store = Store(places.DATABASE)
    store.add_strategy("T539", "after-old-backup", 1)
    store.close()
    expected = _snapshot(places.DATABASE)

    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_fd)
            original_unlink = Path.unlink

            def hold(path: Path, *args: object, **kwargs: object) -> None:
                if path == future:
                    os.write(write_fd, b"G")
                    os.read(write_fd, 1)
                original_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

            Path.unlink = hold  # type: ignore[method-assign]
            backup(now=lambda: datetime(2026, 12, 30, 15, 0, 0, tzinfo=UTC))
        finally:
            os._exit(0)
    os.close(write_fd)
    try:
        ready, _, _ = select.select([read_fd], [], [], 30)
        assert ready and os.read(read_fd, 1) == b"G"
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    finally:
        os.close(read_fd)

    chosen = latest_backup()
    assert chosen is not None and chosen != future
    assert re.fullmatch(r"msa-\d{8}-\d{6}\.db\.gz", chosen.name)
    target = home / "restored.db"
    work = home / "restore-check"
    work.mkdir()
    restore(source=places.backup_folder(), destination=target, work=work)
    assert _snapshot(target) == expected


def test_new_backup_with_earlier_name_beats_legacy_backup_without_generation(home: Path) -> None:
    import gzip

    legacy = places.backup_folder() / "msa-20261231-235959.db.gz"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(legacy, "wb") as stream:
        stream.write(b"legacy")

    created = backup(now=lambda: datetime(2026, 12, 30, 15, 0, 0, tzinfo=UTC))
    assert created.path.name == "msa-20261230-230000.db.gz"
    assert latest_backup() == created.path


def test_corrupt_generation_header_fails_closed_instead_of_selecting_older_backup(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip

    from msa.backup import BackupError

    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
    created = backup(now=lambda: datetime(2026, 12, 31, 14, 0, 0, tzinfo=UTC))
    legacy = places.backup_folder() / "msa-20261230-230000.db.gz"
    with gzip.open(legacy, "wb") as stream:
        stream.write(b"legacy")
    content = bytearray(created.path.read_bytes())
    assert content[3] & 0x04
    content[10:12] = b"\xff\xff"
    created.path.write_bytes(content)

    with pytest.raises(BackupError, match="世代標記不完整"):
        latest_backup()


def test_cross_device_restore_sigkill_leaves_no_database_and_retry_matches_source(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import signal
    import subprocess
    import sys
    import time

    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
    created = backup()
    expected = _snapshot(places.DATABASE)
    archive = created.path
    target = places.DATABASE
    target.unlink()
    work = home / "restore-work"
    work.mkdir()
    marker = home / "copy-ready"
    script = """
import errno, sys
from pathlib import Path
import shutil
from msa import places
from msa.backup import restore
root, archive, target, work, marker = map(Path, sys.argv[1:])
places.ROOT = root
places.MAIN = root
places.DATABASE = target
places.UPLOAD = root / 'data' / 'upload'
def cross(self, destination):
    raise OSError(errno.EXDEV, 'cross device')
Path.hardlink_to = cross
def partial(source, destination, *args, **kwargs):
    data = source.read(100)
    destination.write(data)
    destination.flush()
    import os
    os.fsync(destination.fileno())
    marker.write_text('ready')
    sys.stdin.buffer.read(1)
shutil.copyfileobj = partial
restore(source=archive, destination=target, work=work)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            str(home),
            str(archive),
            str(target),
            str(work),
            str(marker),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                break
            time.sleep(0.02)
        assert marker.exists()
        os.kill(process.pid, signal.SIGKILL)
        process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
    assert not target.exists()
    assert list(target.parent.glob(f".{target.name}.*.tmp"))

    result = restore(source=archive, destination=target, work=work)
    assert result.sha256 is not None
    assert _snapshot(target) == expected
    assert not list(target.parent.glob(f".{target.name}.*.tmp"))


def test_restore_sigint_after_publish_reports_verified_success_in_cli(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import signal
    import time

    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
    created = backup()
    expected = _snapshot(places.DATABASE)
    places.DATABASE.unlink()
    marker = home / "restore-published"
    script = """
import sys, time
from pathlib import Path
from msa import cli, places
root, marker = map(Path, sys.argv[1:])
places.ROOT = root
places.MAIN = root
places.DATABASE = root / 'data' / 'msa.db'
places.UPLOAD = root / 'data' / 'upload'
publish = places.publish
def pause(finished, destination=None):
    publish(finished, destination)
    marker.write_text('published')
    while True:
        time.sleep(0.1)
places.publish = pause
raise SystemExit(cli.main(['run', '--restore']))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(home), str(marker)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                break
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
    assert process.returncode == 0
    assert "不必重新還原" in stdout and "還原完成" in stdout
    assert "Traceback" not in stdout + stderr
    assert _snapshot(places.DATABASE) == expected
    work = home / "restore-work"
    work.mkdir()
    rerun = restore(source=created.path, destination=places.DATABASE, work=work)
    assert rerun.matched_existing


@pytest.mark.parametrize("signal_name", ("SIGTERM", "SIGKILL"))
def test_restore_sigterm_or_sigkill_after_publish_rerun_recognizes_matching_database(
    signal_name: str,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import os
    import signal
    import subprocess
    import sys
    import time

    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)
    backup()
    expected = _snapshot(places.DATABASE)
    archive = latest_backup()
    assert archive is not None
    places.DATABASE.unlink()
    marker = home / "restore-published"
    script = """
import sys, time
from pathlib import Path
from msa import cli, places
root, marker = map(Path, sys.argv[1:])
places.ROOT = root
places.MAIN = root
places.DATABASE = root / 'data' / 'msa.db'
places.UPLOAD = root / 'data' / 'upload'
publish = places.publish
def pause(finished, destination=None):
    publish(finished, destination)
    marker.write_text('published')
    while True:
        time.sleep(0.1)
places.publish = pause
raise SystemExit(cli.main(['run', '--restore']))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(home), str(marker)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                break
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(getattr(signal, signal_name))
        process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
    assert process.returncode == -getattr(signal, signal_name)
    assert _snapshot(places.DATABASE) == expected
    assert main(["run", "--restore"]) == 0
    assert "正式資料庫已與備份核對相同，還原已完成，不必重新還原。" in capsys.readouterr().out
    assert _snapshot(places.DATABASE) == expected


def test_restore_interrupt_after_publish_reports_completed(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from msa.cli import restore_database

    backup()
    expected = _snapshot(places.DATABASE)
    places.DATABASE.unlink()
    original_publish = places.publish

    def interrupt_after_publish(finished: Path, destination: Path | None = None) -> None:
        original_publish(finished, destination)
        raise KeyboardInterrupt

    monkeypatch.setattr(places, "publish", interrupt_after_publish)
    assert restore_database() == 0
    shown = capsys.readouterr()
    assert "還原完成：" in shown.out
    assert "不必重新還原" in shown.out
    assert "還原已停止" not in shown.err
    assert not (home / "work" / "backup").exists()
    assert _snapshot(places.DATABASE) == expected


def test_restore_interrupt_before_publish_still_reports_stopped(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from msa.cli import restore_database

    backup()
    places.DATABASE.unlink()

    def interrupt_before_publish(finished: Path, destination: Path | None = None) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(places, "publish", interrupt_before_publish)
    assert restore_database() == 130
    assert "還原已停止" in capsys.readouterr().err
    assert not places.DATABASE.exists()


def test_disk_full_during_backup_and_restore_give_plain_message(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import errno
    import gzip

    from msa.cli import restore_database

    created = backup()
    previous = created.path.read_bytes()
    store = Store(places.DATABASE)
    store.add_strategy("T539", "synthetic-new", 1)
    store.close()

    def full(*args: object, **kwargs: object) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(gzip.GzipFile, "write", full)
    assert make_backup() == 1
    err = capsys.readouterr().err
    assert "磁碟空間不足" in err and "請騰出空間" in err
    assert "Traceback" not in err
    assert created.path.read_bytes() == previous

    places.DATABASE.unlink()
    monkeypatch.setattr(gzip.GzipFile, "read", full)
    assert restore_database() == 1
    err = capsys.readouterr().err
    assert "磁碟空間不足" in err and "請騰出空間" in err
    assert "損壞" not in err
    assert not places.DATABASE.exists()
    assert created.path.read_bytes() == previous


def test_permission_denied_during_backup_gives_plain_message(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    created = backup()
    previous = created.path.read_bytes()
    store = Store(places.DATABASE)
    store.add_strategy("T539", "synthetic-perm", 1)
    store.close()
    original_mkdir = Path.mkdir

    def deny(self: Path, *args: object, **kwargs: object) -> None:
        if self == places.MAIN / "work" / "backup":
            raise PermissionError(13, "Permission denied", str(self))
        original_mkdir(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "mkdir", deny)
    assert make_backup() == 1
    err = capsys.readouterr().err
    assert "沒有權限" in err and "權限" in err
    assert "Traceback" not in err
    assert created.path.read_bytes() == previous
