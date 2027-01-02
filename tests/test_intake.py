"""期次更新：一次補齊、重複不加、缺期停住、不同的內容交給使用者選。"""

import io
import json
import re
import ssl
import zipfile
from collections.abc import Callable
from datetime import date, timedelta
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from msa import backfill as core
from msa import intake, places
from msa.api import create_app
from msa.backfill import Runner
from msa.cli import main
from msa.groups import SHAPES, pack_outcome
from msa.intake import (
    MANUAL,
    OFFICIAL,
    Found,
    Intake,
    IntakeError,
    _verified,
    check,
    folder,
    follows,
    official,
)
from msa.periods import BOUNDARIES
from msa.store import Store, StoreError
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


def test_a_list_from_old_to_new_is_not_taken_as_nothing_new(home: Path) -> None:
    first = 114000001
    many = rows("T539", 450, first)
    with pytest.raises(IntakeError, match="T539 資料格式和以前不同：期次改成由舊到新排列"):
        official("T539", first + 440, Site(T539=many[::-1]))
    # 官方比我們手動輸入的慢一期、或只有一頁時，照常處理。
    assert len(official("T539", first + 450, Site(T539=many))) == 200
    assert len(official("T539", first + 99, Site(T539=many[:100][::-1]))) == 100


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
    # 另一個程序（狀態頁）也看得到，而且能直接選。
    assert Intake().pending() == (conflict,)
    with pytest.raises(IntakeError, match="已經沒有這個選項"):
        intake.choose("T539", conflict.period, ("2026-01-01", 31))
    right = next(option for option in conflict.options if option.source == OFFICIAL)
    updated = intake.choose("T539", conflict.period, right.content)
    assert updated.added["T539"] == 2
    assert periods() == [stored("T539", row) for row in rows("T539", 5)]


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
    assert follows("T539", (115000314, "2026-12-29"), (115000315, "2026-12-30"))
    assert follows("B649", (115000118, "2026-12-29"), (116000001, "2027-01-01"))
    assert follows("P638", (115000105, "2026-12-31"), (116000001, "2027-01-04"))
    assert follows("T539", (115000316, "2026-12-31"), (116000001, "2027-01-01"))
    assert not follows("T539", (115000315, "2026-12-30"), (116000001, "2027-01-01"))
    assert not follows("T539", (115000300, "2026-12-12"), (116000001, "2027-01-01"))
    assert not follows("T539", (115000314, "2026-12-29"), (115000316, "2026-12-31"))
    assert not follows("T539", (115000314, "2026-12-29"), (115000315, "2026-12-28"))


@pytest.mark.parametrize(
    ("category", "last", "missing", "first"),
    [
        ("B649", (110000118, "2021-12-28"), (110000119, "2021-12-31"), (111000001, "2022-01-04")),
        ("P638", (109000060, "2020-12-28"), (109000061, "2020-12-31"), (110000001, "2021-01-04")),
        ("T539", (115000315, "2026-12-30"), (115000316, "2026-12-31"), (116000001, "2027-01-01")),
    ],
)
def test_a_missing_year_end_period_stops_until_it_is_filled(
    home: Path,
    category: str,
    last: tuple[int, str],
    missing: tuple[int, str],
    first: tuple[int, str],
) -> None:
    database = home / f"{category}.db"
    shape = SHAPES[category]

    def found(period: int, day: str) -> Found:
        numbers = rows(category, 1, period)[0][2]
        second = numbers[shape.size] if category != "T539" else None
        outcome = pack_outcome(category, numbers[: shape.size], second)
        return Found(category, period, day, outcome, MANUAL)

    store = Store(database, create=True)
    earlier = found(*last)
    store.add_periods(category, [(earlier.period, earlier.date, earlier.outcome)])
    store.close()

    intake = Intake(database=database)
    updated = intake.enter(found(*first))
    assert updated.added == {category: 0}
    assert updated.gaps == {category: missing[0]}

    updated = intake.enter(found(*missing))
    assert updated.added == {category: 2}
    assert updated.gaps == {}
    store = Store(database, read_only=True)
    try:
        assert [
            (period, day)
            for period, day in store.db.execute(
                "SELECT period,date FROM period WHERE category=? ORDER BY period", (category,)
            )
        ] == [last, missing, first]
    finally:
        store.close()


def test_an_early_spring_draw_is_accepted_but_a_year_end_gap_is_not() -> None:
    assert follows("P638", (115000100, "2026-01-19"), (115000101, "2026-01-21"))
    assert not follows("T539", (115000315, "2026-12-30"), (116000001, "2027-01-01"))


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


