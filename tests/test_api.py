"""畫面用的 API：只讀、用語乾淨，保留期與空窗期不外露。"""

import json
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import reference
from msa import api, upcoming
from msa.api import TAIWAN, create_app
from msa.backfill import Progress
from msa.chance import OUTCOMES, random_chance
from msa.details import CURVE_SKIPS, curve, find
from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES
from msa.ranking import Window, margin, rank
from msa.scoring import score_version
from msa.store import SCHEMA, Awaited, State, Store
from msa.wording import scan_text

TOTAL = 320
END = BOUNDARIES["T539"].selection_end
PERIODS = [
    *range(BOUNDARIES["T539"].first + 1, BOUNDARIES["T539"].first + 1 + TOTAL - 50),
    *range(END - 49, END + 1),
]
WIN, LOSE = pack("T539", [1, 2, 30, 31, 32]), pack("T539", [20, 21, 22, 23, 24])


def add(
    store: Store, name: str, played: Sequence[tuple[State, tuple[int, ...]]], groups: int = 1,
    parent: int | None = None,
) -> int:  # fmt: skip
    version = store.add_version(
        store.add_strategy("T539", name, groups), "v1", "code", {}, parent=parent
    )
    store.activate(version)
    rows = zip(PERIODS[-len(played) :], played, strict=True)
    store.add_results(version, [(period, state, chosen) for period, (state, chosen) in rows])
    score_version(store, version)
    return version


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    store = Store(path, create=True)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store.add_periods("T539", [(period, "2026-01-01", outcome) for period in PERIODS])
    win, lose = (State.COMPLETE, (WIN,)), (State.COMPLETE, (LOSE,))
    good = add(store, "daily539_apart_1bet", [lose] * 200 + [win] * 120)
    add(store, "daily539_apart_1bet_layout", [win] * 100 + [lose] * 220, parent=good)
    add(store, "t539_biglotto_late_1bet", [(State.WARMUP, ())] * 30 + [win] * 290)
    add(store, "daily539_apart_2bet", [(State.COMPLETE, (LOSE, WIN))] * 320, groups=2)
    store.close()
    return path


@pytest.fixture
def client(tmp_path: Path, database: Path) -> TestClient:
    return TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1")


def code_of(database: Path, name: str) -> str:
    with sqlite3.connect(database) as db:
        found = db.execute("SELECT code FROM strategy WHERE name=?", (name,)).fetchone()
    return str(found[0])


def test_status_backup_files_and_age(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "backup"
    monkeypatch.setattr(api.places, "backup_folder", lambda: folder)
    now = datetime(2027, 1, 3, 12, tzinfo=TAIWAN)
    assert api._backup_status(now) == (None, False)
    folder.mkdir()
    (folder / "msa-20270101-115959.db.gz").write_bytes(b"old")
    (folder / "msa-20270101-120000.db.gz").write_bytes(b"latest")
    (folder / "msa-20270104-120000.db.gz.extra").write_bytes(b"ignored")
    (folder / "msa-20271301-120000.db.gz").write_bytes(b"invalid date")
    (folder / "msa-20270105-120000.db.gz").mkdir()
    backup, unavailable = api._backup_status(now)
    assert not unavailable and backup is not None
    assert (backup.time, backup.size, backup.overdue) == (now - timedelta(days=2), 6, False)
    backup, _ = api._backup_status(now + timedelta(seconds=1))
    assert backup is not None and backup.overdue


@pytest.mark.parametrize(
    ("instant", "day"),
    [
        (datetime(2026, 12, 30, 16, tzinfo=UTC), 1),
        (datetime(2027, 1, 13, 15, 59, 59, tzinfo=UTC), 14),
        (datetime(2027, 1, 13, 16, tzinfo=UTC), 15),
    ],
)
def test_status_parallel_taiwan_time(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, instant: datetime, day: int
) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)

    monkeypatch.setattr(api, "datetime", Clock)
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["parallel_day"] == day


