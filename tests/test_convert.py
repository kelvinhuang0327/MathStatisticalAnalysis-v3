import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from legacy_sample import PERIODS, activate, add_cell, build
from msa.legacy.compare import compare
from msa.legacy.convert import convert
from msa.legacy.converted import ConvertedDatabase
from msa.legacy.database import LegacyDatabase
from msa.legacy.records import Key, Record
from msa.store import State, Store

T539 = PERIODS["DAILY_539"]
SELECTED = T539[:3]  # 最後一期在保留期


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return build(tmp_path / "legacy")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "store", create=True)


def add(
    path: Path, strategy: str, statuses: list[str], *, version: str = "v1", counts: str = "2222"
) -> None:
    """在 T539 加一個策略；statuses 依序是每一期的狀態，counts 是每一期的組數。"""
    with sqlite3.connect(path) as db:
        activate(db, "DAILY_539", strategy, "e1", version)
        for period, status, count in zip(T539, statuses, counts, strict=False):
            add_cell(db, "DAILY_539", strategy, "e1", "d1", period, status, version, int(count))


def differences(path: Path, store: Store) -> list[tuple[str, str]]:
    report = compare(LegacyDatabase(path), ConvertedDatabase(store))
    assert report.groups > 0
    return [(d.kind, d.key if isinstance(d.key, str) else d.key.name) for d in report.differences]


def dump(store: Store) -> list[str]:
    return list(store.db.iterdump())


def test_everything_in_the_selection_phase_is_converted_and_nothing_later(
    path: Path, store: Store
) -> None:
    seen: list[tuple[int, int]] = []
    assert convert(path, store, progress=lambda done, total: seen.append((done, total))) == 3
    assert seen == [(1, 3), (2, 3), (3, 3)]
    assert differences(path, store) == []
    assert store.db.execute("SELECT DISTINCT phase FROM period").fetchall() == [("挑選期",)]
    assert store.db.execute(
        "SELECT count(*) FROM result r JOIN version v ON v.id=r.version "
        "JOIN strategy s ON s.id=v.strategy LEFT JOIN period p "
        "ON p.category=s.category AND p.period=r.period WHERE p.phase IS NOT '挑選期'"
    ).fetchone() == (0,)
    # 每一個完成的期數都有成績，其他狀態都沒有。
    assert store.db.execute(
        "SELECT count(*),sum(r.state='完成'),sum(c.success IS NOT NULL) FROM result r "
        "LEFT JOIN score c USING(version,period)"
    ).fetchone() == (10, 7, 7)


def test_running_again_changes_nothing(path: Path, store: Store) -> None:
    convert(path, store)
    before = dump(store)
    assert convert(path, store) == 0
    assert dump(store) == before


