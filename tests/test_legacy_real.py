"""用真正的舊正式庫驗收。只有設定 MSA_LEGACY_DB 時才跑，自動測試裡會略過。

MSA_LEGACY_DB=舊正式庫的路徑 uv run pytest tests/test_legacy_real.py
"""

import os
import random
from pathlib import Path

import pytest

from msa import CATEGORIES
from msa.groups import SHAPES, is_valid
from msa.legacy import baseline
from msa.legacy.compare import compare
from msa.legacy.database import LegacyDatabase
from msa.legacy.records import Key, Record
from msa.periods import Phase, phase

PATH = os.environ.get("MSA_LEGACY_DB")
pytestmark = pytest.mark.skipif(PATH is None, reason="沒有設定 MSA_LEGACY_DB")


@pytest.fixture(scope="module")
def path() -> Path:
    assert PATH is not None
    baseline.check(Path(PATH))
    return Path(PATH)


def sample(path: Path, category: str, count: int) -> list[Key]:
    keys = [key for key in LegacyDatabase(path).strategies() if key.category == category]
    return random.Random(20261230).sample(keys, count)


@pytest.mark.parametrize("category", CATEGORIES)
def test_real_strategies_equal_themselves(path: Path, category: str) -> None:
    source = LegacyDatabase(path)
    keys = sample(path, category, 2)
    report = compare(source, LegacyDatabase(path, "payload"), keys)
    assert report.differences == []
    assert report.same and report.strategies == 2
    for key in keys:
        for period, record in source.results(key).items():
            assert phase(category, period) is Phase.SELECTION
            assert all(is_valid(category, group) for group in record.groups)


@pytest.mark.parametrize("category", CATEGORIES)
def test_one_real_group_changed_by_one_number_is_found(path: Path, category: str) -> None:
    class Changed:
        """第一個有組合的期數，把第一組的一個號碼換掉。"""

        def __init__(self) -> None:
            self.source = LegacyDatabase(path)
            self.outcomes = self.source.outcomes
            self.strategies = self.source.strategies

        def results(self, key: Key) -> dict[int, Record]:
            found = self.source.results(key)
            self.period = min(p for p, record in found.items() if record.groups)
            first, *rest = found[self.period].groups
            used = [n for n in range(SHAPES[category].pool) if first >> n & 1]
            free = next(n for n in range(SHAPES[category].pool) if not first >> n & 1)
            changed = first ^ (1 << used[0]) ^ (1 << free)
            found[self.period] = found[self.period]._replace(groups=(changed, *rest))
            return found

    changed = Changed()
    keys = sample(path, category, 1)
    report = compare(LegacyDatabase(path), changed, keys)
    assert [(d.kind, d.key, d.period) for d in report.differences] == [
        ("組合不同", keys[0], changed.period)
    ]
