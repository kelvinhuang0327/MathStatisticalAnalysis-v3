"""Compare post-switch records with a pinned legacy checkout when explicitly requested.

MSA_PARALLEL_OLD=舊程式庫的路徑 uv run --frozen pytest -s tests/test_parallel_real.py
"""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import tarfile
import time
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from msa.groups import SHAPES, unpack
from msa.legacy import forecasts
from msa.periods import Phase, phase
from msa.store import State

OLD_PATH = os.environ.get("MSA_PARALLEL_OLD")
OLD_REVISION = "893b359ff0ecd160b5fea392fe97b65a1fdbea84"
WORKTREE = Path(__file__).resolve().parents[1]
CATEGORIES = {
    "B649": "BIG_LOTTO",
    "P638": "POWER_LOTTO",
    "T539": "DAILY_539",
}
pytestmark = pytest.mark.skipif(
    OLD_PATH is None,
    reason="沒有設定 MSA_PARALLEL_OLD",
)

type Group = tuple[tuple[int, ...], int | None]
type CellKey = tuple[str, str, int]


@dataclass(frozen=True)
class Strategy:
    category: str
    name: str
    groups: int
    version: int


@dataclass(frozen=True)
class Cell:
    state: State
    groups: tuple[Group, ...] = ()


@dataclass(frozen=True)
class Snapshot:
    strategies: tuple[Strategy, ...]
    targets: dict[str, tuple[dict[str, Any], ...]]
    cells: dict[CellKey, Cell]


@dataclass(frozen=True)
class Difference:
    category: str
    name: str
    period: int
    kind: str


OLD_WORKER = r"""
import json
import sys
from datetime import date

from lottolab.application import biglotto_source_order_v1, native_source_replay
from lottolab.application.native_replay_inventory import native_strategy_inventory
from lottolab.domain.draws import LotteryType
from lottolab.domain.historical_replay import ReplayDraw
from lottolab.interfaces.cli.replay_backfill import build_adapter
from lottolab.strategies.adapters.base import InsufficientHistory

request = json.load(sys.stdin)
lottery_type = LotteryType[request["category"]]
unbounded = lambda *_args, **_kwargs: 2**63 - 1
native_source_replay.selection_upper_bound = unbounded
biglotto_source_order_v1.selection_upper_bound = unbounded
bindings, _ = native_strategy_inventory(
    lottery_type,
    include_explicit_k5_research=True,
)
by_id = {binding.strategy.strategy_id: binding for binding in bindings}
adapter = build_adapter(lottery_type, bindings)
results = []
for done, item in enumerate(request["strategies"], start=1):
    binding = by_id.get(item["name"])
    if binding is not None:
        strategy = binding.strategy
        for case in request["targets"]:
            target_period = int(case["period"])
            history = tuple(
                ReplayDraw(
                    lottery_type=lottery_type,
                    draw_number=str(row["period"]),
                    draw_date=date.fromisoformat(row["date"]),
                    main_numbers=tuple(row["main_numbers"]),
                    special_number=row["special_number"],
                )
                for row in case["history"]
            )
            if any(int(draw.draw_number) >= target_period for draw in history):
                raise ValueError("history includes the target draw")
            target = ReplayDraw(
                lottery_type=lottery_type,
                draw_number=str(target_period),
                draw_date=date.fromisoformat(case["date"]),
                main_numbers=(0,),
                special_number=None,
            )
            try:
                tickets = adapter.generate(strategy, history, target)
                state = "完成"
                groups = [
                    [list(map(int, ticket.main_numbers)),
                     None if ticket.special_number is None else int(ticket.special_number)]
                    for ticket in tickets
                ]
            except InsufficientHistory:
                state, groups = "暖機", []
            except Exception as error:
                state = "不出組合" if "Closure" in type(error).__name__ else "失敗"
                groups = []
            results.append(
                {
                    "name": strategy.strategy_id,
                    "period": target_period,
                    "state": state,
                    "groups": groups,
                }
            )
    if done % 100 == 0:
        print(
            f"舊程式進度 {request['category']} {done}/{len(request['strategies'])} 策略",
            file=sys.stderr,
            flush=True,
        )

print(
    json.dumps(
        {
            "category": request["category"],
            "inventory": sorted(by_id),
            "results": results,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
)
"""


def _main_root() -> Path:
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(WORKTREE),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        pytest.fail("無法從工作樹定位正式資料庫所在的主 checkout")
    return Path(completed.stdout.strip()).parent


