"""期次更新：一次補齊、重複不加、缺期停住、不同的內容交給使用者選。"""

import io
import json
import re
import ssl
import zipfile
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from msa import backfill as core
from msa import places
from msa.api import create_app
from msa.backfill import Runner
from msa.cli import main
from msa.groups import SHAPES, pack_outcome
from msa.intake import (
    MANUAL,
    OFFICIAL,
    Intake,
    IntakeError,
    _verified,
    check,
    folder,
    follows,
    official,
)
from msa.periods import BOUNDARIES
from msa.store import PendingConflict, PendingOption, Store, StoreError
from msa.strategies import find

type Row = tuple[int, str, list[int]]
FIRST = {category: bounds.selection_end - 1 for category, bounds in BOUNDARIES.items()}
START = date(2026, 1, 1)


def rows(category: str, count: int, first: int | None = None) -> list[Row]:
    """官方格式的期次：（期號、日期、號碼）。第 i 期的內容固定，重複取得時相同。"""
    first = first or FIRST[category]
    shape = SHAPES[category]
    found = []
    for i in range(count):
        n = first + i - FIRST[category]
        numbers = [(n * 5 + k * 6) % shape.pool + 1 for k in range(shape.size)]
        if category != "T539":
            numbers.append(next(x for x in range(1, 9) if x not in numbers))
        found.append((first + i, (START + timedelta(days=n % 300)).isoformat(), numbers))
    return found


def stored(category: str, row: Row) -> tuple[int, str, int]:
    size = SHAPES[category].size
    return row[0], row[1], pack_outcome(category, row[2][:size], *row[2][size:])


class Site:
    """假的官方網站，由新到舊分頁。"""

    def __init__(self, **found: list[Row]) -> None:
        self.found = found
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        category, key = {
            "Lotto649Result": ("B649", "lotto649Res"),
            "SuperLotto638Result": ("P638", "superLotto638Res"),
            "Daily539Result": ("T539", "daily539Res"),
        }[url.split("/")[-1].partition("?")[0]]
        page, size = map(int, re.findall(r"page\w+=(\d+)", url))
        assert "startMonth=" in url and "endMonth=" in url
        newest = self.found[category][::-1][(page - 1) * size : page * size]
        listed = [
            {"period": p, "lotteryDate": f"{day}T00:00:00", "drawNumberSize": numbers}
            for p, day, numbers in newest
        ]
        return json.dumps({"rtCode": 0, "content": {key: listed}}).encode()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """每個類別先有挑選期的最後兩期，T539 有一個算完的策略。"""
    for name, value in {
        "ROOT": tmp_path, "MAIN": tmp_path, "DATABASE": tmp_path / "data" / "msa.db",
        "UPLOAD": tmp_path / "data" / "upload",
    }.items():  # fmt: skip
        monkeypatch.setattr(places, name, value)
    monkeypatch.setattr(core, "NEEDED_BYTES", 0)
    monkeypatch.setattr(core, "ADDED", dict.fromkeys(BOUNDARIES, ()))
    monkeypatch.setattr(core, "WORKERS", 1)
    places.UPLOAD.mkdir(parents=True)
    store = Store(places.DATABASE, create=True)
    for category in BOUNDARIES:
        store.add_periods(category, [stored(category, row) for row in rows(category, 2)])
    name = "t539_biglotto_smart_2bet"
    store.activate(
        store.add_version(
            store.add_strategy("T539", name, find("T539", name).groups), "v1", "code", {}
        )
    )
    store.close()
    return tmp_path


def site(**more: int) -> Site:
    return Site(**{category: rows(category, 2 + more.get(category, 0)) for category in BOUNDARIES})


def periods(category: str = "T539") -> list[tuple[int, str, int]]:
    store = Store(places.DATABASE, read_only=True)
    try:
        return store.db.execute(
            "SELECT period,date,outcome FROM period WHERE category=? ORDER BY period", (category,)
        ).fetchall()
    finally:
        store.close()


