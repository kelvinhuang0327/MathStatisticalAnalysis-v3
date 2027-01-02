"""策略程式：輸出不能變、只能看更早的期次、換排法要正確。

這裡的期次是用固定種子造出來的，不是真的。預期結果由舊系統的程式算出，所以也是新舊比對。
"""

import random
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from hashlib import sha256
from importlib import import_module
from inspect import unwrap
from types import CodeType, FunctionType, ModuleType

import pytest

from msa.chance import exact_ways
from msa.groups import SHAPES, is_valid, pack, unpack
from msa.strategies import BEST_LAYOUT, LAYOUT, Strategy, find, pick_all, pick_selection
from msa.strategies.b649 import switch_r9
from msa.strategies.b649.apriori import BigLottoAprioriPredictorAdapter
from msa.strategies.b649.disjoint_repair import BigLottoAprioriDisjointRepairAdapter
from msa.strategies.b649.stream_consensus import MEMBER_NAMES, StreamConsensus
from msa.strategies.b649.wave12 import BigLottoNegativeSelectionBiglottoAdapter
from msa.strategies.base import (
    Draw,
    InsufficientHistory,
    InvalidOutput,
    LotteryType,
    NoGroups,
    Numbers,
    PortfolioBetAdapter,
    RejectPrediction,
    StrategyError,
    Target,
)
from msa.strategies.catalog import ADDED, ENTRIES, PRESERVE_NUMBERS
from msa.strategies.layouts import (
    best_layouts,
    fixed_layout,
    improved,
    on_best_layout,
    preserve_source_numbers,
    preserved_layout,
)
from msa.strategies.lookahead import FUTURE, no_rank_reason
from msa.strategies.methods import (
    Adapter,
    Fixed,
    Formula,
    Layout,
    Seeded,
    Source,
    SourceOrder,
    _load,
)


def draws(category: str, count: int) -> tuple[Draw, ...]:
    """期號從 96 年開始，會跨過 99 → 100 年位數變多的地方。"""
    rng = random.Random(f"{category} 測試期次")
    shape, day, rows = SHAPES[category], date(2007, 1, 2), []
    year, number = 96, 0
    for _ in range(count):
        number += 1
        if number > 80:
            year, number = year + 1, 1
        numbers = rng.sample(range(1, shape.pool + 1), shape.size + (category == "B649"))
        second = rng.randint(1, 8) if category == "P638" else None
        if category == "B649":
            second = numbers.pop()
        rows.append(Draw(f"{year}{number:06d}", day.isoformat(), tuple(sorted(numbers)), second))
        day += timedelta(days=4)
    return tuple(rows)


def outcome(strategy: Strategy, rows: tuple[Draw, ...], at: int) -> tuple[int, ...] | str:
    try:
        return strategy.pick(rows[:at], Target(rows[at].draw, rows[at].date))
    except InsufficientHistory:
        return "暖機"
    except NoGroups:
        return "不出組合"
    except Exception:  # 舊系統把其他錯誤記成失敗
        return "失敗"


