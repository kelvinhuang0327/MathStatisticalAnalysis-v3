"""用真正的資料庫核對策略程式：重算抽樣的期數，狀態與組合都要和存好的結果完全相同。

只有設定 MSA_VERIFY 時才跑，值是每個策略抽幾期；自動測試裡會略過。

MSA_VERIFY=5 uv run pytest tests/test_strategies_real.py
"""

import os
import random
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from functools import cache

import pytest

from msa.groups import unpack
from msa.places import DATABASE
from msa.strategies import find
from msa.strategies.base import Draw, InsufficientHistory, NoGroups, Target

COUNT = int(os.environ.get("MSA_VERIFY", "0"))
pytestmark = pytest.mark.skipif(COUNT == 0, reason="沒有設定 MSA_VERIFY")

type Job = tuple[str, str, int, int]


def connect() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True)


@cache
def history(category: str) -> tuple[Draw, ...]:
    query = "SELECT period, date, outcome FROM period WHERE category = ? ORDER BY period"
    with closing(connect()) as db:
        rows = db.execute(query, (category,)).fetchall()
    return tuple(Draw(str(period), day, *unpack(outcome)) for period, day, outcome in rows)


def recompute(category: str, name: str, groups: int, period: int) -> tuple[str, list[int]]:
    draws = history(category)
    at = next(i for i, draw in enumerate(draws) if int(draw.draw) == period)
    try:
        picked = find(category, name).pick(draws[:at], Target(draws[at].draw, draws[at].date))
    except InsufficientHistory:
        return "暖機", []
    except NoGroups:
        return "不出組合", []
    except Exception:
        return "失敗", []
    return ("完成", sorted(picked)) if len(picked) == groups else ("組數不同", [])


def differences(job: Job) -> tuple[int, list[str]]:
    """每種狀態各抽幾期：完成的抽 COUNT 期，其他狀態各抽一期。"""
    category, name, groups, version = job
    query = "SELECT period, state, groups FROM result WHERE version = ?"
    with closing(connect()) as db:
        stored = {period: (state, blob) for period, state, blob in db.execute(query, (version,))}
    chosen: list[int] = []
    for state in sorted({state for state, _ in stored.values()}):
        periods = [period for period, (found, _) in stored.items() if found == state]
        count = min(COUNT if state == "完成" else 1, len(periods))
        chosen += random.Random(f"{name} {state}").sample(periods, count)
    found = []
    for period in chosen:
        state, blob = stored[period]
        expected = [int.from_bytes(blob[i : i + 8], "little") for i in range(0, len(blob), 8)]
        if state != "完成":
            expected = []
        if recompute(category, name, groups, period) != (state, sorted(expected)):
            found.append(f"{category} {name} {period}")
    return len(chosen), found


@pytest.fixture(scope="module")
def results() -> Iterator[list[tuple[int, list[str]]]]:
    query = """
        SELECT strategy.category, strategy.name, strategy.groups, version.id
        FROM strategy JOIN version ON version.strategy = strategy.id WHERE version.active = 1
    """
    with closing(connect()) as db:
        jobs = db.execute(query).fetchall()
    with ProcessPoolExecutor(4) as pool:
        yield list(pool.map(differences, jobs))


def test_every_active_strategy_reproduces_its_stored_results(
    results: list[tuple[int, list[str]]],
) -> None:
    assert sum(count for count, _ in results) >= len(results)
    assert [name for _, names in results for name in names] == []
