"""畫面用的 API：只讀、用語乾淨，保留期與空窗期不外露。"""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import reference
from msa import api, upcoming
from msa.api import TAIWAN, create_app
from msa.chance import random_chance
from msa.details import CURVE_SKIPS, curve, find
from msa.groups import pack, pack_outcome
from msa.intake import Conflict, Found, Updated
from msa.periods import BOUNDARIES
from msa.ranking import Window, margin, rank
from msa.scoring import score_version
from msa.store import SCHEMA, PendingConflict, PendingOption, State, Store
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
    barred = [row for row in rows if "elite" in row["title"]]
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
    assert (body["title"], body["groups"]) == ("apart", 1)
    assert [(item["window"], item["ranked"]) for item in body["windows"]] == [
        ("300", 2), ("50", 2), ("all", 3),
    ]  # fmt: skip
    assert body["windows"][1]["result"]["rank"] == 1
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
        f"/api/strategies/{code}", f"/api/strategies/{code}/periods", "/api/strategies/none",
    ):  # fmt: skip
        assert list(scan_text(path, client.get(path).text)) == []


def test_missing_or_foreign_database_is_explained(tmp_path: Path) -> None:
    path = tmp_path / "store"
    client = TestClient(create_app(tmp_path, path), base_url="http://127.0.0.1")
    missing = client.get("/api/options")
    assert (missing.status_code, path.exists()) == (404, False)
    assert "還沒有資料" in missing.json()["detail"]
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE other(x)")
    assert client.get("/api/options").status_code == 500


def test_screens_cannot_write(database: Path) -> None:
    store = Store(database, read_only=True)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        store.db.execute("DELETE FROM score")


def test_status_reads_pending_conflicts_from_the_database_argument(
    tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = ("2026-12-31", pack_outcome("T539", [1, 2, 3, 4, 5]))
    option = PendingOption(
        "2026-12-31", pack_outcome("T539", [6, 7, 8, 9, 10]), "官方網站"
    )
    store = Store(database)
    store.remember_conflicts(
        [PendingConflict("T539", END, stored, (option,), True)]
    )
    store.close()

    other_database = tmp_path / "other-store"
    Store(other_database, create=True).close()
    monkeypatch.setattr(api.places, "DATABASE", other_database)

    client = TestClient(create_app(tmp_path, database), base_url="http://127.0.0.1")
    body = client.get("/api/status").json()

    assert body["intake"]["added"] == {}
    assert body["intake"]["conflicts"] == [
        {
            "category": "T539",
            "period": END,
            "fixed": True,
            "options": [
                {
                    "category": "T539",
                    "period": END,
                    "date": "2026-12-31",
                    "numbers": [1, 2, 3, 4, 5],
                    "second": None,
                    "source": "目前使用的",
                },
                {
                    "category": "T539",
                    "period": END,
                    "date": "2026-12-31",
                    "numbers": [6, 7, 8, 9, 10],
                    "second": None,
                    "source": "官方網站",
                },
            ],
        }
    ]


def test_pending_conflicts_block_update_entry_and_backfill_but_allow_choice(
    tmp_path: Path, database: Path
) -> None:
    stored = ("2026-12-31", pack_outcome("T539", [1, 2, 3, 4, 5]))
    candidate = Found("T539", END, "2026-12-31", stored[1], "官方網站")
    conflict = Conflict("T539", END, stored, (candidate,), True)
    second_stored = ("2026-12-30", pack_outcome("T539", [6, 7, 8, 9, 10]))
    second_candidate = Found("T539", END - 1, second_stored[0], second_stored[1], "上傳資料夾")
    second_conflict = Conflict("T539", END - 1, second_stored, (second_candidate,), True)

    class PendingIntake:
        latest = None

        def __init__(self) -> None:
            self.pending = (conflict, second_conflict)
            self.updated = 0
            self.chosen: list[tuple[str, int, tuple[str, int]]] = []

        def pending_conflicts(self) -> tuple[Conflict, ...]:
            return self.pending

        def update(self) -> Updated:
            self.updated += 1
            return Updated({}, self.pending, {}, ())

        def enter(self, _item: Found) -> Updated:
            self.updated += 1
            return Updated({}, self.pending, {}, ())

        def choose(self, category: str, period: int, content: tuple[str, int]) -> Updated:
            self.chosen.append((category, period, content))
            self.pending = tuple(item for item in self.pending if item.period != period)
            return Updated({}, self.pending, {}, ())

    class PendingRunner:
        running = False
        stopping = False
        progress = None
        error = None

        def __init__(self) -> None:
            self.started = 0
            self.closed = 0

        def start(self) -> None:
            self.started += 1

        def close(self) -> None:
            self.closed += 1

    intake = PendingIntake()
    runner = PendingRunner()
    client = TestClient(
        create_app(tmp_path, database, runner=runner, intake=intake),
        base_url="http://127.0.0.1",
    )
    headers = {"X-MSA": "1"}
    content = {
        "category": "T539",
        "period": END,
        "date": stored[0],
        "numbers": [1, 2, 3, 4, 5],
        "second": None,
    }

    update = client.post("/api/update", headers=headers)
    enter = client.post("/api/periods", json=content, headers=headers)
    backfill = client.post("/api/backfill", headers=headers)
    assert [response.status_code for response in (update, enter, backfill)] == [409, 409, 409]
    assert all("尚待處理" in response.json()["detail"] for response in (update, enter, backfill))
    assert intake.updated == 0
    assert runner.started == 0

    chosen = client.post("/api/choices", json=content, headers=headers)
    assert chosen.status_code == 200
    assert intake.chosen == [("T539", END, stored)]
    assert len(chosen.json()["conflicts"]) == 1
    assert runner.started == 0

    second_content = {
        "category": "T539",
        "period": END - 1,
        "date": second_stored[0],
        "numbers": [6, 7, 8, 9, 10],
        "second": None,
    }
    chosen = client.post("/api/choices", json=second_content, headers=headers)
    assert chosen.status_code == 200
    assert not chosen.json()["conflicts"]
    assert runner.started == 1