# 各檔案裡全部策略的結果摘要，由舊系統的程式算出。改了演算法就會不同，不能只更新數字。
EXPECTED = {
    "B649": {
        "b649.stream_consensus": "655d46a57eae",
        "b649.2bet_hedging": "f980b1494dca",
        "b649.anti_consensus": "44644e2f1e62",
        "b649.apriori": "c2dfa7b43403",
        "b649.batch15": "f83bb8b7002e",
        "b649.batch16": "f7a2ff7d1566",
        "b649.batch17": "5cabee096b19",
        "b649.batch18": "413c5789836f",
        "b649.bocpd_conditional_portfolio": "38d00c86650c",
        "b649.borda_interleaved_k5": "0e7964b5d81a",
        "b649.causal_hypergeometric_transition": "9afd767517a9",
        "b649.causal_renewal_hazard": "fa060c438301",
        "b649.composite_quick_predict_5bet": "0e7964b5d81a",
        "b649.concentrated_pool": "003d8faf56dc",
        "b649.conditional_te": "fa060c438301",
        "b649.consensus_k5": "38d00c86650c",
        "b649.constraint_filter": "47c3da8d8a73",
        "b649.cooccurrence_graph": "e26dda0b53c8",
        "b649.cross_k5": "0e7964b5d81a",
        "b649.dcb_rank_successor": "025e65fda3c9",
        "b649.disjoint_repair": "1f7738e3994b",
        "b649.eh_k5_gates": "57caa8c7c3e8",
        "b649.front12_k5": "0e7964b5d81a",
        "b649.frontend_auto_optimize_causal": "18a0e65eeb5f",
        "b649.frontend_bayesian": "59128919ea08",
        "b649.frontend_collaborative": "76972d5d36e3",
        "b649.frontend_deviation": "09eac39a3074",
        "b649.frontend_frequency": "4b4d5ed53a7f",
        "b649.frontend_hot_cold": "f8acb11af88b",
        "b649.frontend_markov": "dcc1a840cfc1",
        "b649.frontend_ml": "d1b47860a29f",
        "b649.frontend_monte_carlo": "0fd9e31a0fcc",
        "b649.frontend_number_pairs": "0523837f332c",
        "b649.frontend_odd_even": "f65e665788df",
        "b649.frontend_statistical_analysis": "56ef18b14bba",
        "b649.frontend_sum_range": "809a612b9851",
        "b649.frontend_trend": "4171460c7e17",
        "b649.frontend_unified_ensemble": "46f817abf6d1",
        "b649.frontend_wheeling": "22451593659a",
        "b649.frontend_zone_balance": "de8182f6ebf2",
        "b649.horizon_minimax": "c653e889a8ea",
        "b649.marginal_coverage": "5df816bf2bd5",
        "b649.minimal_dual_bet": "b95d3de5b9b8",
        "b649.orthogonal_2bet": "a8a765e6ac17",
        "b649.orthogonal_5bet": "0e7964b5d81a",
        "b649.power_fourier_rhythm": "0e7964b5d81a",
        "b649.quad_strike": "105db17626d4",
        "b649.quick_ml_pattern_bounds": "f377e11f0d0a",
        "b649.quickml_corrected_successor_v2": "f377e11f0d0a",
        "b649.radical_gap": "1f678e300abe",
        "b649.radical_recorded_successor": "d761f1302696",
        "b649.rank30_k5": "38d00c86650c",
        "b649.selected": "8a8e07d67d30",
        "b649.smart_multi_bet": "9d8bae36d4be",
        "b649.source_history_wave5": "ee6fdadfcd80",
        "b649.source_wave11": "0e7964b5d81a",
        "b649.source_wave12": "8d025ee18026",
        "b649.source_wave27": "c27658deb1da",
        "b649.source_wave28": "90708d6b41cd",
        "b649.source_wave29": "e5c7909fa792",
        "b649.source_wave31": "f17190a83670",
        "b649.source_wave33": "bbae81a889ec",
        "b649.source_wave40": "7fb58425314a",
        "b649.source_wave41": "dfbf7fd2f691",
        "b649.source_wave9": "329f77dae723",
        "b649.spr3_source_parity": "e94ce49e7156",
        "b649.spr4_source_parity": "0cf4310168e8",
        "b649.swap_k5": "5df816bf2bd5",
        "b649.switch_r9": "0e7964b5d81a",
        "b649.tail_blocks_k5": "0e7964b5d81a",
        "b649.unified_portfolio_successors": "2b57e145149e",
        "b649.v6_source_parity": "117539b58c83",
        "b649.warmup_successors": "3d95d6870e03",
        "b649.wave1": "f6ce07e0502e",
        "b649.wave10": "c4e25eba958c",
        "b649.wave11": "3daacad6a02d",
        "b649.wave12": "da3a7c478a14",
        "b649.wave13": "4fec96cbd777",
        "b649.wave14": "db9768ffd0ca",
        "b649.wave2": "3a0bb956c81e",
        "b649.wave2_intake": "969d664905c4",
        "b649.wave3": "c055f217304a",
        "b649.wave4": "4349aff63b19",
        "b649.wave5": "3b6d56a1b5a8",
        "b649.wave6": "56d7afa2d442",
        "b649.wave7": "0819a27d5094",
        "b649.wave8": "f9562404f6ec",
        "b649.wave9": "77f076453c71",
        "b649.wide_marginal_coverage": "84e61ef7eeca",
        "fixed": "24701052da56",
    },
    "P638": {
        "fixed": "5797c9259b94",
        "p638.source_fft": "79ddec0bcf39",
        "p638.source_v1": "3762f9df138f",
        "p638.spr4_source_parity": "0449d8b15065",
        "p638.wave2": "51d9237a4a05",
        "p638.wave6": "6bc0e0230b92",
        "shared.p638_wave1": "aab9613d7d7c",
        "shared.portable_wave3": "46d06fa8e683",
        "shared.portable_wave4": "ccbab90c1f1b",
        "shared.portable_wave5": "895d4658375b",
        "shared.spr4_mwsc": "2fc9e45f99e2",
    },
    "T539": {
        "fixed": "4a1b35368ca7",
        "shared.portable_wave3": "44b5ea0f00bd",
        "shared.portable_wave4": "4490ffa024c9",
        "shared.portable_wave5": "20429d9cf6f7",
        "shared.spr4_mwsc": "f691510d6375",
        "t539.acb_markov_midfreq": "8c5da1373063",
        "t539.b649_batch15": "2263386540a8",
        "t539.fourier4": "a08c2e1e204f",
        "t539.portfolio_f4cold": "a60a42b9122f",
        "t539.portfolio_frequency": "3595c66a1c05",
        "t539.portfolio_phase2": "bf74d8c52bba",
        "t539.single_legacy": "c62237f1d5a0",
        "t539.source_parity_extra": "d0eecda3f81c",
        "t539.source_parity_last": "4dc5020ff9e3",
        "t539.source_parity_zone": "b3b5a6cca15e",
        "t539.wave1": "00b558d14710",
        "t539.zone_gap": "882d4e317d60",
    },
}