def write(name: str, category: str, found: list[Row], encoding: str = "utf-8-sig") -> None:
    title = {"B649": "大樂透", "P638": "威力彩", "T539": "今彩539"}[category]
    size = SHAPES[category].size
    second = {"B649": ",特別號", "P638": ",第二區", "T539": ""}[category]
    lines = [
        "遊戲名稱,期別,開獎日期,銷售總額," + ",".join(f"獎號{i + 1}" for i in range(size)) + second
    ]
    for period, day, numbers in found:
        lines.append(f"{title},{period},{day.replace('-', '/')},123," + ",".join(map(str, numbers)))
    (places.UPLOAD / name).write_bytes("\n".join(lines).encode(encoding))


def test_seven_missing_periods_are_added_at_once(home: Path) -> None:
    intake = Intake(site(T539=7, B649=1))
    assert intake.update().added == {"B649": 1, "P638": 0, "T539": 7}
    assert periods() == [stored("T539", row) for row in rows("T539", 9)]
    assert intake.update().added == {"B649": 0, "P638": 0, "T539": 0}


def test_official_pages_are_read_only_as_far_as_needed() -> None:
    first = 114000001
    many = Site(T539=[row for row in rows("T539", 450, first)])
    found = official("T539", first + 240, many)
    assert len(many.asked) == 2 and len(found) == 400
    assert max(item.period for item in found) == first + 449


def test_uploading_the_same_file_twice_adds_nothing(home: Path) -> None:
    write("a.csv", "T539", rows("T539", 5))
    write("b.csv", "P638", rows("P638", 3), "cp950")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr("year/a.csv", (places.UPLOAD / "a.csv").read_bytes())
        packed.writestr("說明.txt", "不是資料")
    (places.UPLOAD / "again.zip").write_bytes(archive.getvalue())
    before = {path.name: path.read_bytes() for path in places.UPLOAD.iterdir()}

    def offline(url: str) -> bytes:
        raise URLError("offline")

    intake = Intake(offline)
    updated = intake.update()
    assert updated.added == {"P638": 1, "T539": 3}
    assert updated.problems == ("連不上官方網站。請確認網路，或改用上傳資料夾。",)
    assert intake.update().added == {"P638": 0, "T539": 0}
    assert periods("P638") == [stored("P638", row) for row in rows("P638", 3)]
    assert {path.name: path.read_bytes() for path in places.UPLOAD.iterdir()} == before


def test_a_missing_period_stops_the_later_ones(home: Path) -> None:
    source = site(T539=6)
    lost = source.found["T539"].pop(4)
    intake = Intake(source)
    updated = intake.update()
    assert updated.added["T539"] == 2 and updated.gaps == {"T539": lost[0]}
    item = check("T539", lost[0], lost[1], lost[2], None, MANUAL)
    updated = intake.enter(item)  # 補上缺的那一期，後面的就一起接上
    assert updated.added["T539"] == 4 and updated.gaps == {}
    assert periods() == [stored("T539", row) for row in rows("T539", 8)]


def test_different_contents_wait_for_a_choice(home: Path) -> None:
    source = site(T539=3)
    wrong = rows("T539", 4)
    wrong[3] = (wrong[3][0], wrong[3][1], [1, 2, 3, 4, 5])
    write("wrong.csv", "T539", wrong)
    intake = Intake(source)
    updated = intake.update()
    assert updated.added["T539"] == 1
    (conflict,) = updated.conflicts
    assert (conflict.stored, conflict.fixed) == (None, False)
    assert {option.source for option in conflict.options} == {OFFICIAL, "wrong.csv"}
    assert periods() == [stored("T539", row) for row in rows("T539", 3)]
    # A new Intake represents a restarted status-page process.
    intake = Intake(site(T539=3))
    (persisted,) = intake.pending_conflicts()
    assert persisted == conflict
    with pytest.raises(IntakeError, match="已經沒有這個選項"):
        intake.choose("T539", conflict.period, ("2026-01-01", 31))
    right = next(option for option in conflict.options if option.source == OFFICIAL)
    updated = intake.choose("T539", conflict.period, right.content)
    assert updated.added["T539"] == 1
    assert updated.conflicts == () and intake.pending_conflicts() == ()
    (places.UPLOAD / "wrong.csv").unlink()
    assert intake.update().added["T539"] == 1
    assert periods() == [stored("T539", row) for row in rows("T539", 5)]


