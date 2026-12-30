"""新舊結果比對：策略、期數、每一組的內容與順序、命中結果，全部要相同。"""

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

from msa import CATEGORIES
from msa.legacy.records import ConflictError, Key, Record, Source
from msa.store import State


class Difference(NamedTuple):
    kind: str
    key: Key | str
    period: int | None = None
    detail: str = ""


@dataclass
class Report:
    strategies: int = 0
    periods: int = 0
    groups: int = 0
    uneven: int = 0  # 組數和平常不同、依規定不轉入的期數
    differences: list[Difference] = field(default_factory=list)

    @property
    def same(self) -> bool:
        """什麼都沒比到不算相同。"""
        return self.groups > 0 and not self.differences

    def add(self, other: "Report") -> "Report":
        self.strategies += other.strategies
        self.periods += other.periods
        self.groups += other.groups
        self.uneven += other.uneven
        self.differences += other.differences
        return self

    def kinds(self) -> dict[str, int]:
        return dict(Counter(d.kind for d in self.differences))


def compare_records(key: Key, period: int, old: Record, new: Record) -> Iterator[Difference]:
    if old.state != new.state:
        yield Difference("狀態不同", key, period, f"{old.state} → {new.state}")
    if len(old.groups) != len(new.groups):
        yield Difference("組數不同", key, period, f"{len(old.groups)} → {len(new.groups)}")
        return
    if old.groups != new.groups:
        moved = sorted(old.groups) == sorted(new.groups)
        places = [
            i for i, (a, b) in enumerate(zip(old.groups, new.groups, strict=True), 1) if a != b
        ]
        yield Difference("順序不同" if moved else "組合不同", key, period, f"第 {places} 組")
        return
    if old.marks != new.marks:
        yield Difference("命中不同", key, period)


def _left_out_for_uneven_groups(old: Record, new: Record, usual: int) -> bool:
    """組數和這個策略平常不同的期數，新庫只留狀態。平常的組數從舊資料另外數，不看新庫登記的。"""
    return new == Record(State.UNEVEN) and old.state is State.COMPLETE and len(old.groups) != usual


def compare_catalog(old: Source, new: Source) -> Report:
    """策略清單與每一期的實際結果。"""
    ours, theirs = set(old.strategies()), set(new.strategies())
    report = Report()
    report.differences += [Difference("少了策略", key) for key in sorted(ours - theirs)]
    report.differences += [Difference("多了策略", key) for key in sorted(theirs - ours)]
    return report.add(_compare_outcomes(old, new, {key.category for key in ours & theirs}))


def _compare_outcomes(old: Source, new: Source, categories: set[str]) -> Report:
    report = Report()
    for category in sorted(categories & set(CATEGORIES)):
        a, b = old.outcomes(category), new.outcomes(category)
        report.differences += [
            Difference("實際結果不同", category, p) for p in sorted(a.keys() | b.keys())
            if a.get(p) != b.get(p)
        ]  # fmt: skip
    return report


def compare_strategy(old: Source, new: Source, key: Key) -> Report:
    report = Report()
    try:
        a_results, b_results = old.results(key), new.results(key)
    except ConflictError as error:
        report.differences.append(Difference("重複但內容不同", key, detail=str(error)))
        return report
    report.strategies = 1
    sizes = Counter(len(record.groups) for record in a_results.values() if record.groups)
    usual = max(sizes, key=lambda size: (sizes[size], size), default=0)
    for period in sorted(a_results.keys() | b_results.keys()):
        a_record, b_record = a_results.get(period), b_results.get(period)
        if a_record is None:
            report.differences.append(Difference("多了期數", key, period))
        elif b_record is None:
            report.differences.append(Difference("少了期數", key, period))
        elif _left_out_for_uneven_groups(a_record, b_record, usual):
            report.uneven += 1
        else:
            report.periods += 1
            report.groups += len(a_record.groups)
            report.differences += compare_records(key, period, a_record, b_record)
    return report


def compare(old: Source, new: Source, keys: Iterable[Key] | None = None) -> Report:
    """比對兩邊。指定 keys 時只比這些策略，否則連策略清單也要相同。"""
    if keys is None:
        report = compare_catalog(old, new)
        chosen = set(old.strategies()) & set(new.strategies())
    else:
        chosen = set(keys)
        report = _compare_outcomes(old, new, {key.category for key in chosen})
    for key in sorted(chosen):
        report.add(compare_strategy(old, new, key))
    return report
