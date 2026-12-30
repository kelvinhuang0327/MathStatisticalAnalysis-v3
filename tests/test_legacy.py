import hashlib
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from legacy_sample import build
from msa.groups import pack
from msa.legacy import baseline
from msa.legacy.compare import Report, compare
from msa.legacy.database import LegacyDatabase
from msa.legacy.records import ConflictError, Key, Mark, Record
from msa.store import State

ALPHA = {category: Key(category, "alpha", "v1") for category in ("B649", "P638", "T539")}


class Memory:
    """放在記憶體裡的一份結果，可以隨意改動。"""

    def __init__(self, source: LegacyDatabase) -> None:
        self.data = {key: source.results(key) for key in source.strategies()}
        self.actual = {c: source.outcomes(c) for c in ALPHA}

    def strategies(self) -> list[Key]:
        return list(self.data)

    def results(self, key: Key) -> dict[int, Record]:
        return self.data[key]

    def outcomes(self, category: str) -> dict[int, int]:
        return self.actual[category]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return build(tmp_path / "legacy")


def run(path: Path, sql: str, *values: object) -> None:
    with sqlite3.connect(path) as db:
        assert db.execute(sql, values).rowcount > 0


def change_group(path: Path, cell: str, place: int, numbers: str) -> None:
    run(
        path,
        "UPDATE replay_backfill_tickets SET main_numbers_json=? "
        "WHERE cell_identity=? AND ticket_position=?",
        numbers, cell, place,
    )  # fmt: skip


def both_routes(path: Path) -> Report:
    return compare(LegacyDatabase(path), LegacyDatabase(path, "payload"))


def test_old_database_equals_itself(path: Path) -> None:
    report = both_routes(path)
    assert report.same
    assert (report.strategies, report.periods, report.groups) == (3, 4 + 3 + 3, 6 + 4 + 4)


def test_reader_uses_the_final_version_and_merges_identical_copies(path: Path) -> None:
    results = LegacyDatabase(path).results(ALPHA["P638"])
    assert results[114000063] == Record(State.WARMUP)
    assert results[114000064] == Record(
        State.COMPLETE,
        (pack("P638", [1, 2, 10, 11, 12, 13], 1), pack("P638", [20, 21, 22, 23, 24, 25], 8)),
        (Mark(2, True, True), Mark(0, False, False)),
    )


@pytest.mark.parametrize("route", ["table", "payload"])
def test_reader_never_returns_periods_after_the_selection_end(path: Path, route: str) -> None:
    # 保留期的內容改成無法解析；只要有讀到就會出錯。
    run(path, "UPDATE replay_backfill_cells SET payload_json='x' WHERE target_draw_id='115000012'")
    run(path, "UPDATE replay_backfill_tickets SET main_numbers_json='x' "
        "WHERE cell_identity LIKE '%|115000012'")  # fmt: skip
    source = LegacyDatabase(path, route)
    assert max(source.results(ALPHA["B649"])) == max(source.outcomes("B649")) == 115000011
    assert max(source.results(ALPHA["P638"])) == max(source.outcomes("P638")) == 114000065
    assert max(source.results(ALPHA["T539"])) == max(source.outcomes("T539")) == 115000102


def test_reader_cannot_write(path: Path) -> None:
    source = LegacyDatabase(path)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        source._db.execute("DELETE FROM replay_backfill_cells")


def test_copies_with_different_content_are_reported(path: Path) -> None:
    change_group(path, "BIG_LOTTO|alpha|v1|e2|d2|115000009", 1, "[1,2,3,10,11,13]")
    with pytest.raises(ConflictError, match="115000009"):
        LegacyDatabase(path).results(ALPHA["B649"])
    assert both_routes(path).kinds() == {"重複但內容不同": 1}


def test_one_changed_group_in_the_old_database_is_found(path: Path) -> None:
    change_group(path, "DAILY_539|alpha|v1|e2|d1|115000102", 2, "[20,21,22,23,25]")
    report = both_routes(path)
    assert [(d.kind, d.key, d.period, d.detail) for d in report.differences] == [
        ("組合不同", ALPHA["T539"], 115000102, "第 [2] 組")
    ]


def _change(period: int, **fields: object) -> Callable[[Memory], None]:
    def apply(memory: Memory) -> None:
        results = memory.data[ALPHA["B649"]]
        results[period] = results[period]._replace(**fields)

    return apply


GOOD = 115000011
A, B = pack("B649", [1, 2, 3, 10, 11, 12]), pack("B649", [20, 21, 22, 23, 24, 25])
CHANGES: dict[str, Callable[[Memory], object]] = {
    "組合不同": _change(GOOD, groups=(A, pack("B649", [20, 21, 22, 23, 24, 26]))),
    "順序不同": _change(GOOD, groups=(B, A)),
    "組數不同": _change(GOOD, groups=(A,)),
    "命中不同": _change(GOOD, marks=(Mark(3, False, False), Mark(0, False, False))),
    "狀態不同": _change(115000008, state=State.FAILED),
    "少了期數": lambda m: m.data[ALPHA["B649"]].pop(115000010),
    "多了期數": lambda m: m.data[ALPHA["B649"]].update({115000007: Record(State.WARMUP)}),
    "少了策略": lambda m: m.data.pop(ALPHA["T539"]),
    "多了策略": lambda m: m.data.update({Key("T539", "beta", "v1"): {}}),
    "實際結果不同": lambda m: m.actual["P638"].update({114000065: 1}),
}


@pytest.mark.parametrize("kind", CHANGES)
def test_every_kind_of_change_is_found_exactly_once(path: Path, kind: str) -> None:
    old = LegacyDatabase(path)
    new = Memory(old)
    assert compare(old, new).same
    CHANGES[kind](new)
    assert compare(old, new).kinds() == {kind: 1}


def test_comparing_nothing_is_not_a_pass(path: Path) -> None:
    assert not compare(LegacyDatabase(path), LegacyDatabase(path), []).same


def test_baseline_stops_when_the_old_database_changes(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = path.read_bytes()
    pinned = {
        "bytes": len(data),
        "change_counter": int.from_bytes(data[24:28]),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    monkeypatch.setitem(baseline.BASELINE, "database", pinned)
    baseline.check(path, full=True)

    run(path, "UPDATE replay_backfill_cells SET execution_status='FAILED'")
    with pytest.raises(baseline.BaselineError, match="change_counter"):
        baseline.check(path)
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    baseline.check(path)
    with pytest.raises(baseline.BaselineError, match="sha256"):
        baseline.check(path, full=True)