def test_status_unreadable_backup_does_not_hide_other_content(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "not-a-directory"
    folder.write_text("unavailable")
    monkeypatch.setattr(api.places, "backup_folder", lambda: folder)
    response = client.get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body["backup"] is None and body["backup_unavailable"] is True
    assert body["categories"] and body["database_bytes"] > 0


def test_choices_come_from_the_database(client: TestClient) -> None:
    body = client.get("/api/options").json()
    assert [item["label"] for item in body["windows"]] == [str(window) for window in Window]
    groups = {item["category"]: item["groups"] for item in body["categories"]}
    assert groups["T539"] == [{"groups": 1, "strategies": 3}, {"groups": 2, "strategies": 1}]
    assert groups["B649"] == []


def test_status_cache_observes_external_writes_and_live_progress(
    tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Running:
        running = True
        stopping = False
        error = None
        progress = Progress(1, 4, ())

        def close(self) -> None:
            pass

    runner = Running()
    dynamic = {"free": 100, "waiting": 2}
    monkeypatch.setattr(api.shutil, "disk_usage", lambda _: SimpleNamespace(free=dynamic["free"]))
    monkeypatch.setattr(
        api, "ahead", lambda *_: SimpleNamespace(fixed=1, waiting=dynamic["waiting"])
    )
    count = 0
    original = api._category_counts

    def counted(store: Store, category: str) -> tuple[int, int | None, str | None, int, int, int]:
        nonlocal count
        count += 1
        return original(store, category)

    monkeypatch.setattr(api, "_category_counts", counted)
    client = TestClient(create_app(tmp_path, database, runner=runner), base_url="http://127.0.0.1")
    first = client.get("/api/status").json()
    runner.progress = Progress(2, 4, ())
    dynamic.update(free=90, waiting=0)
    second = client.get("/api/status").json()
    assert (first["backfill"]["done"], second["backfill"]["done"], count) == (1, 2, 3)
    assert (first["free_bytes"], second["free_bytes"]) == (100, 90)
    assert (first["categories"][0]["waiting"], second["categories"][0]["waiting"]) == (2, 0)

    # 子程序在兩次請求之間各提交一次手動期次；兩筆必須落在同一秒。
    script = """
import sys, time
from pathlib import Path
from msa.store import Store
store = Store(Path(sys.argv[1]))
for line in sys.stdin:
    store.add_periods('B649', [(int(line), '2026-01-01', int(sys.argv[2]))])
    print(time.time_ns(), flush=True)
store.close()
"""
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", script, str(database), str(outcome)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    assert process.stdin is not None and process.stdout is not None
    try:
        period = BOUNDARIES["B649"].first + 1
        same_second = False
        for attempt in range(3):
            now = time.time()
            time.sleep(1 - now % 1 + 0.02)
            stamps = []
            for offset in range(2):
                process.stdin.write(f"{period}\n")
                process.stdin.flush()
                stamps.append(int(process.stdout.readline()))
                body = client.get("/api/status").json()
                category = next(item for item in body["categories"] if item["category"] == "B649")
                assert category["periods"] == attempt * 2 + offset + 1
                period += 1
            if stamps[0] // 1_000_000_000 == stamps[1] // 1_000_000_000:
                same_second = True
                break
        assert same_second
        assert count == 3 + 6 * (attempt + 1)
    finally:
        process.stdin.close()
        process.stdout.close()
        assert process.wait(timeout=10) == 0


def test_ranking_and_details_share_bounded_cache_and_refresh_after_backfill(
    tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: Counter[Window] = Counter()
    original = api.rank

    def counted(store: Store, category: str, groups: int, window: Window):
        calls[window] += 1
        return original(store, category, groups, window)

    monkeypatch.setattr(api, "rank", counted)
    client = TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1")
    path = "/api/ranking?category=T539&groups=1&window=300"
    code = code_of(database, "daily539_apart_1bet")
    initial = client.get(path).json()
    assert client.get(path).json() == initial
    detail = client.get(f"/api/strategies/{code}").json()
    assert client.get(f"/api/strategies/{code}").json() == detail
    assert calls[Window.RECENT_300] == 1

    script = """
import sys
from pathlib import Path
from msa.scoring import score_version
from msa.store import State, Store
store = Store(Path(sys.argv[1]))
store.add_periods('T539', [(int(sys.argv[2]), '2026-12-09', int(sys.argv[3]))])
store.add_results(int(sys.argv[4]), [(int(sys.argv[2]), State.COMPLETE, (int(sys.argv[5]),))])
score_version(store, int(sys.argv[4]))
store.close()
"""
    with sqlite3.connect(database) as db:
        (version,) = db.execute(
            "SELECT v.id FROM version v JOIN strategy s ON s.id=v.strategy "
            "WHERE s.code=? AND v.active=1",
            (code,),
        ).fetchone()
    period = BOUNDARIES["T539"].gap_end + 1
    subprocess.run(
        [sys.executable, "-c", script, str(database), str(period),
         str(pack_outcome("T539", [1, 2, 3, 4, 5])), str(version), str(WIN)],
        check=True,
    )  # fmt: skip
    assert client.get(path).json() == initial  # 切換後期次不列入排行
    refreshed = client.get(f"/api/strategies/{code}").json()
    assert refreshed["segments"][-1]["note"] != detail["segments"][-1]["note"]
    assert calls[Window.RECENT_300] == 2


def test_cache_does_not_keep_a_result_computed_during_an_external_commit(database: Path) -> None:
    cache = api._DatabaseCache(database, limit=2)
    calls = 0

    def calculate() -> int:
        nonlocal calls
        calls += 1
        with sqlite3.connect(database) as db:
            (total,) = db.execute("SELECT count(*) FROM period WHERE category='B649'").fetchone()
        if calls == 1:
            script = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("INSERT INTO period(category,period,date,outcome,fingerprint) "
           "VALUES('B649',?,'2026-01-01',1,?)", (int(sys.argv[2]), 'a' * 64))
db.commit()
"""
            subprocess.run(
                [sys.executable, "-c", script, str(database), str(BOUNDARIES["B649"].first + 1)],
                check=True,
            )
        return int(total)

    try:
        assert cache.get(("count",), calculate) == 0
        assert cache.get(("count",), calculate) == 1
        assert cache.get(("count",), calculate) == 1
        assert calls == 2
        cache.get(("other",), lambda: 2)
        cache.get(("third",), lambda: 3)
        assert len(cache.items) == 2
        assert cache.get(("count",), calculate) == 1
        assert calls == 3
    finally:
        cache.close()


def test_levels_cache_refreshes_after_an_external_commit(
    tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def levels(_store: Store, category: str) -> upcoming.Levels:
        nonlocal calls
        calls += 1
        return upcoming.Levels(category, 750, ())

    monkeypatch.setattr(upcoming, "levels", levels)
    client = TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1")
    path = "/api/levels?category=T539"
    assert client.get(path).json() == client.get(path).json()
    assert calls == 1
    script = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("INSERT INTO period(category,period,date,outcome,fingerprint) "
           "VALUES('B649',?,'2026-01-01',1,?)", (int(sys.argv[2]), 'a' * 64))
db.commit()
"""
    subprocess.run(
        [sys.executable, "-c", script, str(database), str(BOUNDARIES["B649"].first + 1)],
        check=True,
    )
    assert client.get(path).status_code == 200
    assert calls == 2


def test_ranking_page_is_the_ranking_function(client: TestClient, database: Path) -> None:
    response = client.get("/api/ranking", params={"category": "T539", "groups": 1, "window": "300"})
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    expected = rank(Store(database, read_only=True), "T539", 1, Window.RECENT_300)
    assert (body["periods"], body["first"], body["last"]) == (300, PERIODS[-300], END)
    assert body["baseline"] == pytest.approx(float(expected.baseline))
    assert [(row["code"], row["rank"], row["successes"]) for row in body["rows"]] == [
        (row.code, row.rank, row.successes) for row in expected.rows
    ]
    assert body["beyond_luck"] == expected.beyond_luck
    assert [row["luck_chance"] for row in body["rows"]] == [
        row.luck_chance for row in expected.rows
    ]
    late = body["rows"][-1]
    assert (late["title"], late["rank"], late["rate"], late["luck_chance"]) == (
        "late",
        None,
        None,
        None,
    )
    assert late["reason"] == "期數不足 290 / 300（暖機 10 期）"


def test_levels_endpoint_serializes_the_guide_and_rejects_unknown_category(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    guide = upcoming.Levels(
        "T539",
        750,
        (upcoming.GroupLevel(5, 2, 0.4, 0.6, 0.2, "T-0001", "alpha", None),),
    )
    monkeypatch.setattr(upcoming, "levels", lambda _store, _category: guide)

    response = client.get("/api/levels?category=T539")
    assert response.status_code == 200
    assert response.json() == {
        "category": "T539",
        "periods": 750,
        "levels": [
            {
                "groups": 5,
                "strategies": 2,
                "baseline": 0.4,
                "expected": 0.6,
                "structure_gain": 0.2,
                "code": "T-0001",
                "title": "alpha",
                "note": None,
            }
        ],
    }
    missing = client.get("/api/levels?category=unknown")
    assert (missing.status_code, missing.json()["detail"]) == (404, "沒有這個類別")


def test_levels_endpoint_requires_750_selection_periods(client: TestClient) -> None:
    response = client.get("/api/levels?category=T539")
    assert response.status_code == 409
    assert "不足以計算" in response.json()["detail"]


def test_strategies_without_a_rank_say_why_everywhere(tmp_path: Path) -> None:
    """參數用到未來資料：排行、詳情與相關策略都看得到成績與原因。"""
    path, name = tmp_path / "store", "t539_biglotto_elite_7bet"
    store = Store(path, create=True)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store.add_periods("T539", [(period, "2026-01-01", outcome) for period in PERIODS])
    win = [(State.COMPLETE, (WIN,))] * 320
    parent = add(store, name, win)
    add(store, f"{name}_layout", win, parent=parent)
    add(store, "daily539_apart_1bet", win)
    store.close()
    client = TestClient(create_app(tmp_path, path), base_url="http://127.0.0.1")
    rows = client.get("/api/ranking?category=T539&groups=1&window=50").json()["rows"]
    barred = [row for row in rows if row["title"].startswith("早期資料七組")]
    assert len(barred) == 2
    page = client.get(f"/api/strategies/{code_of(path, name)}").json()
    for row in [*barred, *(w["result"] for w in page["windows"]), page["related"][0]["result"]]:
        assert (row["rank"], row["rate"]) == (None, 1)
        assert row["reason"].startswith("參數用到未來資料：")
        assert list(scan_text("", row["reason"])) == []


def test_margin_is_the_usual_range_of_luck() -> None:
    assert margin(Fraction(1, 2), 100) == pytest.approx(0.098)
    assert margin(Fraction(1455, 10000), 750) == pytest.approx(0.0252, abs=1e-4)


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"category": "X", "groups": 1, "window": "50"}, 404),
        ({"category": "T539", "groups": 9, "window": "50"}, 404),
        ({"category": "T539", "groups": 1, "window": "7"}, 404),
        ({"category": "T539", "groups": 1, "window": "750"}, 409),  # 挑選期不夠長
    ],
)
def test_impossible_conditions_are_explained(
    client: TestClient, params: dict[str, str | int], status: int
) -> None:
    response = client.get("/api/ranking", params=params)
    assert response.status_code == status
    assert response.json()["detail"]