def test_stored_conflict_survives_cli_and_blocks_later_periods(home: Path) -> None:
    source = site(T539=3)
    stored_rows = source.found["T539"]
    period, day, _ = stored_rows[0]
    stored_rows[0] = (period, day, [1, 2, 3, 4, 5])
    before = periods()
    intake = Intake(source)
    updated = intake.update()
    assert len(updated.conflicts) == 1
    assert updated.added["T539"] == 0
    assert periods() == before
    (conflict,) = Intake().pending_conflicts()
    assert conflict.period == period and conflict.fixed

    # Choosing the stored value clears only this conflict; new periods can be fetched later.
    selected = Intake().choose("T539", period, conflict.stored)
    assert selected.conflicts == ()
    assert Intake().pending_conflicts() == ()
    assert periods() == before


def test_intake_database_dependency_routes_update_read_and_choose(home: Path) -> None:
    database = home / "data" / "service.db"
    store = Store(database, create=True)
    for category in BOUNDARIES:
        store.add_periods(category, [stored(category, row) for row in rows(category, 2)])
    period, day, outcome = stored("T539", rows("T539", 2)[0])
    other_outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store.remember_conflicts(
        [
            PendingConflict(
                "T539",
                period,
                (day, outcome),
                (PendingOption(day, other_outcome, OFFICIAL),),
                True,
            )
        ]
    )
    store.close()

    def offline(_: str) -> bytes:
        raise URLError("offline")

    service = Intake(offline, database=database)
    (pending_before_update,) = service.pending_conflicts()
    assert pending_before_update.period == period
    assert Intake().pending_conflicts() == ()
    updated = service.update()
    assert updated.conflicts == (pending_before_update,)
    assert service.pending_conflicts() == (pending_before_update,)

    selected = Intake(database=database).choose("T539", period, pending_before_update.stored)
    assert selected.conflicts == ()
    assert Intake(database=database).pending_conflicts() == ()
    assert Intake().pending_conflicts() == ()


def test_correcting_a_period_recomputes_what_depended_on_it(home: Path) -> None:
    first = BOUNDARIES["T539"].gap_end + 1
    many = first - FIRST["T539"] + 4
    typed = rows("T539", many)
    typed[-3] = (typed[-3][0], typed[-3][1], [1, 2, 3, 4, 5])
    store = Store(places.DATABASE)
    store.add_periods("T539", [stored("T539", row) for row in typed])
    store.close()
    assert main(["run", "--backfill"]) == 0
    intake = Intake(site(T539=many - 2))
    (conflict,) = intake.update().conflicts
    assert conflict.stored and not conflict.fixed

    kept = intake.choose("T539", conflict.period, conflict.stored)
    assert kept.conflicts == ()
    assert periods()[-3][2] == conflict.stored[1]

    (conflict,) = intake.update().conflicts  # 重新取得時會再提醒
    updated = intake.choose("T539", conflict.period, conflict.options[0].content)
    assert updated.conflicts == ()
    assert periods() == [stored("T539", row) for row in rows("T539", many)]
    store = Store(places.DATABASE)
    left = [p for (p,) in store.db.execute("SELECT period FROM result WHERE period>=?", (first,))]
    assert left == [first]  # 更正的那一期起全部重算
    with pytest.raises(StoreError, match="挑選期"):
        store.correct_period("T539", FIRST["T539"], "2026-01-01", 31)
    with pytest.raises(StoreError, match="沒有這一期"):
        store.correct_period("T539", 115000999, "2026-01-01", 31)
    store.close()


def test_a_failed_correction_changes_nothing(home: Path) -> None:
    intake = Intake(site(T539=3))
    intake.update()
    before = periods()
    store = Store(places.DATABASE)
    with pytest.raises(StoreError):
        store.correct_period("T539", before[2][0], "不是日期", 31)
    assert periods() == before
    with pytest.raises(Exception, match="不能刪除"):
        store.db.execute("DELETE FROM period")  # 解除的限制也還原了
    store.close()


def test_selection_phase_is_shown_but_cannot_be_changed(home: Path) -> None:
    source = site()
    period, day, _ = source.found["T539"][0]
    source.found["T539"][0] = (period, day, [1, 2, 3, 4, 5])
    intake = Intake(source)
    (conflict,) = intake.update().conflicts
    assert conflict.fixed
    with pytest.raises(IntakeError, match="不能改"):
        intake.choose("T539", period, conflict.options[0].content)


