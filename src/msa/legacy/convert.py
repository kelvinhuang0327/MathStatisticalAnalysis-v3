"""把舊正式庫的結果轉進新資料庫。只轉挑選期。

- 每個策略一次寫完：版本、結果、成績同時成立，中斷後重跑會從下一個策略繼續。
- 最多 4 個程序讀取與計算，只由主程序寫入。
"""

import signal
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

from msa.legacy.database import LegacyDatabase
from msa.legacy.records import Key, Record
from msa.scoring import KnownShapes, score_periods
from msa.store import Result, Score, State, Store

MAX_WORKERS = 4
MAX_WAITING = 64  # 有的策略要算好幾分鐘，先多算後面的，其他程序才不會閒著
type Periods = Mapping[str, Mapping[int, tuple[str, int]]]


class Prepared(NamedTuple):
    key: Key
    groups: int
    results: list[Result]
    scores: list[Score]


def usual_groups(results: Mapping[int, Record]) -> int | None:
    """最常見的組數；一樣多時取較大的。沒有任何一期完成時是 None。"""
    sizes = Counter(len(record.groups) for record in results.values() if record.groups)
    return max(sizes, key=lambda size: (sizes[size], size)) if sizes else None


def prepare(
    legacy: LegacyDatabase, key: Key, periods: Mapping[int, tuple[str, int]], known: KnownShapes
) -> Prepared:
    records = legacy.results(key)
    groups = usual_groups(records) or legacy.declared_groups(key)
    results: list[Result] = [
        (period, State.UNEVEN, ())
        if record.groups and len(record.groups) != groups
        else (period, record.state, record.groups)
        for period, record in sorted(records.items())
    ]
    played = [(period, chosen) for period, state, chosen in results if state is State.COMPLETE]
    return Prepared(key, groups, results, score_periods(periods, played, known))


_worker: tuple[LegacyDatabase, Periods, KnownShapes]


def _start_worker(path: Path, periods: Periods) -> None:
    global _worker
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # 按 Ctrl+C 時立刻結束，不印錯誤
    _worker = (LegacyDatabase(path), periods, {})


def _prepare_in_worker(key: Key) -> Prepared:
    legacy, periods, known = _worker
    return prepare(legacy, key, periods[key.category], known)


def _prepare_all(
    path: Path, keys: Sequence[Key], periods: Periods, workers: int
) -> Iterator[Prepared]:
    """依 keys 的順序交出結果，策略代號才會每次都相同。先算好的數量有上限，不會占滿記憶體。"""
    pool = ProcessPoolExecutor(workers, initializer=_start_worker, initargs=(path, periods))
    try:
        waiting = [pool.submit(_prepare_in_worker, key) for key in keys[:MAX_WAITING]]
        for key in keys[MAX_WAITING:]:
            yield waiting.pop(0).result()
            waiting.append(pool.submit(_prepare_in_worker, key))
        for task in waiting:
            yield task.result()
    finally:
        pool.shutdown(cancel_futures=True)


def _version_of(store: Store, key: Key) -> int | None:
    found = store.db.execute(
        "SELECT v.id FROM version v JOIN strategy s ON s.id=v.strategy "
        "WHERE s.category=? AND s.name=? AND v.label=?",
        key,
    ).fetchone()
    return int(found[0]) if found else None


def _write(store: Store, legacy: LegacyDatabase, prepared: Prepared) -> None:
    key = prepared.key
    mother = legacy.mother_of(key)
    parent = _version_of(store, mother) if mother else None
    if mother and parent is None:
        raise ValueError(f"{key.name} 的母策略還沒轉入")
    with store.writing():
        strategy = store.add_strategy(key.category, key.name, prepared.groups)
        version = store.add_version(
            strategy, key.version, legacy.execution(key), {}, parent=parent
        )  # fmt: skip
        store.add_results(version, prepared.results)
        store.add_scores(version, prepared.scores)
        # 舊系統允許同一策略同時啟用兩個版本；新庫只啟用完成期數最多的那個。
        (best,) = store.db.execute(
            "SELECT v.id FROM version v LEFT JOIN result r ON r.version=v.id AND r.state=? "
            "WHERE v.strategy=? GROUP BY v.id ORDER BY count(r.period) DESC,v.id LIMIT 1",
            (State.COMPLETE, strategy),
        ).fetchone()
        store.activate(best)


def convert(
    path: Path, store: Store, keys: Iterable[Key] | None = None, *,
    workers: int = MAX_WORKERS, progress: Callable[[int, int], None] = lambda done, total: None,
) -> int:  # fmt: skip
    """轉入指定的策略（預設全部），回傳這次轉入幾個。已經轉過的會略過。"""
    legacy = LegacyDatabase(path)
    chosen = legacy.strategies() if keys is None else sorted(set(keys))
    categories = sorted({key.category for key in chosen})
    for category in categories:
        dates, outcomes = legacy.dates(category), legacy.outcomes(category)
        store.add_periods(category, [(p, dates[p], outcomes[p]) for p in sorted(outcomes)])
    periods = {
        category: {
            period: (rule, outcome)
            for period, rule, outcome in store.db.execute(
                "SELECT period,rule,outcome FROM period WHERE category=?", (category,)
            )
        }
        for category in categories
    }
    # chosen 依名稱排序；排法版本的名稱是母策略加上結尾，所以母策略一定先轉。
    waiting = [key for key in chosen if _version_of(store, key) is None]
    if not waiting:
        return 0
    prepared = _prepare_all(path, waiting, periods, min(workers, MAX_WORKERS))
    for done, item in enumerate(prepared, start=1):
        _write(store, legacy, item)
        progress(done, len(waiting))
    return len(waiting)