def test_strategy_page(client: TestClient, database: Path) -> None:
    code = code_of(database, "daily539_apart_1bet")
    body = client.get(f"/api/strategies/{code}").json()
    assert (body["title"], body["groups"], body["about"]) == ("apart", 1, None)
    assert [(item["window"], item["ranked"]) for item in body["windows"]] == [
        ("300", 2), ("50", 2), ("all", 3),
    ]  # fmt: skip
    assert body["windows"][1]["result"]["rank"] == 1
    assert body["windows"][1]["result"]["distinct_groups"] == 1.0
    assert [(item["relation"], item["result"]["title"]) for item in body["related"]] == [
        ("結構版", "apart（結構版）"),
        ("不同組數", "apart"),
    ]
    other = body["related"][1]["result"]
    assert (other["rank"], other["rate"], other["luck_chance"]) == (None, 1.0, None)
    assert other["difference"] == pytest.approx(1 - float(random_chance("T539-1", 2)))
    for item in body["windows"]:
        table = client.get(
            "/api/ranking",
            params={"category": "T539", "groups": 1, "window": item["window"]},
        ).json()
        matched = next(row for row in table["rows"] if row["code"] == code)
        assert item["result"]["luck_chance"] == matched["luck_chance"]
    notes = {item["phase"]: item["note"] for item in body["segments"]}
    assert notes == {
        "挑選期": "完成 320 期",
        "保留期": "封存中，不顯示成績",
        "空窗期": "不計算成績",
        "切換後": "還沒有結果",
    }


