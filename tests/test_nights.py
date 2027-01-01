"""連續多天、每天三次的自動更新：含跨年、春節加開、故障與接續，並驗證五項不變量。"""

import gzip
import io
import json
import re
import shutil
from collections.abc import Iterator
from contextlib import (
    AbstractContextManager,
    closing,
    contextmanager,
    redirect_stderr,
    redirect_stdout,
)
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError

import pytest

from msa import CATEGORIES, backfill, backup, cli, intake, notify, places, upcoming
from msa import store as store_mod
from msa.backfill import ahead, missing
from msa.groups import SHAPES, pack_outcome
from msa.intake import Intake
from msa.periods import BOUNDARIES, SEALED
from msa.store import FIXED_AHEAD, Store
from msa.strategies import find

TAIPEI = timezone(timedelta(hours=8))
STRATEGIES = {
    "B649": ("research_biglotto_fixed_best_known_layout_k11_r1",),
    "P638": ("research_power_fixed_best_known_layout_k10_r1",),
    "T539": (
        "t539_biglotto_smart_2bet",
        "t539_biglotto_smart_2bet_layout",
    ),
}
HISTORY_COUNT = 10


def _numbers(category: str, index: int) -> list[int]:
    shape = SHAPES[category]
    numbers = [(index * 5 + k * 6) % shape.pool + 1 for k in range(shape.size)]
    if category != "T539":
        numbers.append(next(x for x in range(1, 9) if x not in numbers))
    return numbers


def _pack_row(category: str, period: int, day: str, numbers: list[int]) -> tuple[int, str, int]:
    size = SHAPES[category].size
    second = numbers[size] if len(numbers) > size else None
    return period, day, pack_outcome(category, numbers[:size], second)


class _Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self, tz: Any = None) -> datetime:
        return self.moment.astimezone(UTC) if tz is None else self.moment.astimezone(tz)

    def today(self) -> date:
        return self.moment.astimezone(TAIPEI).date()


class _FakeSite:
    def __init__(
        self,
        history: dict[str, list[tuple[int, str, list[int]]]],
        future: dict[str, list[tuple[int, str, list[int]]]],
    ) -> None:
        self.history = history
        self.future = future
        self.today = ""
        self.offline = False

    def __call__(self, url: str) -> bytes:
        if self.offline:
            raise URLError("offline")
        endpoint = url.split("/")[-1].partition("?")[0]
        category, key = {
            "Lotto649Result": ("B649", "lotto649Res"),
            "SuperLotto638Result": ("P638", "superLotto638Res"),
            "Daily539Result": ("T539", "daily539Res"),
        }[endpoint]
        page, size = map(int, re.findall(r"page\w+=(\d+)", url))
        rows = list(self.history[category]) + [
            row for row in self.future[category] if row[1] <= self.today
        ]
        newest = rows[::-1][(page - 1) * size : page * size]
        listed = [
            {"period": p, "lotteryDate": f"{day}T00:00:00", "drawNumberSize": nums}
            for p, day, nums in newest
        ]
        return json.dumps({"rtCode": 0, "content": {key: listed}}).encode()


@contextmanager
def _night_env(
    root: Path, clock: _Clock, site: _FakeSite, monkeypatch: pytest.MonkeyPatch
) -> Iterator[list[tuple[str, str]]]:
    notices: list[tuple[str, str]] = []

    class FakeDate(date):
        @classmethod
        def today(cls) -> date:
            return clock.today()

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return clock.now(tz)

    def capture(command: list[str], **_: Any) -> None:
        notices.append((command[-2], command[-1]))

    original = Store.__init__

    def opened(self: Store, *args: Any, **kwargs: Any) -> None:
        # 資料庫也用模擬的時間，日期才能固定；截止時間的檢查照常執行。
        original(self, *args, **kwargs)
        self.db.create_function("unixepoch", 0, lambda: int(clock.now(UTC).timestamp()))

    with monkeypatch.context() as patch:
        patch.setattr(places, "ROOT", root)
        patch.setattr(places, "MAIN", root)
        patch.setattr(places, "DATABASE", root / "data" / "msa.db")
        patch.setattr(places, "UPLOAD", root / "data" / "upload")
        patch.setattr(backfill, "WORKERS", 1)
        patch.setattr(backfill, "NEEDED_BYTES", 0)
        patch.setattr(backfill, "ADDED", dict.fromkeys(CATEGORIES, ()))
        patch.setattr(intake, "date", FakeDate)
        patch.setattr(store_mod, "datetime", FakeDateTime)
        patch.setattr(backup, "datetime", FakeDateTime)
        patch.setattr(upcoming, "datetime", FakeDateTime)
        patch.setattr(cli, "Intake", lambda: Intake(site))
        patch.setattr(Store, "__init__", opened)
        patch.setenv("XPC_SERVICE_NAME", notify.NIGHTLY_SERVICE)
        patch.delenv("MSA_BACKUP_COPY", raising=False)
        patch.setattr(notify.subprocess, "run", capture)
        yield notices


