"""計分：這一期有沒有達標，以及這些組合的精確期望值。"""

from collections.abc import Mapping, Sequence

import numpy as np

from msa.chance import exact_ways, shape_of
from msa.periods import SEALED, phase
from msa.rules import RULES, mark
from msa.store import Score, State, Store, decode

type KnownShapes = dict[tuple[object, ...], int]


def score_periods(
    periods: Mapping[int, tuple[str, int]],
    played: Sequence[tuple[int, Sequence[int]]],
    known: KnownShapes | None = None,
) -> list[Score]:
    """periods 是每一期的（規則、實際結果），played 是同一種組數的（期號、組合）。

    同一種排法形狀只算一次期望值；known 可以跨策略沿用。
    """
    for period, _ in played:
        rule = periods[period][0]
        period_phase = phase(RULES[rule].category, period)
        if period_phase in SEALED:
            raise ValueError(f"第 {period} 期屬於{period_phase}")
    known = {} if known is None else known
    scores: list[Score] = []
    for rule in sorted({periods[period][0] for period, _ in played}):
        chosen = [(period, groups) for period, groups in played if periods[period][0] == rule]
        success = mark(
            rule,
            np.array([groups for _, groups in chosen], dtype=np.uint64),
            np.array([periods[period][1] for period, _ in chosen], dtype=np.uint64),
        ).success.any(axis=1)
        for (period, groups), won in zip(chosen, success.tolist(), strict=True):
            shape = (rule, shape_of(groups))
            if shape not in known:
                known[shape] = exact_ways(rule, groups)
            scores.append((period, rule, won, known[shape]))
    return scores


def score_version(store: Store, version: int) -> int:
    """把還沒計分的期數計分，回傳新增幾期。保留期與空窗期沒有結果可讀，不會被計分。"""
    rows = store.db.execute(
        "SELECT r.period,p.rule,p.outcome,r.groups,s.groups FROM result r "
        "JOIN version v ON v.id=r.version JOIN strategy s ON s.id=v.strategy "
        "JOIN period p ON p.category=s.category AND p.period=r.period "
        "WHERE r.version=? AND r.state=? AND NOT EXISTS"
        "(SELECT 1 FROM score c WHERE c.version=r.version AND c.period=r.period)",
        (version, State.COMPLETE),
    ).fetchall()
    if not rows:
        return 0
    groups = decode([row[3] for row in rows], rows[0][4]).tolist()
    scores = score_periods(
        {row[0]: (row[1], row[2]) for row in rows},
        [(row[0], played) for row, played in zip(rows, groups, strict=True)],
    )
    store.add_scores(version, scores)
    return len(scores)