def test_curve_counts_from_the_first_scored_period(database: Path) -> None:
    store = Store(database, read_only=True)
    points = curve(store, find(store, code_of(database, "daily539_apart_1bet")))
    assert (points[0].evaluated, points[0].rate) == (CURVE_SKIPS, 0)
    assert (points[-1].period, points[-1].evaluated, points[-1].rate) == (END, 320, Fraction(3, 8))
    assert len({point.evaluated for point in points}) == len(points) <= 120
    single = Fraction(reference.SINGLE["T539-1"], reference.outcomes("T539"))
    assert {point.baseline for point in points} == {single}


def test_records_are_paged_from_new_to_old(client: TestClient, database: Path) -> None:
    code = code_of(database, "t539_biglotto_late_1bet")
    first = client.get(f"/api/strategies/{code}/periods").json()
    assert [row["period"] for row in first["records"]] == PERIODS[:-21:-1]
    assert first["more"]
    row = first["records"][0]
    assert (row["numbers"], row["second"], row["success"]) == ([1, 2, 3, 4, 5], None, True)
    (played,) = row["groups"]
    assert (played["numbers"], played["hits"], played["success"]) == ([1, 2, 30, 31, 32], 2, True)
    last = client.get(f"/api/strategies/{code}/periods", params={"before": PERIODS[5]}).json()
    assert [row["state"] for row in last["records"]] == ["暖機"] * 5
    assert not last["more"]


def test_sealed_periods_stay_hidden(client: TestClient, database: Path) -> None:
    """保留期的實際結果可以存在資料庫，但策略的逐期紀錄不會讀到那裡。"""
    store = Store(database)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    after = BOUNDARIES["T539"].gap_end + 1
    store.add_periods("T539", [(period, "2026-01-01", outcome) for period in range(END + 1, after)])
    # 模擬有人繞過資料庫的保護，把保留期的結果塞進來。
    store.db.execute("DROP TRIGGER result_checked")
    version = find(store, code_of(database, "daily539_apart_1bet")).version
    store.db.execute("INSERT INTO result VALUES(?,?,'暖機',x'')", (version, END + 1))
    store.db.execute(SCHEMA["result_checked"])
    store.close()
    code = code_of(database, "daily539_apart_1bet")
    records = client.get(f"/api/strategies/{code}/periods").json()["records"]
    assert max(row["period"] for row in records) == END
    notes = client.get(f"/api/strategies/{code}").json()["segments"]
    assert notes[0]["note"] == "完成 320 期"


def test_recent_periods_are_marked_and_leave_the_ranking_alone(
    client: TestClient, database: Path
) -> None:
    """切換後的結果看得到、標明事後重算，但排行、走勢與各期間的成績都不變。"""
    code = code_of(database, "daily539_apart_1bet")
    paths = [f"/api/ranking?category=T539&groups=1&window={window}" for window in ("50", "all")]
    before = [client.get(path).json() for path in paths], client.get(f"/api/strategies/{code}")
    store = Store(database)
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    first = BOUNDARIES["T539"].gap_end + 1
    store.add_periods("T539", [(p, "2026-12-09", outcome) for p in range(END + 1, first + 2)])
    version = find(store, code).version
    store.add_results(version, [(first, State.COMPLETE, (WIN,)), (first + 1, State.CLOSED, ())])
    score_version(store, version)
    store.close()

    records = client.get(f"/api/strategies/{code}/periods").json()["records"]
    assert [(row["period"], row["origin"], row["success"]) for row in records[:3]] == [
        (first + 1, "事後重算", None), (first, "事後重算", True),
        (END, None, records[2]["success"]),
    ]  # fmt: skip
    page = client.get(f"/api/strategies/{code}").json()
    note = page["segments"].pop()["note"]
    assert note == "事後重算：完成 1 期、不出組合 1 期，其中達標 1 期。不列入排行"
    known = before[1].json()
    known["segments"].pop()
    assert ([client.get(path).json() for path in paths], page) == (before[0], known)


