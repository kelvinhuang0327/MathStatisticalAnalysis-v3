"""參數用到未來資料的策略：保留結果，但不給名次。

參數如果是看過挑選期終點之後的資料才挑出來的，在挑選期的成績就不能代表它真的會選。
名單來自舊系統的參數來源清單（CONFIRMED_FUTURE），加上寫死同一組設定的策略；結構版與期序修正版由名稱結尾決定，不用另外登記。
新策略如果執行到名單裡的程式卻沒有登記在 USES，測試會失敗。
"""

from msa.naming import title
from msa.strategies import LAYOUT, SOURCE_ORDER

_ELITE = "六種期數設定依回測成績挑出，沒有記錄用到哪一期為止"
_SAME_AS_ELITE = f"設定和 elite7 完全相同，{_ELITE}"

FUTURE: dict[str, dict[str, str]] = {
    "B649": {
        # 這兩個在舊清單是「來源不明」，但六種期數設定和 elite7 完全相同（Owner 2026-12-31 決定）。
        "legacy_biglotto__backtest_biglotto_7bet_optimized__2881417de6f8": _SAME_AS_ELITE,
        "legacy_biglotto__verify_elite7_claim__937afa8d6133": _SAME_AS_ELITE,
        "legacy_biglotto__predict_biglotto_elite7__eb46a9856446": _ELITE,
        "legacy_composite__quick_predict_5bet_ts3_markov_freqort": (
            "收錄依據是 101000079 到 115000018 的成績，超過挑選期終點 115000011"
        ),
    },
    "P638": {"power_biglotto_elite_7bet": f"沿用 B649 同一個方法的設定，{_ELITE}"},
    "T539": {"t539_biglotto_elite_7bet": f"沿用 B649 同一個方法的設定，{_ELITE}"},
}
"""參數本身用到未來資料的策略，以及依據。"""

LATE_SELECTION: dict[str, dict[str, str]] = {
    "B649": {
        "b649_11_stream_equal_weight_number_consensus_v1": (
            "11 個策略名單於 2026-09-10 定案，晚於挑選期終點 115000011，"
            "沒有記錄當時只使用挑選期終點以前資料選出名單的依據"
        ),
    },
    "P638": {},
    "T539": {},
}
"""保留結果但不給名次的晚定案策略。"""

USES: dict[str, dict[str, tuple[str, ...]]] = {
    "B649": {
        "legacy_biglotto__predict_biglotto_elite7__eb46a9856446__disjoint_repair_v1": (
            "legacy_biglotto__predict_biglotto_elite7__eb46a9856446",
        ),
        "research_k5_switch_r9_orthogonal_quick_251": (
            "legacy_biglotto__backtest_big_lotto_orthogonal_5bet__c4dff46c5a5e",
            "legacy_composite__quick_predict_5bet_ts3_markov_freqort",
        ),
    },
    "P638": {},
    "T539": {},
}
"""使用其他策略結果的策略，以及它用了哪些。"""


def no_rank_reason(category: str, name: str) -> str | None:
    """不能有名次的原因；空的代表可以排名。"""
    name = name.removesuffix(LAYOUT).removesuffix(SOURCE_ORDER)
    if why := LATE_SELECTION[category].get(name):
        return f"參數用到未來資料：{why}"
    if why := FUTURE[category].get(name):
        return f"參數用到未來資料：{why}"
    for used in USES[category].get(name, ()):
        if no_rank_reason(category, used):
            return f"使用「{title(used)}」的結果，它的參數用到未來資料"
    return None