def _database_path() -> Path:
    database = _main_root() / "data" / "msa.db"
    if not database.is_file():
        pytest.fail("找不到主 checkout 的正式資料庫 data/msa.db")
    return database


def _cell(state: str, blob: bytes) -> Cell:
    values = tuple(
        int.from_bytes(blob[index : index + 8], "little") for index in range(0, len(blob), 8)
    )
    return Cell(State(state), tuple(unpack(value) for value in values))


def _draw_row(period: int, day: str, outcome: int) -> dict[str, Any]:
    numbers, special = unpack(outcome)
    return {
        "period": period,
        "date": day,
        "main_numbers": numbers,
        "special_number": special,
    }


@pytest.fixture(scope="module")
def snapshot() -> Snapshot:
    database = _database_path()
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        strategies = tuple(
            Strategy(category, name, groups, version)
            for version, category, name, groups in db.execute(
                "SELECT v.id,s.category,s.name,s.groups "
                "FROM strategy s JOIN version v ON v.strategy=s.id "
                "WHERE v.active=1 ORDER BY s.category,s.name"
            )
        )
        period_rows: dict[str, list[tuple[int, str, str, int]]] = defaultdict(list)
        for category, period, day, found_phase, outcome in db.execute(
            "SELECT category,period,date,phase,outcome FROM period ORDER BY category,period"
        ):
            period_rows[category].append((period, day, found_phase, outcome))
        cells: dict[CellKey, Cell] = {}
        for category, name, period, state, blob in db.execute(
            "SELECT s.category,s.name,p.period,r.state,r.groups "
            "FROM result r JOIN version v ON v.id=r.version "
            "JOIN strategy s ON s.id=v.strategy "
            "JOIN period p ON p.category=s.category AND p.period=r.period "
            "WHERE v.active=1 AND p.phase=? "
            "ORDER BY s.category,s.name,p.period",
            (Phase.AFTER,),
        ):
            cells[(category, name, period)] = _cell(state, blob)
        ahead_rows = db.execute(
            "SELECT s.category,s.name,a.period,a.date,a.made,a.state,a.groups "
            "FROM ahead a JOIN version v ON v.id=a.version "
            "JOIN strategy s ON s.id=v.strategy "
            "WHERE v.active=1 ORDER BY s.category,a.period,a.made"
        ).fetchall()

    active_by_category: dict[str, list[Strategy]] = defaultdict(list)
    for strategy in strategies:
        active_by_category[strategy.category].append(strategy)

    after_periods: dict[str, list[tuple[int, str]]] = defaultdict(list)
    history_rows: dict[str, list[tuple[int, str, int]]] = defaultdict(list)
    for category, rows in period_rows.items():
        for period, day, found_phase, outcome in rows:
            if found_phase == Phase.AFTER:
                after_periods[category].append((period, day))
            history_rows[category].append((period, day, outcome))

    latest_ahead: dict[str, int] = {}
    for category, _, period, _, _, _, _ in ahead_rows:
        latest_ahead[category] = max(period, latest_ahead.get(category, period))
    chosen_ahead: dict[CellKey, tuple[int, str, Cell]] = {}
    for category, name, period, day, made, state, blob in ahead_rows:
        if period != latest_ahead[category]:
            continue
        key = (category, name, period)
        found = (made, day, _cell(state, blob))
        if key not in chosen_ahead or made > chosen_ahead[key][0]:
            chosen_ahead[key] = found
    for (category, name, period), (_, _, found_cell) in chosen_ahead.items():
        if phase(category, period) is not Phase.AFTER:
            pytest.fail(f"{category} 第 {period} 期的事前固定目標不在切換後")
        if any(found_period == period for found_period, _ in after_periods[category]):
            pytest.fail(f"{category} 第 {period} 期同時有實際結果與事前固定結果")
        cells[(category, name, period)] = found_cell

    targets: dict[str, tuple[dict[str, Any], ...]] = {}
    for category in CATEGORIES:
        category_ahead = [row for row in chosen_ahead if row[0] == category]
        if not category_ahead:
            pytest.fail(f"{category} 沒有啟用策略的下一期事前固定結果")
        ahead_periods = {key[2] for key in category_ahead}
        if len(ahead_periods) != 1:
            pytest.fail(f"{category} 啟用策略的下一期目標不一致")
        ahead_period = ahead_periods.pop()
        ahead_date = chosen_ahead[category_ahead[0]][1]
        target_rows = [*after_periods[category], (ahead_period, ahead_date)]
        if len({period for period, _ in target_rows}) != len(target_rows):
            pytest.fail(f"{category} 的切換後期次與下一期事前固定目標重複")
        cases: list[dict[str, Any]] = []
        for target_period, target_date in target_rows:
            if phase(category, target_period) is not Phase.AFTER:
                pytest.fail(f"{category} 第 {target_period} 期不屬於切換後")
            history = [
                _draw_row(period, day, outcome)
                for period, day, outcome in history_rows[category]
                if period < target_period
            ]
            if any(row["period"] >= target_period for row in history):
                pytest.fail(f"{category} 第 {target_period} 期的歷史含有目標期或未來期")
            cases.append(
                {
                    "period": target_period,
                    "date": target_date,
                    "history": history,
                }
            )
        targets[category] = tuple(cases)

    expected_keys = {
        (strategy.category, strategy.name, case["period"])
        for strategy in strategies
        for case in targets[strategy.category]
    }
    if set(cells) != expected_keys:
        missing = len(expected_keys - set(cells))
        extra = len(set(cells) - expected_keys)
        pytest.fail(f"新資料庫的結果格數不完整：缺少 {missing}，多出 {extra}")
    return Snapshot(strategies, targets, cells)