def test_every_answer_uses_only_approved_wording(client: TestClient, database: Path) -> None:
    code = code_of(database, "t539_biglotto_late_1bet")
    for path in (
        "/api/options", "/api/ranking?category=T539&groups=1&window=50",
        "/api/next?category=T539",
        "/api/previous-result?category=T539", "/api/history?category=T539",
        f"/api/strategies/{code}", f"/api/strategies/{code}/periods", "/api/strategies/none",
    ):  # fmt: skip
        assert list(scan_text(path, client.get(path).text)) == []


def test_missing_or_foreign_database_is_explained(tmp_path: Path) -> None:
    path = tmp_path / "store"
    client = TestClient(create_app(tmp_path, path), base_url="http://127.0.0.1")
    missing = client.get("/api/options")
    assert (missing.status_code, path.exists()) == (404, False)
    assert "還沒有資料" in missing.json()["detail"]
    assert client.get("/api/previous-result?category=B649").status_code == 404
    assert client.get("/api/history?category=B649").status_code == 404
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE other(x)")
    assert client.get("/api/options").status_code == 500


def test_screens_cannot_write(database: Path) -> None:
    store = Store(database, read_only=True)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        store.db.execute("DELETE FROM score")


def test_a_conflict_found_by_another_process_shows_on_the_status_page(database: Path) -> None:
    found = ["T539", END, "2026-12-31", pack_outcome("T539", [6, 7, 8, 9, 10]), "官方網站"]
    store = Store(database)
    content = json.dumps(["T539", END, None, [found], False])
    store.keep_conflicts([("T539", END, content)])
    store.close()
    client = TestClient(create_app(database.parent, database), base_url="http://127.0.0.1")
    (conflict,) = client.get("/api/status").json()["intake"]["conflicts"]
    assert conflict["period"] == END and conflict["options"][0]["numbers"] == [6, 7, 8, 9, 10]


START = "== 2027-01-02 22:00:00 開始\n"


@pytest.mark.parametrize(
    ("text", "result", "reason"),
    [
        (None, "沒有紀錄", "還沒有"),
        ("", "沒有紀錄", "還沒有"),
        (START, "沒有跑完", "只有開始"),
        (START + "== 2027-01-02 22:01:00 結束代碼 0\n" + START, "沒有跑完", "只有開始"),
        (START + "== 2027-01-02 22:01:00 結束代碼 0\n", "成功", "完成"),
        (START + "連不上官方網站。\n== 2027-01-02 22:01:00 結束代碼 1\n", "失敗", "官方網站"),
        # 前一次的訊息不能算在最後一次頭上。
        (
            START + "備份失敗\n== 2027-01-02 22:01:00 結束代碼 1\n"
            + START + "secret\n== 2027-01-02 22:02:00 結束代碼 1\n",
            "失敗",
            "有步驟沒有完成",
        ),
        ("x" * api.NIGHTLY_TAIL + "\n== 2027-01-02 22:01:00 結束代碼 130\n", "失敗", "停止"),
    ],
)  # fmt: skip
def test_status_nightly_update(
    tmp_path: Path, text: str | None, result: str, reason: str
) -> None:  # fmt: skip
    log = tmp_path / "log"
    if text is not None:
        log.write_text(text, encoding="utf-8")
    found = api._nightly_status(log, datetime(2027, 1, 3, tzinfo=TAIWAN))
    assert (found.result, found.overdue) == (result, False)
    assert reason in found.reason and "secret" not in found.reason
    assert list(scan_text("", found.reason)) == []


def test_status_nightly_overdue_after_26_hours(tmp_path: Path, database: Path) -> None:
    log = tmp_path / "log"
    log.write_text(START + "== 2027-01-02 22:01:00 結束代碼 0\n", encoding="utf-8")
    at = datetime(2027, 1, 2, 22, 1, tzinfo=TAIWAN)
    assert not api._nightly_status(log, at + timedelta(hours=26)).overdue
    assert api._nightly_status(log, at + timedelta(hours=26, seconds=1)).overdue
    app = create_app(tmp_path, database, log=log)
    body = TestClient(app, base_url="http://127.0.0.1").get("/api/status").json()
    assert (body["nightly"]["result"], body["nightly"]["at"]) == ("成功", at.isoformat())


def test_status_tracks_only_periods_after_the_switch(
    client: TestClient, database: Path
) -> None:  # fmt: skip
    empty = client.get("/api/status").json()["tracking"][2]
    assert empty == {
        "category": "T539", "periods": 0, "fixed": 0,
        "rate": None, "expected": None, "difference": None,
    }  # fmt: skip
    first = BOUNDARIES["T539"].gap_end + 1
    outcome = pack_outcome("T539", [1, 2, 3, 4, 5])
    store = Store(database)
    store.add_periods("T539", [(p, "2099-01-01", outcome) for p in range(END + 1, first)])
    good = find(store, code_of(database, "daily539_apart_1bet")).version
    other = find(store, code_of(database, "daily539_apart_2bet")).version
    awaited = store.awaited("T539")
    assert awaited is not None
    first = awaited.period  # 日期在很久以後，期號跟著換年
    store.add_ahead(good, awaited, State.COMPLETE, (WIN,))
    store.add_periods("T539", [(p, "2099-01-02", outcome) for p in (first, first + 1)])
    store.add_results(good, [(p, State.COMPLETE, (WIN,)) for p in (first, first + 1)])
    store.add_results(other, [(first, State.COMPLETE, (LOSE, LOSE))])
    score_version(store, good)
    score_version(store, other)
    store.close()
    found = client.get("/api/status").json()["tracking"][2]
    assert (found["periods"], found["fixed"], found["rate"]) == (2, 1, 0.5)
    with sqlite3.connect(database) as db:
        ways = dict(
            db.execute("SELECT version,ways FROM score WHERE period=?", (first,)).fetchall()
        )
    expected = (ways[good] + ways[other]) / 2 / reference.outcomes("T539")
    assert found["expected"] == pytest.approx(expected)
    assert found["difference"] == pytest.approx(0.5 - expected)