# 期序修正版（全部）與結構版（每種組數一個）的結果摘要，同樣由舊系統算出。
VARIANTS = {
    "B649": {
        "b649_new_horizon_minimax_disagreement_r1_layout": "c653e889a8ea",
        "biglotto__3bet_optimizer__2835d6cb20c5__rank_successor__source_order_v1": "d1ac594cac95",
        "biglotto__3bet_optimizer__2835d6cb20c5__rank_successor__source_order_v1_layout": "9cf1341ebd03",
        "biglotto__test_4bet_dcb__3c7e3e661ad8__rank_successor__source_order_v1": "9f6767df8604",
        "biglotto__test_4bet_dcb__3c7e3e661ad8__rank_successor__source_order_v1_layout": "17ba93d237b7",
        "biglotto__test_cluster_cover__5b43959e7c55__rank_successor__source_order_v1": "315c1cc1916d",
        "biglotto__test_ecp__c9d5ac6decdd__rank_successor__source_order_v1": "dae0aa342b6c",
        "biglotto_deviation_2bet_bet2_layout": "9dc4a44f2132",
        "legacy_biglotto__anti_consensus_strategy__a454ddd26cef__source_parity_v1_layout": "2954ff729991",
        "legacy_biglotto__auto_discovery_biglotto__06bcb164db84_layout": "a266a7f34ee7",
        "legacy_biglotto__auto_optimizer_alpha__7eaa9572e384__source_order_v1": "dab4122f8f0d",
        "legacy_biglotto__auto_optimizer_alpha__7eaa9572e384__source_order_v1_layout": "53ea721034e2",
        "legacy_biglotto__backtest_10bet_biglotto__054e85b088be_layout": "a77b7a86556d",
        "legacy_biglotto__backtest_apriori__2abb53765703__source_parity_v1_layout": "4ee087b3d64e",
        "legacy_biglotto__backtest_radical_strategy__e54cc0812bc6__source_order_v1": "bdf583fca8f7",
        "legacy_biglotto__biglotto_2bet_final__7eaedb330a07__source_order_v1": "0999f9b5237f",
        "legacy_biglotto__biglotto_2bet_optimizer__898ac9e38876__source_order_v1": "0999f9b5237f",
        "legacy_biglotto__biglotto_2bet_optimizer_v2__783226366ac3__source_order_v1": "f4f1f0c51b79",
        "legacy_biglotto__biglotto_3bet_optimizer__2835d6cb20c5__source_order_v1": "d1ac594cac95",
        "legacy_biglotto__biglotto_tme_optimizer__62c6cb676bad__source_order_v1": "d44a6d629667",
        "legacy_biglotto__core_satellite__2e82891003b3_layout": "e6d951bd69b8",
        "legacy_biglotto__covering_strategy_research__214ecc206fc9_layout": "7caadfa98d02",
        "legacy_biglotto__high_prize_trend_optimizer__0fc72409150e__disjoint_repair_v1_layout": "eaa1341253b7",
        "legacy_biglotto__hpsb_optimizer__cf5cd7d971e8__source_order_v1": "335baed26aa9",
        "legacy_biglotto__negative_selection_biglotto__98f860c52cc2__warmup_successor_v1_layout": "591565e5aba7",
        "legacy_biglotto__optimized_ensemble__e05e0fde22d7__source_parity_v1_layout": "0cf4310168e8",
        "legacy_biglotto__predict_5me_115000004__8a1c06ce1bdd_layout": "71ab6cac7166",
        "legacy_biglotto__predict_biglotto_115000007_2bets__3dc7842c0511__source_order_v1": "4d9d1b2e10f6",
        "legacy_biglotto__predict_biglotto_7bets__778d3a46678e__source_order_v1": "d47b4458fcb0",
        "legacy_biglotto__predict_biglotto_radical__1f1c6e060b19__source_order_v1": "05fbb5d1c220",
        "legacy_biglotto__research_variant_history__149648f9fffc__source_order_v1": "76cd8fc12dbf",
        "legacy_biglotto__research_variant_history__149648f9fffc_layout": "6ac88ca51580",
        "legacy_biglotto__test_4bet_dcb__3c7e3e661ad8__source_order_v1": "9f6767df8604",
        "legacy_biglotto__test_asm__d39a233a4c75__source_order_v1": "ef27a959afe7",
        "legacy_biglotto__test_cag__7ca5343dfedd__source_order_v1": "06691e963c9b",
        "legacy_biglotto__test_cluster_cover__5b43959e7c55__source_order_v1": "315c1cc1916d",
        "legacy_biglotto__test_dcb__c3299c25ca59__source_order_v1": "3d16a80a4dad",
        "legacy_biglotto__test_dm_dms_biglotto__bad71858012d__source_order_v1": "187d0bb60a5c",
        "legacy_biglotto__test_dms__b63442289bd5__source_order_v1": "bba976c1fadf",
        "legacy_biglotto__test_dms_biglotto__10e39919c3a1__source_order_v1": "07ef3188bea8",
        "legacy_biglotto__test_ecp__c9d5ac6decdd__source_order_v1": "dae0aa342b6c",
        "legacy_biglotto__test_pce__9c0cf22b4217__disjoint_repair_v1__source_order_v1": "0d62b1152b1d",
        "legacy_biglotto__test_pce__9c0cf22b4217__source_order_v1": "8b74b19af681",
        "legacy_biglotto__test_zdp__e80cc7e95453__source_order_v1": "3041b8f631a3",
        "legacy_biglotto__verify_gemini_2bet_claim__d5ca233aa776__source_order_v1": "63699e2367af",
        "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe__source_order_v1": "4ba42ef9a085",
    },
    "P638": {
        "cold_complement_2bet_layout": "6cdc536788fe",
        "fourier_rhythm_3bet__source_fft_v1_layout": "fbc21fa254ad",
        "lag_reversion_2bet__source_parity_v1_layout": "9e331e5360bb",
        "power_apriori_2bet__source_parity_v1_layout": "5a80dbdd0e52",
        "power_apriori_ext_4bet__warmup_successor_v1_layout": "f7b3e96ae112",
        "power_biglotto_auto_optimizer_alpha_25bet__source_v1_layout": "056321b9ed62",
        "power_biglotto_backtest_10bet_layout": "a0402cddf6eb",
        "power_biglotto_core_satellite_12bet_layout": "c3be1805328e",
        "power_biglotto_elite_7bet_layout": "7172cf058932",
        "power_biglotto_five_me_5bet_layout": "7e37e9b626d3",
        "power_biglotto_mwsc_3bet__source_parity_v1_layout": "a4badb4b932e",
        "power_biglotto_variant_history_11bet__source_v1_layout": "72598ceefdfa",
        "power_fourier_rhythm_2bet__source_parity_v1_layout": "3a64071a484f",
        "power_lead_lag_2bet__source_parity_v1_layout": "144be104b7ba",
        "power_momentum_2bet__source_parity_v1_layout": "11ad52551fb1",
        "power_orthogonal_5bet__source_parity_v1_layout": "6828ece7a5b3",
    },
    "T539": {
        "acb_markov_midfreq_3bet_layout": "bf74d8c52bba",
        "daily539_f4cold_5bet_layout": "63fb0ca9e0b2",
        "midfreq_acb_2bet_layout": "d46b602d79e9",
        "t539_biglotto_auto_optimizer_alpha_25bet_layout": "41adda0745d2",
        "t539_biglotto_backtest_10bet_layout": "8a38e62c6889",
        "t539_biglotto_core_satellite_12bet_layout": "0c62d5cf70af",
        "t539_biglotto_dms_1bet_sourcefix_layout": "420ce6cb77fd",
        "t539_biglotto_elite_7bet_layout": "9be80f409fd4",
        "t539_biglotto_mwsc_3bet__source_parity_v1_layout": "5aacd202b0fc",
        "t539_biglotto_tme_optimizer_4bet_layout": "e07e7059fcb9",
        "t539_biglotto_variant_history_11bet_layout": "3ca4879a5b36",
    },
}


