"""把一個策略版本還沒計分的期數計分，結果寫回資料庫。"""

import numpy as np

from msa.chance import exact_ways, shape_of
from msa.rules import mark
from msa.store import State, Store, decode


def score_version(store: Store, version: int) -> int:
    """回傳這次新增幾期成績。保留期與空窗期沒有結果可讀，所以不會被計分。"""
    rows = store.db.execute(
        "SELECT r.period,p.rule,p.outcome,r.groups,s.groups FROM result r "
        "JOIN version v ON v.id=r.version JOIN strategy s ON s.id=v.strategy "
        "JOIN period p ON p.category=s.category AND p.period=r.period "
        "WHERE r.version=? AND r.state=? AND NOT EXISTS"
        "(SELECT 1 FROM score c WHERE c.version=r.version AND c.period=r.period)",
        (version, State.COMPLETE),
    ).fetchall()
    known: dict[tuple[object, ...], int] = {}
    scores: list[tuple[int, str, bool, int]] = []
    for rule in sorted({row[1] for row in rows}):
        chosen = [row for row in rows if row[1] == rule]
        groups = decode([row[3] for row in chosen], chosen[0][4])
        outcomes = np.array([row[2] for row in chosen], dtype=np.uint64)
        success = mark(rule, groups, outcomes).success.any(axis=1)
        for row, played, won in zip(chosen, groups.tolist(), success.tolist(), strict=True):
            key = (rule, shape_of(played))
            if key not in known:
                known[key] = exact_ways(rule, played)
            scores.append((row[0], rule, won, known[key]))
    store.add_scores(version, scores)
    return len(scores)
