"""參數用到未來資料的策略：保留結果，但不給名次。

參數如果是看過挑選期終點之後的資料才挑出來的，在挑選期的成績就不能代表它真的會選。
名單來自舊系統的參數來源清單（CONFIRMED_FUTURE）與原始程式的提交紀錄，加上寫死同一組設定的策略；結構版與期序修正版由名稱結尾決定，不用另外登記。
新策略如果執行到名單裡的程式卻沒有登記在 USES，測試會失敗。
"""

from msa.naming import title
from msa.strategies import BEST_LAYOUT, LAYOUT, SOURCE_ORDER

_ELITE = "根據較晚的回測成績選出六種期數設定。查核細節：沒有記錄具體依據期號"
_SAME_AS_ELITE = f"沿用 elite7 的設定。{_ELITE}"
_REVIEW = "設定是在較晚檢討後才加入。查核期號：參考 115000012 期；挑選期終點 115000011"

FUTURE: dict[str, dict[str, str]] = {
    "B649": {
        # 這兩個在舊清單是「來源不明」，但六種期數設定和 elite7 完全相同（Owner 2026-12-31 決定）。
        "legacy_biglotto__backtest_biglotto_7bet_optimized__2881417de6f8": _SAME_AS_ELITE,
        "legacy_biglotto__verify_elite7_claim__937afa8d6133": _SAME_AS_ELITE,
        "legacy_biglotto__predict_biglotto_elite7__eb46a9856446": _ELITE,
        "legacy_composite__quick_predict_5bet_ts3_markov_freqort": (
            "設定是根據挑選期終點之後的結果才定下。查核期號：收錄依據 101000079 到 115000018；"
            "當時挑選期終點 115000011"
        ),
        # 提交紀錄寫明設定的由來，寫死同一個設定的策略一起列（Owner 2026-12-31 決定）。
        "legacy_biglotto__backtest_p0p1_upgrade__15e895017d2f": f"回聲加分與灰色地帶{_REVIEW}",
        "biglotto_p0_2bet_bet1": f"回聲加分{_REVIEW}",
        "biglotto_p0_2bet_bet2": f"回聲加分{_REVIEW}",
    },
    "P638": {
        "power_biglotto_elite_7bet": f"沿用 B649 同一個方法的設定，{_ELITE}",
        "power_biglotto_p0_echo_2bet": (
            "沿用 B649 同一個方法的設定；設定在挑選期終點之後才加入。"
            "查核期號：參考 115000012 期；挑選期終點 114000065；加入日期 2026-02-11"
        ),
    },
    # t539_biglotto_p0_echo_2bet 不列：回聲加分在 2026-02 就有，早於 T539 的挑選期終點。
    "T539": {"t539_biglotto_elite_7bet": f"沿用 B649 同一個方法的設定，{_ELITE}"},
}
"""參數本身用到未來資料的策略，以及依據。"""

LATE_SELECTION: dict[str, dict[str, str]] = {
    "B649": {
        "b649_11_stream_equal_weight_number_consensus_v1": (
            "挑選期終點 115000011；11 個策略的名單定案日 2026-09-10"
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
    name = name.removesuffix(BEST_LAYOUT).removesuffix(LAYOUT).removesuffix(SOURCE_ORDER)
    if why := LATE_SELECTION[category].get(name):
        return f"策略名單太晚定案，沒有當時的選取依據。查核細節：{why}"
    if why := FUTURE[category].get(name):
        return f"參數用到未來資料：{why}"
    for used in USES[category].get(name, ()):
        if reason := no_rank_reason(category, used):
            detail = reason.removeprefix("參數用到未來資料：")
            return f"參數用到未來資料：這個策略用了「{title(category, used)}」的結果。{detail}"
    return None
