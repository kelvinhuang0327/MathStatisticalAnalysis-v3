"""把新資料庫讀成和舊正式庫相同的格式，用來比對轉換結果。"""

import numpy as np

from msa import CATEGORIES
from msa.legacy.records import Key, Mark, Record
from msa.periods import Phase
from msa.rules import mark
from msa.store import State, Store, decode


class ConvertedDatabase:
    def __init__(self, store: Store) -> None:
        self._store = store

    def strategies(self) -> list[Key]:
        return [
            Key(*row)
            for row in self._store.db.execute(
                "SELECT s.category,s.name,v.label FROM version v JOIN strategy s ON s.id=v.strategy"
            )
        ]

    def outcomes(self, category: str) -> dict[int, int]:
        assert category in CATEGORIES
        return dict(
            self._store.db.execute(
                "SELECT period,outcome FROM period WHERE category=? AND phase=?",
                (category, Phase.SELECTION),
            )
        )

    def results(self, key: Key) -> dict[int, Record]:
        """命中結果由存下來的組合重新計分；存下來的「是否達標」也必須和它一致。"""
        found: dict[int, Record] = {}
        for period, state, blob, count, rule, outcome, success in self._store.db.execute(
            "SELECT r.period,r.state,r.groups,s.groups,p.rule,p.outcome,c.success "
            "FROM strategy s JOIN version v ON v.strategy=s.id JOIN result r ON r.version=v.id "
            "JOIN period p ON p.category=s.category AND p.period=r.period "
            "LEFT JOIN score c ON c.version=r.version AND c.period=r.period "
            "WHERE s.category=? AND s.name=? AND v.label=?",
            key,
        ):
            if state != State.COMPLETE:
                found[period] = Record(State(state))
                continue
            groups = decode([blob], count)
            marks = tuple(
                Mark(*values)
                for values in zip(
                    *(part[0].tolist() for part in mark(rule, groups, np.uint64([outcome]))),
                    strict=True,
                )
            )
            if success is None or bool(success) != any(m.success for m in marks):
                raise ValueError(f"{key} 第 {period} 期的成績和組合不符")
            found[period] = Record(State.COMPLETE, tuple(groups[0].tolist()), marks)
        return found