def digest(results: list[tuple[int, ...] | str]) -> str:
    text = "|".join(r if isinstance(r, str) else ",".join(map(str, sorted(r))) for r in results)
    return sha256(text.encode()).hexdigest()[:12]


def points(name: str) -> tuple[int, ...]:
    """只算這幾期。_eh 開頭的幾個很慢，只算最早的一期；完整核對在 test_strategies_real.py。"""
    return (40,) if "_eh" in name else (40, 330)


def module(category: str, name: str) -> str:
    """策略的演算法在哪個檔案。"""
    method = ENTRIES[category][name]
    where = getattr(method, "path", None) or getattr(method, "module", "fixed")
    return where.partition(":")[0]


# 舊系統的固定答案裡沒有這些排法，另外測試。
NEW_FIXED_LAYOUTS = {
    f"research_biglotto_fixed_best_known_layout_k{count}_r5"
    for count in (41, 42, 44, *range(55, 71))
}
MODULES: dict[tuple[str, str], list[str]] = defaultdict(list)
for _category, _entries in ENTRIES.items():
    for _name in _entries:
        if _category == "B649" and _name in NEW_FIXED_LAYOUTS:
            continue
        MODULES[_category, module(_category, _name)].append(_name)


@pytest.fixture(scope="session")
def history() -> dict[str, tuple[Draw, ...]]:
    return {category: draws(category, 331) for category in SHAPES}


@pytest.mark.parametrize(("category", "path"), MODULES, ids=lambda value: value)
def test_results_equal_the_old_system(
    history: dict[str, tuple[Draw, ...]], category: str, path: str
) -> None:
    rows = history[category]
    results = [
        outcome(find(category, name), rows, at)
        for name in sorted(MODULES[category, path])
        for at in points(name)
    ]
    assert digest(results) == EXPECTED[category][path]


@pytest.mark.parametrize(("category", "name"), [(c, n) for c, v in VARIANTS.items() for n in v])
def test_variants_equal_the_old_system(
    history: dict[str, tuple[Draw, ...]], category: str, name: str
) -> None:
    rows = history[category]
    results = [outcome(find(category, name), rows, at) for at in points(name)]
    assert digest(results) == VARIANTS[category][name]


LATE = {
    "research_cwmc_borda10_interleaved_tail_k5_r8": "54f03cfb1195",
    "research_cwmc_consensus_borda10_ascending_k5_r6": "146ef2023870",
    "research_cwmc_consensus_borda10_ranked_k5_r6": "386069f5fd3e",
    "research_cwmc_rank30_interleaved_tail_k5_r6": "54f03cfb1195",
}


@pytest.mark.parametrize("name", LATE)
def test_strategies_with_a_long_warm_up_equal_the_old_system(name: str) -> None:
    rows = draws("B649", 801)
    assert outcome(find("B649", name), rows, 750 if "borda10_int" in name else 330) == "暖機"
    assert digest([outcome(find("B649", name), rows, 800)]) == LATE[name]


def test_switch_plays_the_donor_that_did_better(monkeypatch: pytest.MonkeyPatch) -> None:
    """只回看 6 期，讓測試跑得快；預期結果由舊系統的程式用同樣的 6 期算出。"""
    monkeypatch.setattr(switch_r9, "_LOOKBACK_OUTCOMES", 6)
    monkeypatch.setattr(switch_r9.BigLottoSwitchR9Adapter, "min_history", 506)
    monkeypatch.setattr(switch_r9, "_reached", OrderedDict())
    switch = switch_r9.BigLottoSwitchR9Adapter()
    rows = draws("B649", 522)
    results = []
    for at, donor in ((521, switch_r9._ORTHOGONAL), (522, switch_r9._QUICK)):
        picked = switch.get_bets(rows[:at], LotteryType.BIG_LOTTO)
        assert picked == donor.get_bets(rows[:at], LotteryType.BIG_LOTTO)
        results.append(digest([tuple(pack("B649", group) for group in picked)]))
    assert results == ["e4c9cd0cf934", "6ab1b3b9b4d3"]


@pytest.mark.parametrize(
    ("category", "method"),
    [(c, m) for c, e in ENTRIES.items() for m in e.values() if isinstance(m, Fixed) and m.own],
)
def test_own_layouts_are_legal(category: str, method: Fixed) -> None:
    shape = SHAPES[category]
    assert method.own
    groups = fixed_layout(category, method.own)
    packed = {pack(category, group[: shape.size], *group[shape.size :]) for group in groups}
    assert len(packed) == len(groups) == method.groups
    assert all(is_valid(category, group) for group in packed)


def test_added_strategies_can_be_computed() -> None:
    """名單沒有重複，每個都有程式；結構版的母策略也找得到。"""
    for category, names in ADDED.items():
        assert list(names) == sorted(set(names))
        for name in names:
            assert find(category, name).groups > 0
            parent = name.removesuffix(BEST_LAYOUT).removesuffix(LAYOUT)
            assert find(category, parent).groups > 0


BEST_LAYOUT_PARENTS = (
    ("P638", "lag_reversion_2bet__source_parity_v1"),
    ("P638", "power_apriori_2bet__source_parity_v1"),
    ("P638", "power_biglotto_mwsc_3bet__source_parity_v1"),
    ("P638", "power_fourier_rhythm_2bet__source_parity_v1"),
    ("P638", "power_lead_lag_2bet__source_parity_v1"),
    ("P638", "power_momentum_2bet__source_parity_v1"),
    ("P638", "power_orthogonal_5bet__source_parity_v1"),
    ("T539", "t539_biglotto_mwsc_3bet__source_parity_v1"),
)