def test_order_of_periods_across_a_year() -> None:
    assert follows((115000314, "2026-12-29"), (115000315, "2026-12-30"))
    assert follows((115000315, "2026-12-31"), (116000001, "2027-01-01"))
    assert not follows((115000300, "2026-12-12"), (116000001, "2027-01-01"))
    assert not follows((115000314, "2026-12-29"), (115000316, "2026-12-31"))
    assert not follows((115000314, "2026-12-29"), (115000315, "2026-12-28"))


@pytest.mark.parametrize(
    ("numbers", "day", "period"),
    [
        ([1, 2, 3, 4], "2026-01-01", 115000001),
        ([1, 2, 3, 4, 40], "2026-01-01", 115000001),
        ([1, 2, 3, 4, 4], "2026-01-01", 115000001),
        ([1, 2, 3, 4, 5], "2026-02-30", 115000001),
        ([1, 2, 3, 4, 5], "2999-01-01", 115000001),
        ([1, 2, 3, 4, 5], "2026-01-01", 1),
    ],
)
def test_impossible_contents_are_refused(numbers: list[int], day: str, period: int) -> None:
    with pytest.raises(IntakeError):
        check("T539", period, day, numbers, None, MANUAL)


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("a.txt", b"x", "只能讀 CSV"),
        ("a.zip", b"x", "無法解開"),
        ("a.csv", b"\xff\xff\xff", "看不懂文字編碼"),
        ("a.csv", "類別,期別,日期,獎號1\nT539,115000001,2026-01-01,5".encode(), "第 2 行"),
    ],
)
def test_unreadable_files_are_explained(home: Path, name: str, content: bytes, reason: str) -> None:
    (places.UPLOAD / name).write_bytes(content)
    with pytest.raises(IntakeError, match=reason):
        folder(places.UPLOAD)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda: b"<html>", "格式和以前不同"),
        (lambda: b'{"rtCode": 1}', "格式和以前不同"),
        (lambda: _fail(URLError(ssl.SSLCertVerificationError("bad"))), "無法確認連到的是官方網站"),
        (lambda: _fail(TimeoutError()), "連不上官方網站"),
    ],
)
def test_official_problems_are_explained(answer: Callable[[], bytes], reason: str) -> None:
    with pytest.raises(IntakeError, match=reason):
        official("B649", 1, lambda url: answer())


def test_the_official_site_is_still_verified() -> None:
    context = _verified()
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname


def _fail(error: Exception) -> bytes:
    raise error


def test_the_page_updates_enters_and_then_fills(home: Path) -> None:
    runner = Runner()
    app = create_app(home, places.DATABASE, runner=runner, intake=Intake(site(T539=2)))
    headers = {"X-MSA": "1"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        assert client.get("/api/status").json()["intake"] is None
        assert client.post("/api/update").json()["added"]["T539"] == 2
        period, day, numbers = rows("T539", 5)[-1]
        content = {"category": "T539", "period": period, "date": day, "numbers": numbers}
        assert client.post("/api/periods", json=content).json()["added"]["T539"] == 1
        refused = client.post("/api/periods", json=content | {"numbers": [1]})
        assert refused.status_code == 409 and "要有 5 個" in refused.json()["detail"]
        assert client.post("/api/choices", json=content).status_code == 409
        assert runner._thread
        runner._thread.join()
        status = client.get("/api/status").json()
        assert [item["missing"] for item in status["categories"]] == [0, 0, 0]
        assert status["categories"][2]["next_period"] == period + 1
    # 新增的都在保留期，只有挑選期的兩期有結果。
    store = Store(places.DATABASE)
    assert store.db.execute("SELECT period FROM result ORDER BY period").fetchall() == [
        (FIRST["T539"],), (FIRST["T539"] + 1,),
    ]  # fmt: skip
    store.close()


def test_the_command_reports_what_needs_attention(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(site(T539=2)))
    assert main(["run", "--update"]) == 0
    assert "T539 2 期" in capsys.readouterr().out
    source = site(T539=6)
    del source.found["T539"][5]
    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(source))
    assert main(["run", "--update"]) == 1
    assert "缺第" in capsys.readouterr().err


# F5, F6 與上傳資料夾上限測試


def test_incomplete_http_response_is_connection_failure() -> None:
    import http.client

    def fail(url: str) -> bytes:
        raise http.client.IncompleteRead(b'{"rt', 100)

    with pytest.raises(IntakeError, match="連不上官方網站"):
        official("T539", 115000001, fail)