def test_an_interrupted_conversion_continues_where_it_stopped(
    path: Path, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = Store(tmp_path / "whole", create=True)
    convert(path, whole)

    original: Callable[..., None] = store.add_scores
    calls = 0

    def stop_in_the_second_strategy(*args: object) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        original(*args)

    monkeypatch.setattr(store, "add_scores", stop_in_the_second_strategy)
    with pytest.raises(KeyboardInterrupt):
        convert(path, store)
    # 第一個完整保留，寫到一半的第二個完全不存在。
    assert store.db.execute("SELECT count(*) FROM version").fetchone() == (1,)
    assert store.db.execute("SELECT count(DISTINCT version) FROM result").fetchone() == (1,)
    monkeypatch.undo()
    assert convert(path, store) == 2
    assert dump(store) == dump(whole)


def test_layout_points_to_its_mother(path: Path, store: Store) -> None:
    add(path, "zeta", ["COMPLETE"] * 4)
    # 名稱排在母策略前面，也要等母策略先轉。
    add(path, "beta_layout", ["COMPLETE"] * 4, version="v1+layout_v1")
    add(path, "beta", ["COMPLETE"] * 4)
    add(path, "orphan_layout", ["COMPLETE"] * 4, version="v1+layout_v1")
    # 排法版本自己另外編版本號。
    add(path, "zeta_layout", ["COMPLETE"] * 4, version="v9")
    convert(path, store)
    mothers = store.db.execute(
        "SELECT s.name,m.name FROM version v JOIN strategy s ON s.id=v.strategy "
        "LEFT JOIN version p ON p.id=v.parent LEFT JOIN strategy m ON m.id=p.strategy "
        "WHERE s.category='T539' ORDER BY s.name"
    ).fetchall()
    assert mothers == [
        ("alpha", None), ("beta", None), ("beta_layout", "beta"), ("orphan_layout", None),
        ("zeta", None), ("zeta_layout", "zeta"),
    ]  # fmt: skip
    assert differences(path, store) == []


def test_a_layout_cannot_be_converted_without_its_mother(path: Path, store: Store) -> None:
    add(path, "beta", ["COMPLETE"] * 4)
    add(path, "beta_layout", ["COMPLETE"] * 4, version="v1+layout_v1")
    layout = Key("T539", "beta_layout", "v1+layout_v1")
    with pytest.raises(ValueError, match="母策略還沒轉入"):
        convert(path, store, [layout])
    assert convert(path, store, [layout, Key("T539", "beta", "v1")]) == 2


def test_periods_with_another_group_count_keep_only_their_state(path: Path, store: Store) -> None:
    add(path, "uneven", ["COMPLETE"] * 4, counts="1222")
    convert(path, store)
    key = Key("T539", "uneven", "v1")
    converted = ConvertedDatabase(store)
    assert converted.results(key)[SELECTED[0]] == Record(State.UNEVEN)
    report = compare(LegacyDatabase(path), converted)
    assert report.same and report.uneven == 1

    class Mislabeled(ConvertedDatabase):
        """把組數正常的一期也標成「組數不同」：比對必須抓到。"""

        def results(self, key: Key) -> dict[int, Record]:
            return super().results(key) | {SELECTED[2]: Record(State.UNEVEN)}

    report = compare(LegacyDatabase(path), Mislabeled(store), [key])
    assert (report.uneven, report.kinds()) == (1, {"狀態不同": 1, "組數不同": 1})


def test_the_most_common_group_count_is_kept_even_when_it_is_smaller(
    path: Path, store: Store
) -> None:
    add(path, "uneven", ["COMPLETE"] * 4, counts="1121")
    convert(path, store)
    assert store.db.execute("SELECT groups FROM strategy WHERE name='uneven'").fetchone() == (1,)
    report = compare(LegacyDatabase(path), ConvertedDatabase(store))
    assert report.same and report.uneven == 1


def test_a_failed_period_must_not_be_reported_as_another_group_count(
    path: Path, store: Store
) -> None:
    add(path, "sometimes", ["COMPLETE", "FAILED", "COMPLETE"])
    convert(path, store)
    key = Key("T539", "sometimes", "v1")

    class Mislabeled(ConvertedDatabase):
        def results(self, key: Key) -> dict[int, Record]:
            return super().results(key) | {SELECTED[1]: Record(State.UNEVEN)}

    report = compare(LegacyDatabase(path), Mislabeled(store), [key])
    assert (report.uneven, report.kinds()) == (0, {"狀態不同": 1})


def test_only_the_fuller_of_two_active_versions_stays_active(path: Path, store: Store) -> None:
    add(path, "twice", ["COMPLETE", "COMPLETE", "FAILED"], version="v1")
    add(path, "twice", ["FAILED", "FAILED", "COMPLETE"], version="v2")
    add(path, "later", ["FAILED", "FAILED", "COMPLETE"], version="v1")
    add(path, "later", ["COMPLETE", "COMPLETE", "FAILED"], version="v2")
    convert(path, store)
    active = store.db.execute(
        "SELECT s.name,v.label FROM version v JOIN strategy s ON s.id=v.strategy "
        "WHERE v.active=1 AND s.name IN ('twice','later') ORDER BY s.name"
    ).fetchall()
    assert active == [("later", "v2"), ("twice", "v1")]
    assert differences(path, store) == []


def test_a_strategy_that_never_completed_keeps_its_declared_group_count(
    path: Path, store: Store
) -> None:
    add(path, "never", ["FAILED"] * 4)
    convert(path, store)
    assert store.db.execute("SELECT groups FROM strategy WHERE name='never'").fetchone() == (2,)
    assert differences(path, store) == []


def test_an_unknown_state_stops_the_conversion(path: Path, store: Store) -> None:
    add(path, "strange", ["PARTIAL"] * 4)
    with pytest.raises(KeyError, match="PARTIAL"):
        convert(path, store)


def test_a_score_that_disagrees_with_its_groups_is_found(path: Path, store: Store) -> None:
    convert(path, store)
    store.db.execute("DROP TRIGGER score_fixed")
    store.db.execute(
        "UPDATE score SET success=1-success WHERE version=1 AND period=?", (115000011,)
    )
    with pytest.raises(ValueError, match="115000011 期的成績和組合不符"):
        compare(LegacyDatabase(path), ConvertedDatabase(store))


def test_a_result_changed_after_conversion_is_found(path: Path, store: Store) -> None:
    convert(path, store)
    store.db.execute("DROP TRIGGER result_fixed")
    changed = store.db.execute(
        "UPDATE result SET groups=CAST(substr(groups,9)||substr(groups,1,8) AS BLOB) "
        "WHERE state='完成' AND version=3 AND period=?",
        (115000102,),
    )
    assert changed.rowcount == 1
    assert differences(path, store) == [("順序不同", "alpha")]