@pytest.mark.parametrize(("category", "parent_name"), BEST_LAYOUT_PARENTS)
def test_best_layout_version_uses_the_parent_numbers_and_known_best_layout(
    monkeypatch: pytest.MonkeyPatch, category: str, parent_name: str
) -> None:
    def fake_pick(
        self: Formula, category: str, history: tuple[Draw, ...], target: Target
    ) -> tuple[Numbers, ...]:
        shape = SHAPES[category]
        return tuple(
            tuple((index * shape.size + offset) % shape.pool + 1 for offset in range(shape.size))
            + ((4,) if shape.second_pool else ())
            for index in range(self.groups)
        )

    monkeypatch.setattr(Formula, "pick", fake_pick)
    parent = find(category, parent_name)
    best = find(category, parent_name + BEST_LAYOUT)
    rows = draws(category, 230)
    target = Target(rows[-1].draw, rows[-1].date)
    parent_codes = parent.pick(rows[:-1], target)
    original = tuple(
        numbers + ((second,) if second is not None else ())
        for code in parent_codes
        for numbers, second in [unpack(code)]
    )
    arranged = best.pick(rows[:-1], target)
    shape = SHAPES[category]
    rule = {"P638": "P638-1", "T539": "T539-1"}[category]
    expected = on_best_layout(category, original)
    assert arranged == tuple(
        pack(category, group[: shape.size], group[shape.size] if shape.second_pool else None)
        for group in expected
    )
    assert exact_ways(rule, arranged) == exact_ways(
        rule,
        [
            pack(category, group[: shape.size], group[shape.size] if shape.second_pool else None)
            for group in best_layouts(category)[len(arranged)]
        ],
    )
    if category == "P638":
        assert len({unpack(code)[1] for code in parent_codes}) == 1
        assert len({unpack(code)[1] for code in arranged}) > 1


def test_best_layout_suffix_is_limited_to_preserve_numbers() -> None:
    assert {
        name.removesuffix(BEST_LAYOUT)
        for names in ADDED.values()
        for name in names
        if name.endswith(BEST_LAYOUT)
    } == PRESERVE_NUMBERS
    with pytest.raises(KeyError, match="沒有這個策略"):
        find("T539", "t539_biglotto_smart_2bet" + BEST_LAYOUT)


def test_best_layout_versions_inherit_the_mothers_no_rank_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent = "power_apriori_2bet__source_parity_v1"
    monkeypatch.setitem(FUTURE["P638"], parent, "由測試指定的較晚參數")
    assert no_rank_reason("P638", parent + BEST_LAYOUT) == (
        "參數用到未來資料：由測試指定的較晚參數"
    )


STREAM_CONSENSUS = "b649_11_stream_equal_weight_number_consensus_v1"


def test_stream_consensus_members_and_old_system_summary() -> None:
    """30 constructed periods match the frozen canonical-consensus implementation."""
    assert MEMBER_NAMES == (
        "b649_new_horizon_minimax_disagreement_r1",
        "biglotto_deviation_2bet",
        "biglotto_social_wisdom_anti_popularity",
        "legacy_biglotto__graph_predictor__cd70713a5709",
        "legacy_biglotto__hpsb_optimizer__cf5cd7d971e8",
        "legacy_biglotto__pure_cold_predict__9e89f2b41add",
        "legacy_biglotto__test_asm__d39a233a4c75",
        "legacy_biglotto__test_ces__78d17c530ab8",
        "legacy_biglotto__test_ecp__c9d5ac6decdd",
        "legacy_biglotto__test_mwsc__ba37643d6a3b",
        "legacy_biglotto__test_tme__f3bb5106dfe3",
    )
    rows = draws("B649", 230)
    consensus = find("B649", STREAM_CONSENSUS)
    result = [outcome(consensus, rows, at) for at in range(200, 230)]
    assert digest(result) == "8151ec125730"


def _combine_stream_choices(choices: tuple[tuple[int, ...], ...]) -> Numbers:
    members = tuple(find("B649", name) for name in MEMBER_NAMES)
    outputs = tuple(tuple((1, 2, 3, 4, 5, number) for number in stream) for stream in choices)
    method = find("B649", STREAM_CONSENSUS).method
    assert isinstance(method, StreamConsensus)
    return method.combine(outputs, tuple(member.groups for member in members))[0]


def test_stream_consensus_averages_each_members_ticket_positions() -> None:
    """Changing 6/k to one point per ticket would select 7 instead of 6."""
    choices = (
        (6, 6),
        (6,),
        (6,),
        (6,),
        (7,),
        (7,),
        (7, 7, 7),
        (6, 7, 7),
        (6, 7, 7),
        (6, 7, 7),
        (6, 6, 7),
    )
    assert _combine_stream_choices(choices) == (1, 2, 3, 4, 5, 6)


def test_stream_consensus_breaks_ties_by_ascending_number() -> None:
    choices = (
        (6, 7),
        (6,),
        (6,),
        (6,),
        (7,),
        (7,),
        (6, 7, 7),
        (6, 7, 7),
        (6, 7, 7),
        (6, 7, 7),
        (6, 6, 7),
    )
    assert _combine_stream_choices(choices) == (1, 2, 3, 4, 5, 6)


def test_stream_consensus_warms_up_with_the_member_that_needs_more_history() -> None:
    rows = draws("B649", 200)
    consensus = find("B649", STREAM_CONSENSUS)
    assert consensus.min_history == max(find("B649", name).min_history for name in MEMBER_NAMES)
    with pytest.raises(InsufficientHistory, match=MEMBER_NAMES[0]):
        consensus.pick(rows[:-1], Target(rows[-1].draw, rows[-1].date))