def test_cli_update_continues_backfill_and_backup_on_incomplete_read(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import http.client

    from msa import backup as backup_mod

    monkeypatch.setattr(backup_mod, "EXTRA_SPACE", 0)
    monkeypatch.delenv("MSA_BACKUP_COPY", raising=False)

    def broken(url: str) -> bytes:
        raise http.client.IncompleteRead(b'{"rt', 100)

    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(broken))
    assert main(["run", "--update"]) == 1
    shown = capsys.readouterr()
    assert "連不上官方網站" in shown.err
    assert "Traceback" not in shown.err
    assert "補算完成" in shown.out
    assert "備份完成" in shown.out
    assert backup_mod.latest_backup() is not None


def test_locked_database_during_cli_update_gives_plain_message(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import os
    import select
    import sqlite3

    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(site(T539=1)))
    ready_read, ready_write = os.pipe()
    release_read, release_write = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(ready_read)
            os.close(release_write)
            reader = sqlite3.connect(str(places.DATABASE))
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
        assert main(["run", "--update"]) == 1
        err = capsys.readouterr().err
        assert "被其他程式占用" in err
        assert "Traceback" not in err
    finally:
        os.write(release_write, b"R")
        os.waitpid(pid, 0)
        os.close(ready_read)
        os.close(release_write)
    assert main(["run", "--update"]) == 0
    assert "T539 1 期" in capsys.readouterr().out


def test_sigint_during_intake_is_clean_and_rerunnable(tmp_path: Path) -> None:
    import os
    import signal
    import subprocess
    import sys
    import time

    root = tmp_path / "child"
    script = """
import sys, time
from pathlib import Path
from msa import cli, places
from msa.store import Store
root = Path(sys.argv[1])
places.ROOT = root
places.MAIN = root
places.DATABASE = root / 'data' / 'msa.db'
places.UPLOAD = root / 'data' / 'upload'
places.UPLOAD.mkdir(parents=True)
Store(places.DATABASE, create=True).close()
class WaitingIntake:
    def update(self):
        (root / 'started').write_text('ready')
        while True:
            time.sleep(0.1)
cli.Intake = WaitingIntake
raise SystemExit(cli.main(['run', '--update']))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(root)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    started = root / "started"
    deadline = time.monotonic() + 10
    while not started.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert started.exists()
    process.send_signal(signal.SIGINT)
    stdout, stderr = process.communicate(timeout=10)
    assert process.returncode == 130
    assert "期次更新已停止" in stderr and "Traceback" not in stderr
    assert stdout == ""


@pytest.mark.parametrize("signal_name", ("SIGTERM", "SIGKILL"))
def test_fake_download_sigterm_or_sigkill_rolls_back_and_rerun_matches(
    signal_name: str, home: Path
) -> None:
    import os
    import signal
    import subprocess
    import sys
    import time

    before = {category: periods(category) for category in BOUNDARIES}
    marker = home / "download-started"
    script = """
import json, sys, time
from datetime import date
from pathlib import Path
from msa import CATEGORIES, cli, places
from msa.groups import SHAPES
from msa.intake import Intake, last_period
from msa.store import Store
root, marker = Path(sys.argv[1]), Path(sys.argv[2])
mode = sys.argv[3]
places.ROOT = root
places.MAIN = root
places.DATABASE = root / 'data' / 'msa.db'
places.UPLOAD = root / 'data' / 'upload'
endpoints = {
    'Lotto649Result': ('B649', 'lotto649Res'),
    'SuperLotto638Result': ('P638', 'superLotto638Res'),
    'Daily539Result': ('T539', 'daily539Res'),
}
def download(url):
    endpoint = url.split('/')[-1].split('?')[0]
    category, key = endpoints[endpoint]
    if mode == 'slow':
        marker.write_text('started')
        while True:
            time.sleep(0.1)
    store = Store(places.DATABASE, read_only=True)
    try:
        after, _ = last_period(store, category)
    finally:
        store.close()
    shape = SHAPES[category]
    numbers = list(range(1, shape.size + 1))
    if category != 'T539':
        numbers.append(next(n for n in range(1, 9) if n not in numbers))
    row = {'period': after + 1, 'lotteryDate': date.today().isoformat(), 'drawNumberSize': numbers}
    return json.dumps({'rtCode': 0, 'content': {key: [row]}}).encode()
