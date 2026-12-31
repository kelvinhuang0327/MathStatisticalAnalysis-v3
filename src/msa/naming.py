"""把策略的原始名稱轉成畫面上的名稱。原始名稱只留在資料庫，不出現在畫面與 API。"""

import re

from msa.names import METHODS, STRATEGIES
from msa.wording import scan_text

_HASH = re.compile(r"_[0-9a-f]{12}(?=_|$)")
_NTH = re.compile(r"_bet(\d+)$")  # 原本多組裡的第幾組
_GROUPS = re.compile(r"_\d+bets?(?=_|$)")
_SIZES = re.compile(r"_[kr]\d+(?=_|$)")
_CATEGORY = re.compile(
    r"(?:big_?lotto|power_?lotto|daily_?539|power|b649|p638|t?539)(?=_|$)", re.IGNORECASE
)
_FILLER = {"legacy", "research", "predict", "backtest"}
STRUCTURED = "_layout"
"""結構版：沿用原始版選的號碼，改用已知最好的分組方式。"""
SOURCE_ORDERED = "__source_order_v1"
"""期序版：照原始程式判斷期次先後的方式，執行同一個做法。"""
BEST_LAYOUT = "__best_layout_v1"
"""最佳排法版：沿用母策略的號碼偏好，改用已知最好的排法。"""


def _words(name: str) -> list[str]:
    words = [word for word in name.split("_") if word and not any(scan_text("", word))]
    return [word for word in words if word not in _FILLER] or words or ["未命名"]


def _core(name: str) -> str:
    base = (
        name.lower().removesuffix(BEST_LAYOUT).removesuffix(STRUCTURED).removesuffix(SOURCE_ORDERED)
    )
    text = "_" + _HASH.sub("", base)
    return _CATEGORY.sub("", _GROUPS.sub("", text))


def _known(category: str, name: str) -> tuple[str, str] | None:
    base = name.removesuffix(BEST_LAYOUT).removesuffix(STRUCTURED).removesuffix(SOURCE_ORDERED)
    return STRATEGIES[category].get(base) or METHODS[category].get(method(base))


def title(category: str, name: str) -> str:
    known = _known(category, name)
    best_layout = name.endswith(BEST_LAYOUT)
    base = name.removesuffix(BEST_LAYOUT).removesuffix(STRUCTURED)
    if known:
        base = base.removesuffix(SOURCE_ORDERED)
    text = _core(base)
    nth = _NTH.search(text)
    shown = known[0] if known else " ".join(_words(_NTH.sub("", text)))
    if nth:
        shown += f" 第 {nth[1]} 組"
    if known and SOURCE_ORDERED in name:
        shown += "（期序版）"
    if best_layout:
        shown += "（最佳排法版）"
    return shown + "（結構版）" if name.endswith(STRUCTURED) else shown


def about(category: str, name: str) -> str | None:
    """一句做法說明；名稱表沒有的策略沒有說明。"""
    known = _known(category, name)
    if not known:
        return None
    text = known[1]
    if SOURCE_ORDERED in name:
        text += "期序版：照原始程式判斷期次先後的方式執行。"
    if name.endswith(BEST_LAYOUT):
        text += "最佳排法版：沿用母策略的號碼偏好，改用已知最好的排法。"
        if category == "P638":
            text += "P638 的第二區也一併重排。"
    if name.endswith(STRUCTURED):
        text += "結構版：沿用原版號碼，改用已知最好的分組方式。"
    return text


def method(name: str) -> str:
    """同一個方法的不同組數，會得到相同的文字。"""
    return " ".join(_words(_SIZES.sub("", _core(name))))