def _snapshot(
    db_path: Path,
) -> tuple[
    dict[tuple[int, int], tuple[str, bytes]],
    dict[tuple[int, int], tuple[str, int, int]],
    dict[str, set[int]],
]:
    with closing(Store(db_path, read_only=True)) as store:
        results = {
            (int(v), int(p)): (str(st), bytes(g))
            for v, p, st, g in store.db.execute("SELECT version, period, state, groups FROM result")
        }
        scores = {
            (int(v), int(p)): (str(r), int(ok), int(w))
            for v, p, r, ok, w in store.db.execute(
                "SELECT version, period, rule, success, ways FROM score"
            )
        }
        periods = {
            cat: {
                int(p)
                for (p,) in store.db.execute("SELECT period FROM period WHERE category=?", (cat,))
            }
            for cat in CATEGORIES
        }
    return results, scores, periods


def _run_update() -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        rc = cli._update_with_notification()
    return rc, buf.getvalue()


def _assert_night_ok(
    root: Path,
    rc: int,
    output: str,
    before_res: dict[tuple[int, int], tuple[str, bytes]],
    before_sco: dict[tuple[int, int], tuple[str, int, int]],
    before_periods: dict[str, set[int]],
) -> None:
    db_path = root / "data" / "msa.db"
    assert rc == 0, output
    assert "重算的結果和存好的不同" not in output
    assert "重算的組合和事前固定的不同" not in output

    sealed_sql = ",".join(f"'{phase}'" for phase in sorted(SEALED))
    with closing(Store(db_path, read_only=True)) as store:
        # 3a: 缺期 0
        assert sum(missing(store, cat) for cat in CATEGORIES) == 0
        # 3b: 每個類別下一期所有啟用策略已事前固定
        for cat in CATEGORIES:
            found = ahead(store, cat)
            assert found is not None
            assert (found.fixed, found.waiting) == (found.strategies, 0)
        # 3c: 新一期存下的結果與事前固定的完全相同
        for cat in CATEGORIES:
            current = {
                int(p)
                for (p,) in store.db.execute("SELECT period FROM period WHERE category=?", (cat,))
            }
            for period in sorted(current - before_periods[cat]):
                rows = store.db.execute(
                    f"SELECT {FIXED_AHEAD} FROM result r "
                    "JOIN version v ON v.id=r.version "
                    "JOIN strategy s ON s.id=v.strategy "
                    "JOIN period p ON p.category=s.category AND p.period=r.period "
                    "WHERE s.category=? AND r.period=? AND v.active=1",
                    (cat, period),
                ).fetchall()
                assert rows and all(row[0] == 1 for row in rows)
        # 3d: 以前的結果與成績不變；保留期與空窗期為 0
        after_res, after_sco, _ = _snapshot(db_path)
        for key, val in before_res.items():
            assert after_res.get(key) == val
        for key, val in before_sco.items():
            assert after_sco.get(key) == val
        for table in ("result", "score", "ahead"):
            (sealed_count,) = store.db.execute(
                f"SELECT count(*) FROM {table} t "
                "JOIN version v ON v.id=t.version "
                "JOIN strategy s ON s.id=v.strategy "
                "JOIN period p ON p.category=s.category AND p.period=t.period "
                f"WHERE p.phase IN ({sealed_sql})"
            ).fetchone()
            assert sealed_count == 0

    # 3e: 備份解開後與資料庫相同
    latest = backup.latest_backup(root / "data" / "backup")
    assert latest is not None
    restored = root / "_verify_restore.db"
    try:
        with gzip.open(latest, "rb") as src, restored.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        backup.verify_equal(db_path, restored)
    finally:
        restored.unlink(missing_ok=True)