def test_status_backup_removed_while_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    new = tmp_path / "msa-20270102-120000.db.gz"
    new.write_bytes(b"new")
    gone = tmp_path / "msa-20270101-120000.db.gz"
    listings = [[gone]]

    class Folder:
        def iterdir(self):
            return listings.pop() if listings else [new]

    monkeypatch.setattr(api.places, "backup_folder", Folder)
    now = datetime(2027, 1, 3, tzinfo=TAIWAN)
    backup, unavailable = api._backup_status(now)
    assert backup is not None and (backup.size, unavailable) == (3, False)
    listings.extend([[gone]] * 3)
    assert api._backup_status(now) == (None, True)


def test_next_api_omits_removed_legacy_fields(client: TestClient) -> None:
    response = client.get("/api/next?category=T539")
    assert response.status_code == 200
    assert {"legacy", "legacy_note"}.isdisjoint(response.json())


def test_the_app_no_longer_reads_the_old_system() -> None:
    code = "import sys, msa.cli; sys.exit(any(m.startswith('msa.legacy') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


@pytest.mark.parametrize("count", [1, 7])
def test_backup_status_count_and_oldest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, count: int
) -> None:
    monkeypatch.setattr(api.places, "backup_folder", lambda: tmp_path)
    for day in range(1, count + 1):
        (tmp_path / f"msa-202701{day:02d}-120000.db.gz").write_bytes(b"x")
    (tmp_path / "msa-old.db.gz").write_bytes(b"ignored")
    found, unavailable = api._backup_status(datetime(2027, 1, 8, tzinfo=TAIWAN))
    assert not unavailable and found is not None
    assert found.count == count
    assert found.oldest == datetime(2027, 1, 1, 12, tzinfo=TAIWAN)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("已另存一份並核對內容。", "已另存並核對"),
        ("另存失敗：secret", "另存失敗"),
        (
            "已另存一份並核對內容。\n清理舊的另存備份失敗：secret",
            "已另存並核對，但舊的另存沒有清掉",
        ),
        ("其他訊息", "沒有另存"),
    ],
)
def test_nightly_copy_result_uses_last_completed_run(
    tmp_path: Path, message: str, expected: str
) -> None:
    log = tmp_path / "log"
    log.write_text(
        START
        + message
        + "\n== 2027-01-02 22:01:00 結束代碼 0\n"
        + START
        + "另存失敗：unfinished secret\n",
        encoding="utf-8",
    )
    found = api._nightly_status(log, datetime(2027, 1, 3, tzinfo=TAIWAN))
    assert found.copy_result == expected
    assert "secret" not in found.model_dump_json()


def _nightly_run(start: str, end: str, output: str = "", code: int = 0) -> str:
    return f"== {start} 開始\n{output}\n== {end} 結束代碼 {code}\n"


def test_nightly_copy_uses_most_recent_result_and_remembers_success(tmp_path: Path) -> None:
    log = tmp_path / "log"
    success_at = datetime(2027, 1, 1, 7, 31, tzinfo=TAIWAN)
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "已另存一份並核對內容。",
        )
        + _nightly_run("2027-01-01 19:00:00", "2027-01-01 19:01:00"),
        encoding="utf-8",
    )

    found = api._nightly_status(log, datetime(2027, 1, 1, 20, tzinfo=TAIWAN))

    assert found.copy_result == "已另存並核對"
    assert found.copy_result_at == success_at
    assert found.copy_last_success_at == success_at
    assert not found.copy_overdue


def test_nightly_copy_failure_then_success_shows_new_success_time(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "另存失敗：fake-copy-destination",
            1,
        )
        + _nightly_run(
            "2027-01-01 19:00:00",
            "2027-01-01 19:01:00",
            "已另存一份並核對內容。",
        ),
        encoding="utf-8",
    )

    found = api._nightly_status(log, datetime(2027, 1, 1, 20, tzinfo=TAIWAN))

    success_at = datetime(2027, 1, 1, 19, 1, tzinfo=TAIWAN)
    assert found.copy_result == "已另存並核對"
    assert found.copy_result_at == success_at
    assert found.copy_last_success_at == success_at
    assert "fake-copy-destination" not in found.model_dump_json()