def test_stream_consensus_reports_member_without_groups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = MEMBER_NAMES[2]
    method = find("B649", name).method
    assert isinstance(method, Adapter)

    def no_groups(*_: object) -> tuple[Numbers, ...]:
        raise NoGroups("這一期不出組合")

    monkeypatch.setattr(method.adapter, "pick", no_groups)
    rows = draws("B649", 230)
    with pytest.raises(NoGroups, match=name):
        find("B649", STREAM_CONSENSUS).pick(rows[:-1], Target(rows[-1].draw, rows[-1].date))


def test_stream_consensus_reports_member_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    name = MEMBER_NAMES[2]
    method = find("B649", name).method
    assert isinstance(method, Adapter)

    def failed(*_: object) -> tuple[Numbers, ...]:
        raise RuntimeError("測試失敗")

    monkeypatch.setattr(method.adapter, "pick", failed)
    rows = draws("B649", 230)
    with pytest.raises(StrategyError, match=name):
        find("B649", STREAM_CONSENSUS).pick(rows[:-1], Target(rows[-1].draw, rows[-1].date))


def test_stream_consensus_reuses_members_already_computed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = MEMBER_NAMES[2]
    member = find("B649", name)
    assert isinstance(member.method, Adapter)
    adapter = member.method.adapter
    original = adapter.pick
    calls = 0

    def counted(
        history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        nonlocal calls
        calls += 1
        return original(history, target, lottery_type)

    monkeypatch.setattr(adapter, "pick", counted)
    rows = draws("B649", 230)
    target = Target(rows[-1].draw, rows[-1].date)
    picked = pick_all([member, find("B649", STREAM_CONSENSUS)], rows[:-1], target)
    assert calls == 1
    assert len(picked) == 2 and all(not isinstance(result, Exception) for result in picked)


@pytest.mark.parametrize("category", SHAPES)
def test_best_layouts_are_legal(category: str) -> None:
    shape = SHAPES[category]
    for count, groups in best_layouts(category).items():
        packed = [pack(category, group[: shape.size], *group[shape.size :]) for group in groups]
        assert len(set(packed)) == count
        assert all(is_valid(category, group) for group in packed)


@pytest.mark.parametrize("category", ["B649", "T539"])
@pytest.mark.parametrize("count", [2, 3, 5])
def test_layout_version_has_the_best_known_expectation(category: str, count: int) -> None:
    """換排法只重新編號，所以精確期望值一定等於已知最好的排法。"""
    rng = random.Random(count)
    shape = SHAPES[category]
    groups = [tuple(rng.sample(range(1, shape.pool + 1), shape.size)) for _ in range(count)]
    rule = {"B649": "B649-2", "T539": "T539-1"}[category]

    def ways(chosen: Iterable[Numbers]) -> int:
        return exact_ways(rule, [pack(category, group) for group in chosen])

    arranged = on_best_layout(category, groups)
    assert ways(arranged) == ways(best_layouts(category)[count]) >= ways(groups)
    assert improved(category, groups) in (arranged, tuple(groups))


def test_layout_version_keeps_the_favourite_numbers() -> None:
    """用得最多的號碼要放到排法裡用得最多的位置。"""
    groups = [(1, 2, 3, 4, 5), (1, 2, 6, 7, 8), (1, 9, 10, 11, 12)]
    after = Counter(number for group in on_best_layout("T539", groups) for number in group)
    assert after[1] == max(after.values())


def test_equal_layout_is_left_alone() -> None:
    best = best_layouts("T539")[3]
    renamed = tuple(tuple(sorted(40 - number for number in group)) for group in best)
    assert improved("T539", renamed) == renamed


def test_preserve_source_numbers_keeps_exact_numbers_and_second_zone() -> None:
    groups = [(1, 2, 3, 4, 5, 6, 3), (4, 5, 6, 7, 8, 9, 7)]
    arranged = preserved_layout("P638", groups)
    assert {n for group in arranged for n in group[:6]} == {
        n for group in groups for n in group[:6]
    }
    assert tuple(group[6] for group in arranged) == (3, 7)
    assert preserve_source_numbers([(1, 2, 3, 4, 5), (1, 6, 7, 8, 9)]) == (
        (1, 3, 5, 7, 9),
        (1, 2, 4, 6, 8),
    )


def test_rule_with_a_recorded_date_starts_after_it() -> None:
    """只在記錄日期之後才出組合的策略。答案來自舊程式。"""
    strategy = find("B649", "research_biglotto__radical_recorded_causal_successor_v1")
    rows = draws("B649", 1750)
    last = Target(rows[-1].draw, rows[-1].date)
    assert last.date == "2026-02-27"
    (group,) = strategy.pick(rows[:-1], last)
    assert unpack(group)[0] == (26, 28, 29, 31, 32, 33)
    with pytest.raises(RejectPrediction):
        strategy.pick(rows[:-2], Target(rows[-2].draw, rows[-2].date))


def test_unknown_names_and_missing_layouts_are_errors() -> None:
    with pytest.raises(KeyError):
        find("B649", "沒有這個策略")
    with pytest.raises(ValueError, match="沒有 30 組"):
        on_best_layout("P638", [(1, 2, 3, 4, 5, 6, 1)] * 30)


LISTED = (
    "b649.wave5:_elite_seven_portfolio",
    "b649.composite_quick_predict_5bet:BigLottoCompositeQuickPredict5BetAdapter",
    "shared.portable_wave4:_elite_7bet",
    "b649.source_wave29:_source_rows",
    "b649.source_wave9:_p0p1_upgrade",
    "b649.selected:_p0_hot_echo_2bets",
    "shared.portable_wave3:_p0_echo_tickets",
)
"""參數用到未來資料的七支程式。"""

SHARED_ENTRANCE = (
    "legacy_biglotto__backtest_biglotto_portfolio__0b8100ce7ac8",
    "legacy_biglotto__backtest_cluster_pivot_biglotto__b28957a6433e",
    "legacy_biglotto__research_true_orthogonal__d8652a872a49",
)
"""和 p0p1 共用同一個入口，但實際執行時不會用到它。"""

DECIDED_IN_TIME = ("T539", "t539_biglotto_p0_echo_2bet")
"""設定在 2026-02 就有，早於 T539 的挑選期終點。"""


def _used(value: object) -> list[object]:
    """這個函式、類別或集合直接用到的東西。只看我們自己的程式。"""
    if isinstance(value, staticmethod | classmethod):
        return [value.__func__]
    if isinstance(value, property):
        return [value.fget]
    if isinstance(value, list | tuple | set | frozenset):
        return list(value)
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, type):
        ours = [base for base in value.__mro__ if base.__module__.startswith("msa.")]
        return [item for base in ours for item in vars(base).values()]
    if isinstance(value, FunctionType):
        function, codes, names = unwrap(value), [unwrap(value).__code__], set[str]()
        for code in codes:  # 裡面的小函式也要看
            names.update(code.co_names)
            codes.extend(item for item in code.co_consts if isinstance(item, CodeType))
        found = [function.__globals__[name] for name in names if name in function.__globals__]
        modules = [item for item in found if isinstance(item, ModuleType)]
        ours = [item for item in modules if item.__name__.startswith("msa.")]
        return [*found, *(getattr(item, name) for item in ours for name in names & set(dir(item)))]
    return [type(value)] if type(value).__module__.startswith("msa.") else []