cli.Intake = lambda: Intake(download)
raise SystemExit(cli.main(['run', '--update']))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    interrupted = subprocess.Popen(
        [sys.executable, "-c", script, str(home), str(marker), "slow"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if interrupted.poll() is not None:
                break
            time.sleep(0.02)
        assert marker.exists()
        interrupted.send_signal(getattr(signal, signal_name))
        stdout, stderr = interrupted.communicate(timeout=10)
    finally:
        if interrupted.poll() is None:
            interrupted.kill()
            interrupted.wait(timeout=10)
    assert interrupted.returncode == -getattr(signal, signal_name)
    assert not stdout and not stderr
    assert {category: periods(category) for category in BOUNDARIES} == before

    rerun = subprocess.run(
        [sys.executable, "-c", script, str(home), str(marker), "fast"],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
        check=False,
    )
    assert rerun.returncode == 0
    assert "Traceback" not in rerun.stdout + rerun.stderr
    for category, rows_before in before.items():
        shape = SHAPES[category]
        numbers = list(range(1, shape.size + 1))
        second = None
        if category != "T539":
            second = next(n for n in range(1, 9) if n not in numbers)
        assert periods(category) == [
            *rows_before,
            (
                rows_before[-1][0] + 1,
                date.today().isoformat(),
                pack_outcome(category, numbers, second),
            ),
        ]


def test_upload_limits_have_generous_defaults() -> None:
    from msa import intake

    assert intake.MAX_UPLOAD_BYTES >= 50_000_000
    assert intake.MAX_UPLOAD_FILES >= 50
    assert intake.MAX_ZIP_FILES >= 100
    assert intake.MAX_UPLOAD_ROWS >= 100_000


def test_upload_limit_file_count_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import intake

    monkeypatch.setattr(intake, "MAX_UPLOAD_FILES", 2)
    for i in range(3):
        write(f"f{i}.csv", "T539", rows("T539", 3))
    before = periods("T539")
    with pytest.raises(IntakeError, match="檔案數"):
        Intake(site(T539=2)).update()
    assert periods("T539") == before


def test_upload_limit_total_size_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import intake

    write("a.csv", "T539", rows("T539", 4))
    write("b.csv", "P638", rows("P638", 3))
    total = sum(p.stat().st_size for p in places.UPLOAD.iterdir())
    monkeypatch.setattr(intake, "MAX_UPLOAD_BYTES", total - 1)
    before = periods("T539")
    with pytest.raises(IntakeError, match="總大小"):
        Intake(site(T539=2)).update()
    assert periods("T539") == before


def test_upload_limit_zip_total_size_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import intake

    write("raw.csv", "T539", rows("T539", 5))
    raw_bytes = (places.UPLOAD / "raw.csv").read_bytes()
    (places.UPLOAD / "raw.csv").unlink()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("a.csv", raw_bytes)
        packed.writestr("b.csv", raw_bytes)
    (places.UPLOAD / "many.zip").write_bytes(archive.getvalue())
    monkeypatch.setattr(intake, "MAX_UPLOAD_BYTES", len(raw_bytes) + 1)
    before = periods("T539")
    with pytest.raises(IntakeError, match="總大小"):
        Intake(site(T539=2)).update()
    assert periods("T539") == before


def test_upload_limit_zip_file_count_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import intake

    monkeypatch.setattr(intake, "MAX_ZIP_FILES", 2)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as packed:
        for i in range(3):
            packed.writestr(f"part{i}.txt", "x")
    (places.UPLOAD / "many.zip").write_bytes(archive.getvalue())
    before = periods("T539")
    with pytest.raises(IntakeError, match="壓縮檔內的檔案數"):
        Intake(site(T539=2)).update()
    assert periods("T539") == before


def test_upload_limit_total_rows_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from msa import intake

    monkeypatch.setattr(intake, "MAX_UPLOAD_ROWS", 5)
    write("a.csv", "T539", rows("T539", 3))
    write("b.csv", "P638", rows("P638", 3))
    before = periods("T539")
    with pytest.raises(IntakeError, match="總筆數"):
        Intake(site(T539=2)).update()
    assert periods("T539") == before