def test_nightly_copy_failure_keeps_earlier_success_time(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "已另存一份並核對內容。",
        )
        + _nightly_run(
            "2027-01-01 19:00:00",
            "2027-01-01 19:01:00",
            "另存失敗：fake-copy-destination",
            1,
        ),
        encoding="utf-8",
    )

    found = api._nightly_status(log, datetime(2027, 1, 1, 20, tzinfo=TAIWAN))

    assert found.copy_result == "另存失敗"
    assert found.copy_result_at == datetime(2027, 1, 1, 19, 1, tzinfo=TAIWAN)
    assert found.copy_last_success_at == datetime(2027, 1, 1, 7, 31, tzinfo=TAIWAN)
    assert not found.copy_overdue
    assert "fake-copy-destination" not in found.model_dump_json()


def test_nightly_copy_only_failure_and_overdue_success(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "另存失敗：fake-copy-destination",
            1,
        ),
        encoding="utf-8",
    )
    failed = api._nightly_status(log, datetime(2027, 1, 3, 8, tzinfo=TAIWAN))
    assert failed.copy_result == "另存失敗"
    assert failed.copy_result_at == datetime(2027, 1, 1, 7, 31, tzinfo=TAIWAN)
    assert failed.copy_last_success_at is None
    assert not failed.copy_overdue

    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "已另存一份並核對內容。",
        ),
        encoding="utf-8",
    )
    exact = datetime(2027, 1, 3, 7, 31, tzinfo=TAIWAN)
    assert not api._nightly_status(log, exact).copy_overdue
    now = exact + timedelta(seconds=1)
    overdue = api._nightly_status(log, now)
    assert overdue.copy_result == "已另存並核對"
    assert overdue.copy_last_success_at == datetime(2027, 1, 1, 7, 31, tzinfo=TAIWAN)
    assert overdue.copy_overdue


def test_nightly_copy_with_no_copy_and_unfinished_run(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text(
        _nightly_run("2027-01-01 07:30:00", "2027-01-01 07:31:00")
        + "== 2027-01-01 19:00:00 開始\n另存失敗：unfinished fake-copy-destination\n",
        encoding="utf-8",
    )
    found = api._nightly_status(log, datetime(2027, 1, 1, 20, tzinfo=TAIWAN))
    assert found.copy_result == "沒有另存"
    assert found.copy_result_at is None
    assert found.copy_last_success_at is None
    assert not found.copy_overdue
    assert "fake-copy-destination" not in found.model_dump_json()


def test_nightly_copy_searches_six_runs_past_large_backfill_output(tmp_path: Path) -> None:
    log = tmp_path / "log"
    progress = "補算進度：仍在處理資料。\n" * 5000
    assert len(progress.encode("utf-8")) > api.NIGHTLY_TAIL
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "已另存一份並核對內容。",
        )
        + _nightly_run("2027-01-01 19:00:00", "2027-01-01 19:01:00")
        + _nightly_run("2027-01-01 22:00:00", "2027-01-01 22:01:00", progress)
        + _nightly_run("2027-01-02 07:30:00", "2027-01-02 07:31:00")
        + _nightly_run("2027-01-02 19:00:00", "2027-01-02 19:01:00")
        + _nightly_run("2027-01-02 22:00:00", "2027-01-02 22:01:00")
        + "== 2027-01-03 07:30:00 開始\n另存失敗：unfinished fake-copy-destination\n",
        encoding="utf-8",
    )

    found = api._nightly_status(log, datetime(2027, 1, 3, 7, 31, tzinfo=TAIWAN))

    success_at = datetime(2027, 1, 1, 7, 31, tzinfo=TAIWAN)
    assert found.copy_result == "已另存並核對"
    assert found.copy_result_at == success_at
    assert found.copy_last_success_at == success_at
    assert found.result == "沒有跑完"
    assert found.reason == "只有開始、沒有結束：可能還在更新，或中途被中斷。"
    assert "fake-copy-destination" not in found.model_dump_json()


def test_status_api_does_not_expose_copy_destination(tmp_path: Path, database: Path) -> None:
    log = tmp_path / "log"
    log.write_text(
        _nightly_run(
            "2027-01-01 07:30:00",
            "2027-01-01 07:31:00",
            "另存失敗：fake-copy-destination",
            1,
        ),
        encoding="utf-8",
    )
    response = TestClient(create_app(tmp_path, database, log=log), base_url="http://127.0.0.1").get(
        "/api/status"
    )

    assert response.status_code == 200, response.text
    assert response.json()["nightly"]["copy_result"] == "另存失敗"
    assert response.json()["nightly"]["copy_result_at"] == "2027-01-01T07:31:00+08:00"
    assert "fake-copy-destination" not in response.text


