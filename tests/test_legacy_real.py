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
from msa.legacy.convert import convert
from msa.legacy.converted import ConvertedDatabase
from msa.legacy.database import LegacyDatabase
from msa.legacy.records import Key, Record
from msa.periods import Phase, phase
from msa.ranking import Window, rank
from msa.store import Store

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


# 小樣涵蓋每一種特殊情況；括號內是（期數、組數不同而不轉入的期數）。
SAMPLE = {
    # 排法版本與母策略，只有較晚的 1,342 期
    Key("B649", "research_cwmc_weighted_pool10_k5_r2", "CWMC_POOL_V2"): (1342, 0),
    Key("B649", "research_cwmc_weighted_pool10_k5_r2_layout", "CWMC_POOL_V2+layout_v1"): (1342, 0),
    # 同時啟用兩個版本；舊版本另有保留期結果
    Key("B649", "legacy_biglotto__biglotto_3bet_optimizer__2835d6cb20c5", "v0.1"): (750, 0),
    Key("B649", "legacy_biglotto__biglotto_3bet_optimizer__2835d6cb20c5", "v0.2"): (1, 0),
    # 前 50 期是 17 組，之後都是 19 組
    Key(
        "B649",
        "legacy_biglotto__backtest_cluster_pivot_biglotto__b28957a6433e",
        "legacy-source-49a25effa62f-b28957a6433e",
    ): (2093, 50),
    # 組數最多：360 組
    Key(
        "B649",
        "legacy_biglotto__optimize_moderate_selection__7e2c3a0ab92f",
        "legacy-source-49a25effa62f-7e2c3a0ab92f",
    ): (2093, 0),
    # 只完成 4 期；它的排法版本沒有任何一期完成
    Key("B649", "legacy_biglotto__quick_ml_predict__8b7ba0b52e2d", "v0.1"): (4, 0),
    Key("B649", "legacy_biglotto__quick_ml_predict__8b7ba0b52e2d_layout", "v0.1+layout_v1"): (
        750,
        0,
    ),
    # 有一期不出組合；舊版本另有保留期結果
    Key("P638", "power_apriori_ext_4bet", "v0.2-p638-wave2"): (1833, 0),
    Key("P638", "power_apriori_ext_4bet_layout", "v0.2-p638-wave2+layout_v1"): (1833, 0),
    # 同一期存了兩份；舊版本另有保留期結果
    Key("T539", "t539_biglotto_mwsc_3bet", "v0.1-t539-cross-lottery-r2"): (5846, 0),
    Key("T539", "t539_biglotto_mwsc_3bet_layout", "v0.1-t539-cross-lottery-r2+layout_v1"): (
        5846,
        0,
    ),
    Key("T539", "t539_biglotto_auto_optimizer_alpha_25bet", "v0.1-t539-cross-lottery-r2"): (750, 0),
}


def test_a_sample_of_every_kind_converts_without_a_difference(path: Path, tmp_path: Path) -> None:
    store = Store(tmp_path / "sample", create=True)
    assert convert(path, store, SAMPLE) == len(SAMPLE)
    legacy, converted = LegacyDatabase(path), ConvertedDatabase(store)
    assert set(converted.strategies()) == set(SAMPLE)
    for key, (periods, uneven) in SAMPLE.items():
        report = compare(legacy, converted, [key])
        assert report.differences == [], key
        assert (report.periods + report.uneven, report.uneven) == (periods, uneven), key
    baseline.check(path)

    assert store.db.execute("SELECT DISTINCT phase FROM period").fetchall() == [("挑選期",)]
    for category, periods in (("B649", 2093), ("P638", 1833), ("T539", 5846)):
        assert len(converted.outcomes(category)) == periods
    assert convert(path, store, SAMPLE) == 0

    # 排法版本和母策略可以比較；期數不足的有原因。
    for category, groups in (("B649", 5), ("P638", 4), ("T539", 3)):
        rows = rank(store, category, groups, Window.RECENT_750).rows
        assert len([row for row in rows if row.rank]) == 2
    assert {(row.rank, row.reason) for row in rank(store, "B649", 2, Window.RECENT_750).rows} == {
        (None, "期數不足 0 / 750（沒有結果 750 期）"),
        (None, "期數不足 0 / 750（失敗 750 期）"),
    }
