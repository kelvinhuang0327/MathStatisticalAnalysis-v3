"""把策略的原始名稱轉成畫面上的名稱。原始名稱只留在資料庫，不出現在畫面與 API。"""

import re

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


def _words(name: str) -> list[str]:
    words = [word for word in name.split("_") if word and not any(scan_text("", word))]
    return [word for word in words if word not in _FILLER] or words or ["未命名"]


def _core(name: str) -> str:
    text = "_" + _HASH.sub("", name.lower().removesuffix(STRUCTURED))
    return _CATEGORY.sub("", _GROUPS.sub("", text))


def title(name: str) -> str:
    text = _core(name)
    nth = _NTH.search(text)
    shown = " ".join(_words(_NTH.sub("", text)))
    if nth:
        shown += f" 第 {nth[1]} 組"
    return shown + "（結構版）" if name.endswith(STRUCTURED) else shown


def method(name: str) -> str:
    """同一個方法的不同組數，會得到相同的文字。"""
    return " ".join(_words(_SIZES.sub("", _core(name))))