def _result_database(path: Path) -> Path:
    store = Store(path, create=True)
    category = "T539"
    previous = BOUNDARIES[category].selection_end
    period = BOUNDARIES[category].gap_end + 1
    outcome = pack_outcome(category, [1, 2, 3, 4, 5])
    played = pack(category, [1, 2, 3, 4, 5])
    store.add_periods(category, [(previous, "2099-01-01", outcome)])
    basis = store.db.execute(
        "SELECT fingerprint FROM period WHERE category=? AND period=?", (category, previous)
    ).fetchone()[0]
    target = Awaited(category, period, "2099-01-02", basis)

    versions = []
    for name, fixed, score in (
        ("fixed_scored_1bet", True, True),
        ("fixed_missing_1bet", True, False),
        ("posthoc_scored_1bet", False, True),
    ):
        strategy = store.add_strategy(category, name, 1)
        version = store.add_version(strategy, "v1", "code", {})
        store.activate(version)
        if fixed:
            store.add_ahead(version, target, State.COMPLETE, (played,))
        versions.append((version, score))

    no_score_strategy = store.add_strategy(category, "no_score_3bet", 3)
    no_score_version = store.add_version(no_score_strategy, "v1", "code", {})
    store.activate(no_score_version)
    store.add_periods(category, [(period, "2099-01-02", outcome)])
    for version, score in versions:
        store.add_results(version, [(period, State.COMPLETE, (played,))])
        if score:
            store.add_scores(version, [(period, "T539-1", True, 42)])
    store.close()
    return path


def test_previous_result_reports_scores_and_counts_fixed_in_advance(tmp_path: Path) -> None:
    database = _result_database(tmp_path / "store")
    with TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1") as client:
        response = client.get("/api/previous-result?category=T539&groups=1")
        empty_group = client.get("/api/previous-result?category=T539&groups=2")
        no_scores = client.get("/api/previous-result?category=T539&groups=3")
        all_groups = client.get("/api/previous-result?category=T539")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == BOUNDARIES["T539"].gap_end + 1
    assert (
        body["strategies"],
        body["successes"],
        body["fixed"],
        body["missing"],
    ) == (
        2,
        2,
        2,
        1,
    )
    assert body["rate"] == 1
    assert body["expected"] == pytest.approx(42 / OUTCOMES["T539"])
    assert body["winners"] == [
        {"code": "T-0001", "title": "fixed scored", "groups": 1},
        {"code": "T-0003", "title": "posthoc scored", "groups": 1},
    ]
    assert body["missing_reasons"] == {
        "有事前固定的組合，但沒有成績": 1,
    }
    assert "T-0003" in response.text

    assert empty_group.status_code == 200
    assert empty_group.json()["strategies"] == 0
    assert empty_group.json()["message"] == "2 組沒有啟用中的策略。"
    assert no_scores.status_code == 200
    assert no_scores.json()["strategies"] == 0
    assert no_scores.json()["rate"] is None
    assert no_scores.json()["expected"] is None
    assert no_scores.json()["message"] == "這一期沒有可用成績。"
    assert all_groups.status_code == 200
    assert all_groups.json()["groups"] is None
    assert (
        all_groups.json()["strategies"],
        all_groups.json()["successes"],
        all_groups.json()["fixed"],
        all_groups.json()["missing"],
    ) == (2, 2, 2, 2)


def test_previous_result_rejects_selection_holdout_and_gap_for_all_categories(
    tmp_path: Path,
) -> None:
    database = tmp_path / "store"
    store = Store(database, create=True)
    outcomes = {
        "B649": pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7),
        "P638": pack_outcome("P638", [1, 2, 3, 4, 5, 6], 2),
        "T539": pack_outcome("T539", [1, 2, 3, 4, 5]),
    }
    requested: list[tuple[str, int]] = []
    for category, bounds in BOUNDARIES.items():
        periods = (bounds.selection_end + 1, bounds.holdout_end, bounds.holdout_end + 1)
        store.add_periods(
            category,
            [(period, "2026-01-01", outcomes[category]) for period in periods],
        )
        requested.extend((category, period) for period in periods)
    store.close()

    with TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1") as client:
        responses = [
            client.get(f"/api/previous-result?category={category}&period={period}")
            for category, period in requested
        ]

    assert len(responses) == 9
    for response in responses:
        assert response.status_code == 400, response.text
        assert response.json() == {"detail": "只提供切換後期次的成績。"}


def test_history_api_pages_and_searches_numbers_without_strategy_data(tmp_path: Path) -> None:
    database = tmp_path / "store"
    store = Store(database, create=True)
    first = BOUNDARIES["B649"].first
    b649 = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    store.add_periods(
        "B649",
        [(period, "2011-01-01", b649) for period in range(first, first + 51)],
    )
    p638_period = BOUNDARIES["P638"].first
    p638 = pack_outcome("P638", [1, 2, 3, 7, 8, 9], 2)
    store.add_periods("P638", [(p638_period, "2011-01-02", p638)])
    store.close()

    with TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1") as client:
        page = client.get("/api/history?category=B649").json()
        older = client.get(f"/api/history?category=B649&before={first + 1}").json()
        found = client.get(f"/api/history?category=P638&period={p638_period}").json()
        missing = client.get(f"/api/history?category=P638&period={p638_period + 100}").json()

    assert len(page["records"]) == 50
    assert page["records"][0]["period"] == first + 50
    assert page["more"] is True
    assert older["records"] == [
        {
            "period": first,
            "date": "2011-01-01",
            "numbers": [1, 2, 3, 4, 5, 6],
            "second": 7,
        }
    ]
    assert found["found"] is True
    assert found["records"][0]["numbers"] == [1, 2, 3, 7, 8, 9]
    assert found["records"][0]["second"] == 2
    assert missing["found"] is False
    assert missing["message"] == f"找不到 P638 第 {p638_period + 100} 期。"
    assert set(page) == {"category", "records", "more", "found", "message"}
