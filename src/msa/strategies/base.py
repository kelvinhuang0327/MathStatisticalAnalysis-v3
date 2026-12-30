"""策略的共同介面：輸入目標期以前的期次，輸出目標期的組合。

- 策略只拿得到更早的期次，以及目標期的期號與日期。沒有任何方法能取得目標期的結果。
- 組合裡的號碼由小到大，組的順序就是策略產生的順序。
- 演算法照舊系統原樣搬過來，新舊的組合逐期相同。
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, NamedTuple

type Numbers = tuple[int, ...]


class LotteryType(StrEnum):
    """演算法內部沿用的類別名稱。有些策略用它產生亂數種子，所以值不能改。"""

    BIG_LOTTO = "BIG_LOTTO"
    POWER_LOTTO = "POWER_LOTTO"
    DAILY_539 = "DAILY_539"


class NumberRange(NamedTuple):
    main_number_min: int
    main_number_max: int
    main_number_count: int


BIG_LOTTO_RANGE = NumberRange(1, 49, 6)
POWER_LOTTO_RANGE = NumberRange(1, 38, 6)
DAILY_539_RANGE = NumberRange(1, 39, 5)
RANGES = {
    LotteryType.BIG_LOTTO: BIG_LOTTO_RANGE,
    LotteryType.POWER_LOTTO: POWER_LOTTO_RANGE,
    LotteryType.DAILY_539: DAILY_539_RANGE,
}


@dataclass(frozen=True, slots=True)
class Draw:
    """已經有結果的一期。期號是文字，因為有些演算法照文字順序比較期號。"""

    draw: str
    date: str
    numbers: Numbers
    second_number: int | None = None  # B649 另外的號碼，或 P638 的第二區


class Target(NamedTuple):
    """要產生組合的那一期。"""

    draw: str
    date: str


class StrategyError(Exception):
    """這一期沒有組合。"""


class InsufficientHistory(StrategyError):
    """暖機：更早的期次還不夠多。"""


class NoGroups(StrategyError):
    """不出組合：演算法自己決定這一期不出。"""


class SourceNativePortfolioClosure(NoGroups):
    """不出組合：演算法產生的組數比平常少。"""

    def __init__(
        self, *, strategy_id: str, expected_ticket_count: int, actual_ticket_count: int
    ) -> None:
        super().__init__(
            f"{strategy_id}：應有 {expected_ticket_count} 組，只產生 {actual_ticket_count} 組"
        )


class RejectPrediction(StrategyError):
    """失敗：策略的使用條件不成立。"""


class InvalidOutput(StrategyError):
    """失敗：產生的號碼不合規則。"""


class UnsupportedLotteryType(StrategyError):
    """失敗：策略不適用這個類別。"""


_SOURCE_ORDER = ContextVar("期序修正版", default=False)


@contextmanager
def source_order() -> Iterator[None]:
    """期序修正版：在這個範圍內，共用的演算法照原始程式的方式判斷期次的先後。"""
    token = _SOURCE_ORDER.set(True)
    try:
        yield
    finally:
        _SOURCE_ORDER.reset(token)


def source_order_active() -> bool:
    return _SOURCE_ORDER.get()


def source_ordered(history: tuple[Draw, ...]) -> tuple[Draw, ...]:
    """原始程式用文字比較期號：頭比尾大就整段反過來。期號位數改變時會判斷錯，照樣保留。"""
    if source_order_active() and len(history) > 1 and history[0].draw > history[-1].draw:
        return history[::-1]
    return history


def checked(numbers: object, strategy_id: str, lottery_type: LotteryType) -> Numbers:
    """確認一組號碼合乎規則，並由小到大排好。"""
    low, high, count = RANGES[lottery_type]
    if type(numbers) is not tuple or len(numbers) != count:
        raise InvalidOutput(f"{strategy_id}: expected {count} numbers")
    if any(type(number) is not int or not low <= number <= high for number in numbers):
        raise InvalidOutput(f"{strategy_id}: numbers out of range [{low}..{high}]")
    if len(set(numbers)) != count:
        raise InvalidOutput(f"{strategy_id}: duplicate numbers")
    return tuple(sorted(numbers))


class _Adapter(ABC):
    strategy_id: ClassVar[str]
    min_history: ClassVar[int]

    def _history_window(self, history: tuple[Draw, ...]) -> tuple[Draw, ...]:
        """這個策略看得到的期次。"""
        return history

    def rows(self, history: tuple[Draw, ...]) -> tuple[Draw, ...]:
        rows = self._history_window(history)
        if len(rows) < self.min_history:
            raise InsufficientHistory(
                f"{self.strategy_id}：需要 {self.min_history} 期，只有 {len(rows)} 期"
            )
        return rows

    @abstractmethod
    def pick(
        self, history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]: ...


class BetAdapter(_Adapter):
    """每期一組的策略。"""

    native_ticket_count: ClassVar[int] = 1

    def pick(
        self, history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        return (self.get_one_bet(history, lottery_type)[0],)

    def get_one_bet(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[Numbers, None]:
        return self.run(self.rows(history), lottery_type)[0], None

    def run(self, rows: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[Numbers, ...]:
        return (checked(self._predict(rows, lottery_type), self.strategy_id, lottery_type),)

    @abstractmethod
    def _predict(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> Numbers: ...


class PortfolioBetAdapter(_Adapter):
    """每期多組的策略。組數會變動的策略另外寫明最少與最多幾組。"""

    native_ticket_count: ClassVar[int]
    minimum_native_ticket_count: ClassVar[int | None] = None

    def pick(
        self, history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        return self.get_bets(history, lottery_type)

    def get_bets(self, history: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[Numbers, ...]:
        return self.run(self.rows(history), lottery_type)

    def run(self, rows: tuple[Draw, ...], lottery_type: LotteryType) -> tuple[Numbers, ...]:
        predicted = self._predict_all(rows, lottery_type)
        most = self.native_ticket_count
        least = self.minimum_native_ticket_count or most
        if type(predicted) is not tuple or not least <= len(predicted) <= most:
            raise InvalidOutput(f"{self.strategy_id}: expected {least} to {most} native tickets")
        return tuple(checked(ticket, self.strategy_id, lottery_type) for ticket in predicted)

    @abstractmethod
    def _predict_all(
        self, history: tuple[Draw, ...], lottery_type: LotteryType
    ) -> tuple[Numbers, ...]: ...


class TargetAwarePortfolioBetAdapter(PortfolioBetAdapter):
    """演算法本身會用到目標期期號的多組策略，例如用期號當亂數種子。"""

    def pick(
        self, history: tuple[Draw, ...], target: Target, lottery_type: LotteryType
    ) -> tuple[Numbers, ...]:
        return self.get_bets_for_target(history, lottery_type, target.draw)

    @abstractmethod
    def get_bets_for_target(
        self, history: tuple[Draw, ...], lottery_type: LotteryType, target_draw_id: str
    ) -> tuple[Numbers, ...]: ...
