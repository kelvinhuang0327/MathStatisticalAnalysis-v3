import pytest

from msa.naming import method, title
from msa.wording import scan_text


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("legacy_biglotto__core_satellite__2e82891003b3__order_v1", "core satellite order v1"),
        ("legacy_biglotto__auto_alpha__7eaa9572e384_layout", "auto alpha（結構版）"),
        ("biglotto_p0_2bet_bet2_layout", "p0 第 2 組（結構版）"),
        ("t539_biglotto_gemini_phase2_7bet", "gemini phase2"),
        ("daily539_f4cold_3bet", "f4cold"),
        ("research_power_fixed_best_known_layout_k7_r1", "fixed best known layout k7 r1"),
        ("power_biglotto_backtest_10bet", "backtest"),  # 只剩填充詞時保留填充詞
        ("power_ticket", "未命名"),
    ],
)  # fmt: skip
def test_titles_drop_category_and_avoided_words(name: str, shown: str) -> None:
    assert title(name) == shown
    assert not list(scan_text("", shown))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("research_power_fixed_best_known_k7_r1", "research_power_fixed_best_known_k12_r1"),
        ("daily539_f4cold_3bet", "daily539_f4cold_5bet_layout"),
        ("research_causal_renewal_hazard_k2", "research_causal_renewal_hazard_k5"),
    ],
)  # fmt: skip
def test_same_method_with_other_group_counts(one: str, other: str) -> None:
    assert method(one) == method(other)


def test_different_methods_stay_apart() -> None:
    assert method("daily539_f4cold_3bet") != method("daily539_markov_3bet")