def _old_status(path: Path) -> str:
    completed = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(path),
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        pytest.fail("讀取舊程式庫 git status 失敗")
    return completed.stdout


def _old_root() -> tuple[Path, Path]:
    if OLD_PATH is None:
        pytest.skip("沒有設定 MSA_PARALLEL_OLD")
    root = Path(OLD_PATH).expanduser()
    if not root.is_dir():
        pytest.fail("MSA_PARALLEL_OLD 指向的舊程式庫路徑不存在")
    interpreter = root / ".venv" / "bin" / "python"
    if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
        pytest.fail("舊程式庫缺少可執行的 .venv/bin/python")
    revision = subprocess.run(
        ["git", "-C", str(root), "cat-file", "-e", f"{OLD_REVISION}^{{commit}}"],
        check=False,
        capture_output=True,
    )
    if revision.returncode:
        pytest.fail(f"舊程式庫缺少固定版本 {OLD_REVISION}")
    return root, interpreter


def _extract_old(root: Path, tmp_path: Path) -> Path:
    archived = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "archive",
            "--format=tar",
            OLD_REVISION,
            "src",
            "config",
            "pyproject.toml",
        ],
        check=False,
        capture_output=True,
    )
    if archived.returncode:
        pytest.fail("無法從舊程式庫的固定版本解出 src、config、pyproject.toml")
    try:
        with tarfile.open(fileobj=BytesIO(archived.stdout), mode="r:") as bundle:
            bundle.extractall(tmp_path, filter="data")
    except (OSError, tarfile.TarError) as error:
        pytest.fail(f"解開舊程式庫 archive 失敗：{type(error).__name__}")
    return tmp_path


def _partition(strategies: list[Strategy]) -> tuple[list[Strategy], list[Strategy]]:
    middle = (len(strategies) + 1) // 2
    return strategies[:middle], strategies[middle:]


def _terminate(processes: list[subprocess.Popen[str]]) -> None:
    active = [process for process in processes if process.poll() is None]
    for process in active:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except ProcessLookupError:
            pass
    for process in active:
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            process.wait()