def _programs(category: str, name: str) -> set[int]:
    """這個策略執行得到的全部程式。"""
    method = find(category, name).method
    while isinstance(method, Layout | SourceOrder):
        method = method.parent
    if isinstance(method, Fixed):
        return set()
    if isinstance(method, StreamConsensus):
        return set().union(*(_programs(category, member) for member in method.member_names))
    if isinstance(method, Source):
        start = import_module(f"msa.strategies.{method.module}").GENERATE
    else:
        assert isinstance(method, Adapter | Seeded | Formula)
        start = _load(method.path)
    seen, waiting = dict[int, object](), [start]
    while waiting:
        if id(value := waiting.pop()) not in seen:
            seen[id(value)] = value
            waiting.extend(_used(value))
    return set(seen)


def test_strategies_running_a_listed_program_are_listed() -> None:
    """名單裡的程式只要被用到，用它的策略也一定沒有名次；沒用到的不能誤擋。"""
    listed = {id(_load(path)) for path in LISTED}
    names = {(c, n) for table in (ENTRIES, ADDED) for c, found in table.items() for n in found}
    names |= {(c, name + LAYOUT) for c, name in names if not name.endswith(LAYOUT)}
    names |= {(c, name + BEST_LAYOUT) for c, name in names if name in PRESERVE_NUMBERS}
    using = {key for key in names if _programs(*key) & listed}
    allowed = {("B649", name) for name in SHARED_ENTRANCE} | {DECIDED_IN_TIME}
    allowed |= {(c, name + LAYOUT) for c, name in allowed}
    assert allowed <= using
    using -= allowed
    unranked = {key for key in names if no_rank_reason(*key)}
    assert using <= unranked
    assert unranked - using == {
        ("B649", STREAM_CONSENSUS),
        ("B649", STREAM_CONSENSUS + LAYOUT),
    }
    assert len([name for _, name in using if not name.endswith(LAYOUT)]) == 12


