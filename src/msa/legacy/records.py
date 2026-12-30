"""新舊兩邊共用的逐期紀錄格式。比對只看這裡列出的內容。"""

from collections.abc import Iterable
from enum import StrEnum
from typing import NamedTuple, Protocol


class State(StrEnum):
    COMPLETE = "完成"
    WARMUP = "暖機"
    FAILED = "失敗"
    CLOSED = "不出組合"
    OTHER = "其他"


class Key(NamedTuple):
    category: str
    name: str
    version: str


class Mark(NamedTuple):
    """一組的命中結果。"""

    hits: int
    second_hit: bool
    success: bool


class Record(NamedTuple):
    """groups 的順序就是原本的順序；一組之內的號碼順序沒有意義。"""

    state: State
    groups: tuple[int, ...] = ()
    marks: tuple[Mark, ...] = ()


class ConflictError(Exception):
    """同一策略同一期有兩筆內容不同的紀錄。"""


class Source(Protocol):
    def strategies(self) -> Iterable[Key]: ...

    def results(self, key: Key) -> dict[int, Record]: ...

    def outcomes(self, category: str) -> dict[int, int]: ...
