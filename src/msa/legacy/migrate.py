"""把舊正式庫全部轉進新資料庫。核對與比對全部通過，才會放到正式位置。"""

import shutil
import signal
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from msa import places
from msa.legacy import baseline
from msa.legacy.compare import Report, compare_catalog, compare_strategy
from msa.legacy.convert import MAX_WORKERS, convert
from msa.legacy.converted import ConvertedDatabase
from msa.legacy.database import LegacyDatabase
from msa.legacy.records import Key
from msa.periods import Phase
from msa.store import Store

NEEDED_BYTES = 1_000_000_000
SHOWN_DIFFERENCES = 20


class MigrationError(Exception):
    """轉換不能繼續，訊息直接顯示給使用者。"""


def _progress(label: str, every: float = 10) -> Callable[[int, int], None]:
    started = shown = time.monotonic()

    def show(done: int, total: int) -> None:
        nonlocal shown
        now = time.monotonic()
        if done == total or now - shown >= every:
            shown = now
            print(f"  {label} {done} / {total}（{now - started:.0f} 秒）", flush=True)

    return show


_sources: tuple[LegacyDatabase, ConvertedDatabase]


def _start_worker(source: Path, draft: Path) -> None:
    global _sources
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # 按 Ctrl+C 時立刻結束，不印錯誤
    _sources = (LegacyDatabase(source), ConvertedDatabase(Store(draft)))


def _compare_in_worker(key: Key) -> Report:
    return compare_strategy(*_sources, key)


def _compare_all(source: Path, draft: Path, progress: Callable[[int, int], None]) -> Report:
    legacy, store = LegacyDatabase(source), Store(draft)
    keys = legacy.strategies()
    report = compare_catalog(legacy, ConvertedDatabase(store))
    store.close()
    if report.differences:
        return report  # 策略清單就不同，不必再逐組比
    with ProcessPoolExecutor(
        MAX_WORKERS, initializer=_start_worker, initargs=(source, draft)
    ) as pool:
        for done, part in enumerate(pool.map(_compare_in_worker, keys), start=1):
            report.add(part)
            progress(done, len(keys))
    return report


def _check_draft(store: Store) -> None:
    (health,) = store.db.execute("PRAGMA integrity_check").fetchone()
    (outside,) = store.db.execute(
        "SELECT count(*) FROM period WHERE phase<>?", (Phase.SELECTION,)
    ).fetchone()
    (loose,) = store.db.execute(
        "SELECT count(*) FROM result r JOIN version v ON v.id=r.version "
        "JOIN strategy s ON s.id=v.strategy WHERE NOT EXISTS"
        "(SELECT 1 FROM period p WHERE p.category=s.category AND p.period=r.period)"
    ).fetchone()
    if (health, outside, loose) != ("ok", 0, 0):
        raise MigrationError(
            f"新資料庫沒有通過檢查：{health}，挑選期以外的期次 {outside}，找不到期次的結果 {loose}"
        )


def _open_draft(draft: Path) -> Store:
    if draft.exists() and draft.stat().st_size == 0:
        draft.unlink()  # 上次剛建立檔案就中斷，裡面沒有東西
    return Store(draft, create=not draft.exists())


def migrate(source: Path) -> Report:
    if places.DATABASE.exists():
        raise MigrationError("已經有正式資料庫，不會重轉或覆蓋。")
    if not source.is_file():
        raise MigrationError("找不到舊正式庫，請確認路徑。")
    with places.working("convert") as folder:
        if shutil.disk_usage(folder).free < NEEDED_BYTES:
            raise MigrationError("可用空間不到 1 GB，請先騰出空間。")
        print("1/4 核對舊正式庫的雜湊", flush=True)
        baseline.check(source, full=True)

        print("2/4 轉換（中斷後重新執行會接續）", flush=True)
        draft = folder / "msa.db"
        store = _open_draft(draft)
        convert(source, store, progress=_progress("已轉入"))

        print("3/4 逐組比對", flush=True)
        report = _compare_all(source, draft, _progress("已比對"))
        if not report.same:
            for difference in report.differences[:SHOWN_DIFFERENCES]:
                print(f"  {difference.kind}：{difference.key} {difference.period or ''}")
            raise MigrationError(f"新舊結果不同，沒有啟用新資料庫：{report.kinds()}")

        print("4/4 檢查新資料庫，並再核對一次舊正式庫", flush=True)
        _check_draft(store)
        store.close()
        baseline.check(source, full=True)
        places.publish(draft)
    print(
        f"完成：{report.strategies:,} 個策略版本、{report.periods:,} 期、{report.groups:,} 組，"
        f"差異 0；另有 {report.uneven:,} 期組數不同，只留狀態。"
        f"檔案 {places.DATABASE.stat().st_size / 1e6:,.0f} MB",
        flush=True,
    )
    return report