def test_sharing_an_entrance_does_not_run_the_listed_program(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """只共用入口的策略照常有名次：把名單裡的程式拿掉，它們的組合完全不變。"""
    rows = draws("B649", 400)
    last = Target(rows[-1].draw, rows[-1].date)
    shared = [find("B649", name) for name in SHARED_ENTRANCE]
    before = [strategy.pick(rows[:-1], last) for strategy in shared]

    def refuse(*_: object) -> None:
        raise AssertionError("用到名單裡的程式")

    monkeypatch.setattr("msa.strategies.b649.source_wave9._p0p1_upgrade", refuse)
    assert [strategy.pick(rows[:-1], last) for strategy in shared] == before
    with pytest.raises(AssertionError, match="用到名單裡的程式"):
        find("B649", "legacy_biglotto__backtest_p0p1_upgrade__15e895017d2f").pick(rows[:-1], last)


def test_no_rank_reasons_separate_late_settings_from_late_strategy_lists() -> None:
    future = no_rank_reason("B649", "legacy_composite__quick_predict_5bet_ts3_markov_freqort")
    late = no_rank_reason("B649", "b649_11_stream_equal_weight_number_consensus_v1")

    assert future is not None and future.startswith("參數用到未來資料：")
    assert "查核期號：" in future
    assert "101000079 到 115000018" in future
    assert "115000011" in future
    assert late is not None and late.startswith("策略名單太晚定案，沒有當時的選取依據。")
    assert "查核細節：" in late
    assert "115000011" in late
    assert "2026-09-10" in late


def test_echo_2bet_future_reasons_put_periods_in_audit_details() -> None:
    cases = (
        ("B649", "legacy_biglotto__backtest_p0p1_upgrade__15e895017d2f", "115000011"),
        ("B649", "biglotto_p0_2bet_bet1", "115000011"),
        ("B649", "biglotto_p0_2bet_bet2", "115000011"),
        ("P638", "power_biglotto_p0_echo_2bet", "114000065"),
    )
    for category, name, selection_end in cases:
        reason = no_rank_reason(category, name)
        assert reason is not None
        assert reason.startswith("參數用到未來資料：")
        cause, audit_details = reason.split("查核期號：", maxsplit=1)
        assert "設定" in cause and "加入" in cause
        assert "115000012" in audit_details
        assert selection_end in audit_details

    assert no_rank_reason("T539", "t539_biglotto_p0_echo_2bet") is None


def test_only_earlier_periods_are_accepted(history: dict[str, tuple[Draw, ...]]) -> None:
    rows = history["T539"]
    strategy = find("T539", next(iter(ENTRIES["T539"])))
    with pytest.raises(ValueError, match="早於目標期"):
        strategy.pick(rows[:101], Target(rows[100].draw, rows[100].date))
    for invalid in (rows[100], rows[101]):
        with pytest.raises(ValueError, match="早於目標期"):
            strategy.pick((invalid, rows[99]), Target(rows[100].draw, rows[100].date))


@pytest.mark.parametrize(
    ("category", "selection_end"),
    [("B649", 115000011), ("T539", 115000102), ("P638", 114000065)],
)
def test_selection_interface_rejects_later_periods(
    category: str, selection_end: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = next(iter(ENTRIES[category]))
    monkeypatch.setattr(Strategy, "pick", lambda _self, _history, _target: (42,))
    assert pick_selection(category, name, (), Target(str(selection_end), "2026-01-01")) == (42,)
    with pytest.raises(ValueError, match="只能計算挑選期"):
        pick_selection(category, name, (), Target(str(selection_end + 1), "2026-01-01"))


def test_too_few_periods_is_warm_up(history: dict[str, tuple[Draw, ...]]) -> None:
    for category, entries in ENTRIES.items():
        for name in entries:
            strategy = find(category, name)
            if strategy.min_history:
                rows = history[category][: strategy.min_history - 1]
                with pytest.raises(InsufficientHistory):
                    strategy.pick(rows, Target("999000001", "2099-01-01"))


@pytest.mark.parametrize(
    ("adapter", "least"),
    [
        (BigLottoNegativeSelectionBiglottoAdapter, 6),
        (BigLottoAprioriPredictorAdapter, 2),
        (BigLottoAprioriDisjointRepairAdapter, 2),
    ],
)
def test_fewer_groups_than_registered_is_not_a_failure(
    adapter: type[PortfolioBetAdapter], least: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """原本的程式允許這幾個方法少出幾組。這種期次是「組數不同」，不是「失敗」。"""
    strategy = adapter()
    source = getattr(strategy, "_parent", strategy)
    rows = (Draw("1", "2000-01-01", (1, 2, 3, 4, 5, 6)),)
    groups = tuple(tuple(range(6 * i + 1, 6 * i + 7)) for i in range(least))
    monkeypatch.setattr(type(source), "_predict_all", lambda *_: groups)
    assert len(strategy.run(rows, LotteryType.BIG_LOTTO)) == least
    monkeypatch.setattr(type(source), "_predict_all", lambda *_: groups[1:])
    with pytest.raises(InvalidOutput):
        strategy.run(rows, LotteryType.BIG_LOTTO)


def test_module_layout_matches_the_categories() -> None:
    """各類別只能用自己的資料夾與 shared，看檔名就知道誰會受影響。"""
    allowed = {"B649": {"b649", "fixed"}, "P638": {"p638", "shared", "fixed"}}
    allowed["T539"] = {"t539", "shared", "fixed"}
    for category, path in MODULES:
        assert path.partition(".")[0] in allowed[category]


def test_new_fixed_layouts_are_frozen_and_distinct() -> None:
    counts = (41, 42, 44, *range(55, 71))
    layouts = []
    for count in counts:
        name = f"research_biglotto_fixed_best_known_layout_k{count}_r5"
        assert name in ADDED["B649"]
        assert ENTRIES["B649"][name] == Fixed(count, f"{count}-r5")
        layout = fixed_layout("B649", f"{count}-r5")
        assert len({pack("B649", group) for group in layout}) == count
        layouts.append(layout)
    assert len(set(layouts)) == len(counts)
    # 之後就算找到更好的排法，已登記的這一份也不能變。
    assert sha256(repr(layouts).encode()).hexdigest() == (
        "f21366fc2726349ceef0c0560d1f403553345bfb196a48df1d88865624ab89b9"
    )


@pytest.mark.parametrize(
    ("count", "expected"),
    [(41, 493794833), (42, 500069479), (44, 510549774), (65, 580125497)],
)
def test_new_layout_exact_coverage(count: int, expected: int) -> None:
    groups = fixed_layout("B649", f"{count}-r5")
    assert exact_ways("B649-2", [pack("B649", group) for group in groups]) == expected


UNEVEN = (
    "legacy_biglotto__predict_biglotto_7bets__778d3a46678e__source_order_v1",
    "legacy_biglotto__research_true_orthogonal__d8652a872a49",
)
"""每期組數不固定的策略：常常缺期，任何期間都不會有名次，所以不登記結構版。"""


def test_strategies_with_uneven_groups_have_no_layout_version() -> None:
    assert not {name + LAYOUT for name in UNEVEN} & set(ADDED["B649"])


@pytest.mark.parametrize("count", [2, 3])
def test_layout_version_has_the_same_number_of_groups_as_its_mother(
    count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """母策略這一期少一組，結構版也少一組，不會補滿成完整的一期。"""
    name = "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe__source_order_v1"
    mother, layout = find("B649", name), find("B649", name + LAYOUT)
    groups = tuple(tuple(range(6 * i + 1, 6 * i + 7)) for i in range(count))
    monkeypatch.setattr(SourceOrder, "pick", lambda *_: groups)
    rows = draws("B649", 60)
    last = Target(rows[-1].draw, rows[-1].date)
    assert len(mother.pick(rows[:-1], last)) == len(layout.pick(rows[:-1], last)) == count


def test_layout_version_is_missing_whenever_its_mother_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """候選號碼不夠、母策略不出組合時，結構版也不出組合。"""
    name = "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe__source_order_v1"
    assert name + LAYOUT in ADDED["B649"]
    monkeypatch.setattr(
        "msa.strategies.b649.source_wave27._weighted_pool", lambda *_: list(range(1, 14))
    )
    rows = draws("B649", 60)
    last = Target(rows[-1].draw, rows[-1].date)
    for strategy in (find("B649", name), find("B649", name + LAYOUT)):
        with pytest.raises(NoGroups, match="BELOW_REQUIRED_SLICE"):
            strategy.pick(rows[:-1], last)
