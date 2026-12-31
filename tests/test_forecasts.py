"""讀取舊系統的下期組合：只收事前產生、和清單相符的檔案。"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from msa import places
from msa.api import create_app
from msa.groups import pack, pack_outcome
from msa.legacy.forecasts import latest
from msa.periods import BOUNDARIES
from msa.rules import rule_for
from msa.store import State, Store
from msa.upcoming import ForecastError
from msa.wording import scan_text

PERIOD = BOUNDARIES["B649"].gap_end + 6
FIRST, OTHER = [1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]


def rows(*groups: list[int]) -> list[dict[str, Any]]:
    return [{"predicted_numbers": g, "ticket_position": i + 1} for i, g in enumerate(groups)]


def write(path: Path, content: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(content).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def make(folder: Path, period: int = PERIOD, **changes: Any) -> Path:
    """依舊系統的格式做出一期預測。changes 用來改壞共識檔的內容。"""
    target = {"draw_date": "2027-01-01", "draw_number": str(period)}
    stream = "predictions/one.json"
    digest = write(
        folder / stream,
        {
            "schema_version": "b649-operational-prediction-v1", "draw_number": str(period),
            "prediction_temporal_class": "PRE_DRAW", "availability": "AVAILABLE",
            "tickets": rows(OTHER, FIRST)[::-1],
        },
    )  # fmt: skip
    base = folder / "forecasts" / str(period)
    write(
        base / "B649_11_STREAM_EQUAL_WEIGHT_NUMBER_CONSENSUS/1.0.0/final_forecast_payload.json",
        {
            "schema_version": "b649-canonical-forecast-v1", "target_draw": target,
            "target_result_used": False, "max_data_cutoff": {"draw_number": str(period - 1)},
            "scheduled_at": "2027-01-01T20:30:00+08:00", "created_at": "2026-12-29T14:07:12Z",
            "final_recommended_output": rows(FIRST),
            "stream_inputs": [
                dict(strategy_id="test_pair", source_relative_path=stream, source_sha256=digest)
            ],
        } | changes,
    )  # fmt: skip
    write(
        base / "B649_SEALED_GEOMETRY_PORTFOLIO/5.0.0/final_portfolio_payload.json",
        {
            "schema_version": "b649-operational-portfolio-v2", "target_draw": target,
            "target_result_used": False,
            "k5": rows(FIRST, OTHER), "k10": [], "k20": [],
            "k5_status": "COMPLETE", "k10_status": "MISSING", "k20_status": "MISSING",
        },
    )  # fmt: skip
    return folder


def test_reads_the_newest_period(tmp_path: Path) -> None:
    make(tmp_path, PERIOD - 1)
    found = latest("B649", make(tmp_path))
    assert found is not None
    assert (found.period, found.seen_until) == (PERIOD, PERIOD - 1)
    first, other = pack("B649", FIRST), pack("B649", OTHER)
    assert [tuple(item) for item in found.proposals] == [
        ("1 個策略的共識", None, (first,)),
        ("固定的分散排法", None, (first, other)),
        (None, "test_pair", (other, first)),  # 依原本的位置排列
    ]


def test_holdout_periods_are_never_read(tmp_path: Path) -> None:
    """舊資料夾裡也有保留期與空窗期的預測，不能拿來用。"""
    assert latest("B649", tmp_path) is None
    make(tmp_path, BOUNDARIES["B649"].holdout_end)
    make(tmp_path, BOUNDARIES["B649"].gap_end)
    assert latest("B649", tmp_path) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"target_result_used": True},
        {"target_draw": {"draw_number": "1"}},
        {"max_data_cutoff": {"draw_number": str(PERIOD)}},
        {"schema_version": "other"},
        {"final_recommended_output": rows([1, 1, 2, 3, 4, 5])},
        {"stream_inputs": [{"strategy_id": "x"}]},
    ],
)
def test_suspicious_files_are_refused(tmp_path: Path, changes: dict[str, Any]) -> None:
    with pytest.raises(ForecastError):
        latest("B649", make(tmp_path, **changes))


def test_changed_or_missing_files_are_refused(tmp_path: Path) -> None:
    make(tmp_path)
    stream = tmp_path / "predictions/one.json"
    stream.write_bytes(stream.read_bytes() + b" ")
    with pytest.raises(ForecastError, match="不符"):
        latest("B649", tmp_path)
    stream.unlink()
    with pytest.raises(ForecastError, match="無法讀取"):
        latest("B649", tmp_path)


@pytest.mark.parametrize(
    ("category", "period", "rule"),
    [
        ("B649", 103000080, "B649-1"),
        ("B649", 103000081, "B649-2"),
        ("B649", PERIOD, "B649-2"),
        ("P638", 115000100, "P638-1"),
        ("T539", 115000300, "T539-1"),
    ],
)
def test_rule_for_the_next_period(category: str, period: int, rule: str) -> None:
    assert rule_for(category, period) == rule


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    store = Store(tmp_path / "store", create=True)
    store.add_strategy("B649", "test_pair", 2)
    store.close()
    return TestClient(
        create_app(tmp_path, tmp_path / "store", lambda name: latest(name, tmp_path / "old")),
        base_url="http://127.0.0.1",
    )


def test_next_page(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/next?category=X").status_code == 404
    for category in ("B649", "T539"):
        body = client.get(f"/api/next?category={category}").json()
        assert (body["source"], body["proposals"], body["legacy"]) == (None, [], [])

    store = Store(tmp_path / "store")
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    store.add_periods("B649", [(PERIOD - 1, "2099-01-02", outcome)])
    awaited = store.awaited("B649")
    assert awaited is not None
    # 寫入一筆 2 組的組合（沒有 5 組時會預設選 2 組）。
    version = store.add_version(
        store.db.execute("SELECT id FROM strategy WHERE name='test_pair'").fetchone()[0],
        "v1", "code", {},
    )  # fmt: skip
    store.activate(version)
    first, other = pack("B649", FIRST), pack("B649", OTHER)
    store.add_ahead(version, awaited, State.COMPLETE, (other, first))
    store.close()

    # 期號相同：舊系統只保留「固定的分散排法」（2 組），單一策略不再重複列出。
    make(tmp_path / "old", awaited.period, scheduled_at="2099-01-01T20:30:00+08:00")
    response = client.get("/api/next?category=B649")
    assert response.status_code == 200
    assert list(scan_text("/api/next", response.text)) == []
    body = response.json()
    assert (body["source"], body["period"], body["groups"], body["seen_until"]) == (
        "資料庫", awaited.period, 2, PERIOD - 1,
    )  # fmt: skip
    assert body["sizes"] == [{"groups": 2, "strategies": 1}]
    assert body["skipped"] == {}
    (pair,) = body["proposals"]
    assert (pair["title"], pair["code"], pair["numbers"]) == ("test pair", "B-0001", [OTHER, FIRST])
    assert pair["strategies"] == [{"code": "B-0001", "title": "test pair", "reason": None}]
    (spread,) = body["legacy"]
    assert (spread["title"], spread["code"], spread["groups"]) == ("固定的分散排法", None, 2)
    assert spread["structure_gain"] == pytest.approx(spread["expected"] - spread["baseline"])
    assert spread["structure_gain"] > 0

    assert client.get("/api/next?category=B649&groups=99").status_code == 404


def test_damaged_or_mismatched_forecast_keeps_page_working(
    client: TestClient, tmp_path: Path
) -> None:  # fmt: skip
    store = Store(tmp_path / "store")
    outcome = pack_outcome("B649", [1, 2, 3, 4, 5, 6], 7)
    store.add_periods("B649", [(PERIOD - 1, "2099-01-02", outcome)])
    awaited = store.awaited("B649")
    assert awaited is not None
    version = store.add_version(
        store.db.execute("SELECT id FROM strategy WHERE name='test_pair'").fetchone()[0],
        "v1", "code", {},
    )  # fmt: skip
    store.activate(version)
    store.add_ahead(version, awaited, State.COMPLETE, (pack("B649", OTHER), pack("B649", FIRST)))
    store.close()

    make(tmp_path / "old", awaited.period - 1)
    mismatched = client.get("/api/next?category=B649")
    assert mismatched.status_code == 200
    assert mismatched.json()["legacy"] == []
    assert "不同" in mismatched.json()["legacy_note"]

    make(tmp_path / "old", awaited.period, schema_version="other")
    response = client.get("/api/next?category=B649")
    assert response.status_code == 200
    assert response.json()["legacy"] == []
    assert "格式不同" in response.json()["legacy_note"]
    assert len(response.json()["proposals"]) == 1


def test_status_page(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    monkeypatch.setattr(places, "MAIN", tmp_path)
    monkeypatch.setattr(places, "ROOT", tmp_path)
    body = client.get("/api/status").json()
    assert body["work"] == []
    assert body["database_bytes"] == (tmp_path / "store").stat().st_size
    assert body["free_bytes"] > 0
    assert [item["category"] for item in body["categories"]] == ["B649", "P638", "T539"]
    assert body["categories"][0]["last"] is None

    with pytest.raises(RuntimeError), places.working("convert"):
        assert client.get("/api/status").json()["work"] == [
            {"title": places.WORK["convert"], "running": True}
        ]
        raise RuntimeError
    assert client.get("/api/status").json()["work"] == [
        {"title": places.WORK["convert"], "running": False}
    ]
