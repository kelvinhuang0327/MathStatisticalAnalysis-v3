from pathlib import Path

import pytest

from msa.naming import about, method, title
from msa.strategies import BEST_LAYOUT, LAYOUT, find
from msa.strategies.catalog import ADDED, ENTRIES
from msa.wording import scan_text


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("legacy_biglotto__core_satellite__2e82891003b3__order_v1", "core satellite order v1"),
        ("legacy_biglotto__auto_alpha__7eaa9572e384_layout", "auto alpha（結構版）"),
        ("biglotto_zz_2bet_bet2_layout", "zz 第 2 組（結構版）"),
        ("t539_biglotto_gemini_phase2_7bet", "gemini phase2"),
        ("daily539_f4cold_3bet", "f4cold"),
        ("research_power_unlisted_layout_k7_r1", "unlisted layout k7 r1"),
        ("power_biglotto_backtest_10bet", "backtest"),  # 只剩填充詞時保留填充詞
        ("power_ticket", "未命名"),
    ],
)  # fmt: skip
def test_titles_drop_category_and_avoided_words(name: str, shown: str) -> None:
    assert title("B649", name) == shown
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


def test_chinese_names_keep_the_suffixes_and_fall_back_to_the_raw_name() -> None:
    name = "biglotto_deviation_2bet_bet2"
    assert title("B649", f"{name}_layout") == "近50期偏冷組 第 2 組（結構版）"
    assert about("B649", name) and about("B649", "unlisted_strategy") is None


def test_every_registered_strategy_has_its_own_readable_name() -> None:
    seen: dict[tuple[str, int, str], str] = {}
    for category, entries in ENTRIES.items():
        for name in [*entries, *(entry + LAYOUT for entry in entries)]:
            shown = title(category, name)
            key = (category, find(category, name).groups, shown)
            assert seen.setdefault(key, name) == name, (seen[key], name, shown)
            text = shown + (about(category, name) or "")
            assert len(shown) <= 20 and not list(scan_text("", text))


def test_best_layout_names_keep_the_mothers_chinese_name_and_explain_the_layout() -> None:
    seen: dict[tuple[str, int, str], str] = {}
    names = [
        (category, name)
        for category, entries in ADDED.items()
        for name in entries
        if name.endswith(BEST_LAYOUT)
    ]
    assert len(names) == 8
    for category, name in names:
        parent = name.removesuffix(BEST_LAYOUT)
        shown = title(category, name)
        description = about(category, name)
        assert shown == title(category, parent) + "（最佳排法版）"
        assert description and "沿用母策略的號碼偏好" in description
        assert "改用已知最好的排法" in description
        if category == "P638":
            assert "第二區也一併重排" in description
        key = (category, find(category, name).groups, shown)
        assert seen.setdefault(key, name) == name


def test_readme_explains_the_best_layout_suffix() -> None:
    readme = Path(__file__).resolve().parents[1] / "README.md"
    text = readme.read_text(encoding="utf-8")
    assert "`__best_layout_v1`" in text
    assert "P638 也會重排第二區" in text