def _run_workers(
    interpreter: Path, extracted: Path, snapshot: Snapshot
) -> tuple[dict[str, set[str]], dict[CellKey, Cell]]:
    active_by_category: dict[str, list[Strategy]] = defaultdict(list)
    for strategy in snapshot.strategies:
        active_by_category[strategy.category].append(strategy)
    big_a, big_b = _partition(active_by_category["B649"])
    shards = (
        ("B649", big_a),
        ("B649", big_b),
        ("P638", active_by_category["P638"]),
        ("T539", active_by_category["T539"]),
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(extracted / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    processes: list[subprocess.Popen[str]] = []
    futures: list[Future[tuple[str, str | None]]] = []
    executor = ThreadPoolExecutor(max_workers=4)
    try:
        for category, strategies in shards:
            request = {
                "category": CATEGORIES[category],
                "strategies": [
                    {"name": strategy.name, "groups": strategy.groups} for strategy in strategies
                ],
                "targets": snapshot.targets[category],
            }
            process = subprocess.Popen(
                [str(interpreter), "-u", "-c", OLD_WORKER],
                cwd=extracted,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                start_new_session=True,
            )
            processes.append(process)
            payload = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
            futures.append(executor.submit(process.communicate, input=payload))
        outputs = [future.result() for future in futures]
    except BaseException:
        _terminate(processes)
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True)

    inventory: dict[str, set[str]] = defaultdict(set)
    old_cells: dict[CellKey, Cell] = {}
    for process, (stdout, _) in zip(processes, outputs, strict=True):
        if process.returncode:
            pytest.fail(f"舊程式子程序失敗，結束代碼 {process.returncode}")
        try:
            answer = json.loads(stdout)
        except (TypeError, ValueError) as error:
            pytest.fail(f"舊程式子程序沒有回傳有效 JSON：{type(error).__name__}")
        worker_category = next(
            category
            for category, lottery_type in CATEGORIES.items()
            if lottery_type == answer["category"]
        )
        inventory[worker_category].update(answer["inventory"])
        for result in answer["results"]:
            groups = tuple((tuple(numbers), special) for numbers, special in result["groups"])
            state = State(result["state"])
            registered = next(
                strategy.groups
                for strategy in snapshot.strategies
                if strategy.category == worker_category and strategy.name == result["name"]
            )
            if state is State.COMPLETE and len(groups) != registered:
                state, groups = State.UNEVEN, ()
            key = (worker_category, result["name"], result["period"])
            if key in old_cells:
                pytest.fail(f"舊程式子程序重複回傳 {worker_category} {result['name']}")
            old_cells[key] = Cell(state, groups)
    return inventory, old_cells


def _mismatches(
    new_cells: dict[CellKey, Cell],
    old_cells: dict[CellKey, Cell],
    groups_by_strategy: dict[tuple[str, str], int],
) -> list[Difference]:
    found: list[Difference] = []
    for category, name, period in sorted(old_cells):
        key = (category, name, period)
        old = old_cells[key]
        new = new_cells.get(key)
        if new is None:
            found.append(Difference(category, name, period, "缺少結果"))
        elif new.state is not old.state:
            found.append(Difference(category, name, period, "狀態不同"))
        elif new.state is State.COMPLETE:
            registered = groups_by_strategy[(category, name)]
            if len(new.groups) != registered or len(old.groups) != registered:
                found.append(Difference(category, name, period, "組數不同"))
            elif new.groups != old.groups:
                found.append(Difference(category, name, period, "組合不同"))
    return found


def _assert_same(
    new_cells: dict[CellKey, Cell],
    old_cells: dict[CellKey, Cell],
    groups_by_strategy: dict[tuple[str, str], int],
) -> None:
    differences = _mismatches(new_cells, old_cells, groups_by_strategy)
    if differences:
        raise AssertionError(
            "\n".join(
                f"{difference.category} {difference.name} {difference.period}: {difference.kind}"
                for difference in differences
            )
        )


def _mutation_checks(
    snapshot: Snapshot,
    old_cells: dict[CellKey, Cell],
    groups_by_strategy: dict[tuple[str, str], int],
) -> None:
    for category in CATEGORIES:
        candidates = [
            key
            for key, cell in snapshot.cells.items()
            if key[0] == category
            and cell.state is State.COMPLETE
            and cell.groups
            and key in old_cells
        ]
        if not candidates:
            pytest.fail(f"{category} 沒有可做反向檢查的完成結果")
        key = sorted(candidates)[0]
        category_name, name, period = key
        clean = snapshot.cells[key]
        numbers, special = clean.groups[0]
        replacement = next(
            number for number in range(1, SHAPES[category].pool + 1) if number not in numbers
        )
        changed_numbers = tuple(sorted((*numbers[1:], replacement)))
        changed_group = ((changed_numbers, special), *clean.groups[1:])

        mutations = (
            ("改一個號碼", Cell(clean.state, changed_group), "組合不同"),
            ("拿掉結果", None, "缺少結果"),
            ("完成改成失敗", Cell(State.FAILED), "狀態不同"),
        )
        for label, mutated, expected_kind in mutations:
            altered = dict(snapshot.cells)
            if mutated is None:
                altered.pop(key)
            else:
                altered[key] = mutated
            with pytest.raises(AssertionError) as caught:
                _assert_same(altered, old_cells, groups_by_strategy)
            differences = _mismatches(altered, old_cells, groups_by_strategy)
            exact = [
                difference
                for difference in differences
                if (difference.category, difference.name, difference.period)
                == (category_name, name, period)
            ]
            assert len(exact) == 1
            assert exact[0].kind == expected_kind
            assert f"{category_name} {name} {period}: {expected_kind}" in str(caught.value)
            print(
                f"反向檢查 {label}: {category_name} {name} {period} -> {expected_kind}",
                flush=True,
            )


def test_all_active_post_switch_results_match_the_pinned_legacy_code(
    snapshot: Snapshot, tmp_path: Path
) -> None:
    old_root, interpreter = _old_root()
    before = _old_status(old_root)
    started = time.monotonic()
    try:
        extracted = _extract_old(old_root, tmp_path)
        inventory, old_cells = _run_workers(interpreter, extracted, snapshot)
        active_by_category: dict[str, list[Strategy]] = defaultdict(list)
        for strategy in snapshot.strategies:
            active_by_category[strategy.category].append(strategy)
        new_only: dict[str, list[str]] = {
            category: sorted(
                {strategy.name for strategy in active_by_category[category]}
                - inventory.get(category, set())
            )
            for category in CATEGORIES
        }
        groups_by_strategy = {
            (strategy.category, strategy.name): strategy.groups for strategy in snapshot.strategies
        }
        expected_keys = {
            (strategy.category, strategy.name, case["period"])
            for strategy in snapshot.strategies
            if strategy.name not in new_only[strategy.category]
            for case in snapshot.targets[strategy.category]
        }
        if set(old_cells) != expected_keys:
            pytest.fail(f"舊程式結果格數不完整：預期 {len(expected_keys)}，實際 {len(old_cells)}")
        _assert_same(snapshot.cells, old_cells, groups_by_strategy)
        accounted = 0
        for category in CATEGORIES:
            strategies = len(active_by_category[category])
            after = len(snapshot.targets[category]) - 1
            total = strategies * (after + 1)
            omitted = len(new_only[category]) * (after + 1)
            matched = total - omitted
            accounted += total
            print(
                f"{category}: {strategies} × ({after} + 1) = {total}; 實際新舊比對 {matched}",
                flush=True,
            )
            names = "、".join(new_only[category]) if new_only[category] else "無"
            print(
                f"新系統有、舊版本沒有：{category} {len(new_only[category])} 個策略：{names}",
                flush=True,
            )
        expected_total = sum(
            len(active_by_category[category]) * len(snapshot.targets[category])
            for category in CATEGORIES
        )
        assert accounted == expected_total
        assert (
            len(old_cells)
            + sum(
                len(new_only[category]) * len(snapshot.targets[category]) for category in CATEGORIES
            )
            == expected_total
        )
        elapsed = time.monotonic() - started
        print(f"總格數 {expected_total}；差異 0；耗時 {elapsed:.1f} 秒", flush=True)
        assert elapsed < 600, f"新舊並行比對超過 10 分鐘：{elapsed:.1f} 秒"
        _mutation_checks(snapshot, old_cells, groups_by_strategy)
    finally:
        assert _old_status(old_root) == before, "舊程式庫的 git status 在執行後改變"


def test_saved_b649_scheduled_forecasts_match_the_new_database(snapshot: Snapshot) -> None:
    folder = _main_root().parent / ".task-data" / "B649_OPERATIONAL_PREDICTION_LOOP_R1"
    forecasts_dir = folder / "forecasts"
    if not forecasts_dir.is_dir():
        pytest.fail("找不到 B649 舊系統排程預測資料夾")
    periods = sorted(
        int(path.name)
        for path in forecasts_dir.iterdir()
        if path.is_dir()
        and path.name.isdecimal()
        and int(path.name) >= 115000113
        and phase("B649", int(path.name)) is Phase.AFTER
    )
    if not periods:
        pytest.fail("B649 切換後沒有舊系統排程預測可核對")

    differences: list[Difference] = []
    compared = 0
    for period in periods:
        saved = forecasts._read(folder, period)
        if saved.period != period:
            differences.append(Difference("B649", "舊系統排程", period, "期號不同"))
            continue
        for proposal in saved.proposals:
            if proposal.strategy is None:
                continue
            key = ("B649", proposal.strategy, period)
            found = snapshot.cells.get(key)
            compared += 1
            if found is None:
                differences.append(Difference("B649", proposal.strategy, period, "缺少結果"))
            elif found.state is not State.COMPLETE:
                differences.append(Difference("B649", proposal.strategy, period, "狀態不同"))
            elif found.groups != tuple(unpack(group) for group in proposal.groups):
                differences.append(Difference("B649", proposal.strategy, period, "組合不同"))
    assert compared > 0, "B649 舊系統排程沒有策略組合"
    assert not differences, "\n".join(
        f"{difference.category} {difference.name} {difference.period}: {difference.kind}"
        for difference in differences
    )
    print(f"B649 舊系統已存排程組合：{compared} 組；差異 0", flush=True)