@pytest.mark.parametrize(
    "start", [date(2026, 12, 28), date(2027, 2, 1)], ids=["new-year", "lunar-new-year"]
)
def test_twelve_days_with_extra_draws_and_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: date
) -> None:
    """連跑 12 天、每天 07:30、19:00、22:00：含加開，以及 1 次 22:00 斷線後隔天早上接續。"""
    (tmp_path / "data" / "upload").mkdir(parents=True)
    db_path = tmp_path / "data" / "msa.db"
    history: dict[str, list[tuple[int, str, list[int]]]] = {}
    future: dict[str, list[tuple[int, str, list[int]]]] = {cat: [] for cat in CATEGORIES}

    store = Store(db_path, create=True)
    for cat in CATEGORIES:
        bounds = BOUNDARIES[cat]
        # 挑選期尾段 + 保留期/空窗期邊界各 1 期 + 切換後第 1 期
        hist_periods = [
            *range(bounds.selection_end - HISTORY_COUNT + 1, bounds.selection_end + 1),
            bounds.holdout_end,
            bounds.gap_end,
            bounds.gap_end + 1,
        ]
        items: list[tuple[int, str, list[int]]] = []
        for idx, period in enumerate(hist_periods):
            day = (start - timedelta(days=len(hist_periods) - idx)).isoformat()
            nums = _numbers(cat, idx)
            items.append((period, day, nums))
        history[cat] = items
        store.add_periods(cat, [_pack_row(cat, p, d, n) for p, d, n in items])
        for name in STRATEGIES[cat]:
            strategy = store.add_strategy(cat, name, find(cat, name).groups)
            store.activate(store.add_version(strategy, "v1", "code", {}))
    store.close()

    # 第 5～7 天 B649 與 T539 每天加開；第 7 天 22:00 斷線。
    last_info = {cat: (history[cat][-1][0], history[cat][-1][1]) for cat in CATEGORIES}
    for offset in range(12):
        day = start + timedelta(days=offset)
        for cat in CATEGORIES:
            extra = offset in (4, 5, 6) and cat in ("B649", "T539")
            regular = (
                (cat == "B649" and day.weekday() in (1, 4))
                or (cat == "P638" and day.weekday() in (0, 3))
                or (cat == "T539" and day.weekday() in (0, 1, 2, 3, 4, 5))
            )
            if regular or extra:
                last_p, last_day = last_info[cat]
                first_of_year = (day.year - 1911) * 1_000_000 + 1
                period = max(last_p + 1, first_of_year)
                last_info[cat] = (period, day.isoformat())
                future[cat].append((period, day.isoformat(), _numbers(cat, 100 + offset)))

    site = _FakeSite(history, future)

    def at(day: date, hour: int, minute: int = 0) -> AbstractContextManager[list[tuple[str, str]]]:
        # 當天的開獎結果 22:00 才看得到。
        site.today = (day if hour == 22 else day - timedelta(days=1)).isoformat()
        clock = _Clock(datetime(day.year, day.month, day.day, hour, minute, tzinfo=TAIPEI))
        return _night_env(tmp_path, clock, site, monkeypatch)

    with at(start - timedelta(days=1), 22):  # 先固定下一期
        rc, out = _run_update()
        assert rc == 0, out

    folder = tmp_path / "data" / "backup"
    added = 0
    for offset in range(12):
        day = start + timedelta(days=offset)
        for hour, minute in ((7, 30), (19, 0), (22, 0)):
            before = _snapshot(db_path)
            content, backups = db_path.read_bytes(), backup.local_backups(folder)
            site.offline = (offset, hour) == (6, 22)
            with at(day, hour, minute) as notices:
                rc, out = _run_update()
                if site.offline:
                    assert rc == 1
                    assert "連不上官方網站" in out
                    assert notices and "連不上官方網站" in notices[0][1]
                    continue
                assert notices == []
                _assert_night_ok(tmp_path, rc, out, *before)
            periods = _snapshot(db_path)[2]
            new = sum(len(periods[cat] - before[2][cat]) for cat in CATEGORIES)
            added += new
            if not new:  # 沒有新期次：資料庫不變，也不會多一份備份
                assert db_path.read_bytes() == content
                assert backup.local_backups(folder) == backups
    assert added == sum(map(len, future.values()))