def test_updating_without_a_database_says_how_to_get_one(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    places.DATABASE.unlink()
    assert main(["run", "--update"]) == 1
    assert capsys.readouterr().err == "還沒有資料。請先從備份還原。\n"
    assert not places.DATABASE.exists()


def test_incomplete_http_response_is_connection_failure() -> None:
    def fail(url: str) -> bytes:
        raise IncompleteRead(b'{"rt', 100)

    with pytest.raises(IntakeError, match="連不上官方網站"):
        official("T539", 115000001, fail)


def test_download_rejects_a_short_http_response(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        length = 20
        sent = False

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read1(self, size: int) -> bytes:
            if not self.sent:
                self.sent = True
                return b"truncated"
            return b""

    monkeypatch.setattr(intake, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(IncompleteRead) as raised:
        intake._download("https://example.invalid/fixture")
    assert raised.value.partial == b"truncated"
    assert raised.value.expected == 20


def test_year_end_gap_of_seven_days_is_still_accepted() -> None:
    assert follows("T539", (115000999, "2026-12-31"), (116000001, "2027-01-07"))


def test_an_unstored_older_period_does_not_create_a_new_gap(tmp_path: Path) -> None:
    store = Store(tmp_path / "store", create=True)
    try:
        last = BOUNDARIES["T539"].gap_end + 1
        outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
        store.add_periods("T539", [(last, "2026-01-02", outcome)])
        older = Found("T539", last - 1, "2026-01-01", outcome, MANUAL)

        found = intake.compare(store, "T539", [older])
        assert found.new == ()
        assert found.gap is None
    finally:
        store.close()


def test_a_draw_on_the_current_date_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return cls(2026, 1, 1)

    monkeypatch.setattr(intake, "date", FixedDate)
    found = check("T539", 115000001, "2026-01-01", [1, 2, 3, 4, 5], None, MANUAL)
    assert found.date == "2026-01-01"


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


def test_official_infinite_period_does_not_block_other_categories(home: Path) -> None:
    source = site(B649=1, P638=1, T539=1)

    def changed_format(url: str) -> bytes:
        if "Lotto649Result?" in url:
            return (
                b'{"rtCode":0,"content":{"lotto649Res":[{"period":1e999,'
                b'"lotteryDate":"2026-01-01","drawNumberSize":[1,2,3,4,5,6,7]}]}}'
            )
        return source(url)

    updated = Intake(changed_format).update()
    assert updated.added == {"P638": 1, "T539": 1}
    assert len(updated.problems) == 1
    assert "格式和以前不同" in updated.problems[0]


def test_fractional_official_period_is_not_silently_truncated(home: Path) -> None:
    source = site(B649=1, P638=1, T539=1)

    def changed_format(url: str) -> bytes:
        body = source(url)
        if "Daily539Result?" in url:
            answer = json.loads(body)
            answer["content"]["daily539Res"][0]["period"] += 0.5
            return json.dumps(answer).encode()
        return body

    before = periods("T539")
    updated = Intake(changed_format).update()
    assert updated.added == {"B649": 1, "P638": 1}
    assert periods("T539") == before
    assert len(updated.problems) == 1
    assert "格式和以前不同" in updated.problems[0]


def test_slow_dripping_official_site_stops_at_total_timeout(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from msa import intake

    stop_server = threading.Event()
    requests_seen: list[str] = []

    class DripHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests_seen.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                while not stop_server.is_set():
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.06)
            except OSError:
                return

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(intake, "_API", f"http://127.0.0.1:{port}")
    monkeypatch.setattr(intake, "_TIMEOUT", 1.0)
    monkeypatch.setattr(intake, "_TOTAL_TIMEOUT", 0.3)

    started = time.monotonic()
    try:
        updated = Intake().update()
    finally:
        stop_server.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert len(requests_seen) == 1  # 第一個類別用完總上限後，後面兩個類別不會再重等
    assert updated.problems == ("連不上官方網站。請確認網路，或改用上傳資料夾。",)
    assert places.work_states() == {}


def test_official_total_timeout_allows_update_to_continue_backfill_and_backup(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import time

    from msa import intake

    calls: list[str] = []
    backed_up = False

    def slow_download(url: str) -> bytes:
        calls.append(url)
        time.sleep(0.2)
        raise TimeoutError("slow")

    def fake_backup() -> int:
        nonlocal backed_up
        backed_up = True
        return 0

    monkeypatch.setattr(intake, "_TOTAL_TIMEOUT", 0.1)
    monkeypatch.setattr("msa.cli.Intake", lambda: Intake(slow_download))
    monkeypatch.setattr("msa.cli.make_backup", fake_backup)

    assert main(["run", "--update"]) == 1
    assert len(calls) == 1
    assert "連不上官方網站" in capsys.readouterr().err
    assert backed_up is True
