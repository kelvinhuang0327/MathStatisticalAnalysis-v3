"""下期組合頁與系統狀態頁的內容，以及下一期適用的規則。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from msa import places
from msa.api import create_app
from msa.groups import pack, pack_outcome
from msa.periods import BOUNDARIES
from msa.rules import rule_for
from msa.store import State, Store
from msa.wording import scan_text

PERIOD = BOUNDARIES["B649"].gap_end + 6
FIRST, OTHER = [1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]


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
        create_app(tmp_path, tmp_path / "store"),
        base_url="http://127.0.0.1",
    )


def test_next_page(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/next?category=X").status_code == 404
    for category in ("B649", "T539"):
        body = client.get(f"/api/next?category={category}").json()
        assert (body["source"], body["proposals"]) == (None, [])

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

    assert client.get("/api/next?category=B649&groups=99").status_code == 404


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

    with pytest.raises(RuntimeError), places.working("backfill"):
        assert client.get("/api/status").json()["work"] == [
            {"title": places.WORK["backfill"], "running": True}
        ]
        raise RuntimeError
    assert client.get("/api/status").json()["work"] == [
        {"title": places.WORK["backfill"], "running": False}
    ]
