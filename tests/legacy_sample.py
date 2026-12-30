"""用假資料做一份小型舊正式庫。欄位和舊系統相同，內容全是測試用的數字。"""

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE replay_backfill_cells(cell_identity TEXT PRIMARY KEY, lottery_type TEXT,
  strategy_id TEXT, strategy_version TEXT, execution_version TEXT, dataset_identity TEXT,
  target_draw_id TEXT, execution_status TEXT, payload_json TEXT);
CREATE TABLE replay_backfill_tickets(cell_identity TEXT, ticket_position INTEGER,
  main_numbers_json TEXT, special_numbers_json TEXT, main_hit_count INTEGER,
  special_hit INTEGER, prize_tier TEXT, PRIMARY KEY(cell_identity,ticket_position));
CREATE TABLE replay_backfill_targets(run_id TEXT, lottery_type TEXT, target_draw_id TEXT,
  target_draw_date TEXT,
  actual_main_numbers_json TEXT, actual_special_numbers_json TEXT);
CREATE TABLE replay_backfill_execution_lineage(decision_type TEXT, lottery_type TEXT,
  strategy_id TEXT, strategy_version TEXT, execution_version TEXT,
  replacement_execution_version TEXT);
"""
OUTCOMES = {
    "BIG_LOTTO": ([1, 2, 3, 4, 5, 6], [7]),
    "POWER_LOTTO": ([1, 2, 3, 4, 5, 6], [1]),
    "DAILY_539": ([1, 2, 3, 4, 5], []),
}
GROUPS = {
    "BIG_LOTTO": [([1, 2, 3, 10, 11, 12], None), ([20, 21, 22, 23, 24, 25], None)],
    "POWER_LOTTO": [([1, 2, 10, 11, 12, 13], 1), ([20, 21, 22, 23, 24, 25], 8)],
    "DAILY_539": [([1, 2, 10, 11, 12], None), ([20, 21, 22, 23, 24], None)],
}
MARKS = {
    "BIG_LOTTO": [(3, False, "GENERAL"), (0, False, None)],
    "POWER_LOTTO": [(2, True, "EIGHTH"), (0, False, None)],
    "DAILY_539": [(2, False, "FOURTH"), (0, False, None)],
}
# 每一類各取挑選期最後幾期，外加不可以讀到的保留期。
PERIODS = {
    "BIG_LOTTO": [115000008, 115000009, 115000010, 115000011, 115000012],
    "POWER_LOTTO": [114000063, 114000064, 114000065, 114000066],
    "DAILY_539": [115000100, 115000101, 115000102, 115000103],
}


def add_cell(
    db: sqlite3.Connection, name: str, strategy: str, execution: str, dataset: str, period: int,
    status: str = "COMPLETE", version: str = "v1", count: int = 2,
) -> None:  # fmt: skip
    cell = f"{name}|{strategy}|{version}|{execution}|{dataset}|{period}"
    predicted, details = [], []
    if status == "COMPLETE":
        for place, ((numbers, second), (hits, second_hit, tier)) in enumerate(
            zip(GROUPS[name][:count], MARKS[name], strict=False), 1
        ):
            predicted.append(
                {"ticket_position": place, "main_numbers": numbers, "special_number": second}
            )
            details.append(
                {"ticket_position": place, "zone1_hits": hits, "zone2_hit": second_hit,
                 "is_winner": tier is not None}
            )  # fmt: skip
            db.execute(
                "INSERT INTO replay_backfill_tickets VALUES(?,?,?,?,?,?,?)",
                (cell, place, json.dumps(numbers), json.dumps([] if second is None else [second]),
                 hits, int(second_hit), tier),
            )  # fmt: skip
    payload = json.dumps(
        {"predicted_tickets": predicted, "hit_details": details, "expected_native_ticket_count": 2}
    )
    db.execute(
        "INSERT INTO replay_backfill_cells VALUES(?,?,?,?,?,?,?,?,?)",
        (cell, name, strategy, version, execution, dataset, str(period), status, payload),
    )


def activate(
    db: sqlite3.Connection, name: str, strategy: str, execution: str, version: str = "v1"
) -> None:
    db.execute(
        "INSERT INTO replay_backfill_execution_lineage VALUES('ACTIVATE',?,?,?,?,NULL)",
        (name, strategy, version, execution),
    )


def build(path: Path) -> Path:
    """每類一個策略 alpha；先啟用 e1，再由 e2 接替。e1 的結果故意留在庫裡。"""
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for name, periods in PERIODS.items():
        first, second = OUTCOMES[name]
        db.executemany(
            "INSERT INTO replay_backfill_execution_lineage VALUES(?,?,'alpha','v1',?,?)",
            [("ACTIVATE", name, "e1", None), ("SUPERSEDE", name, "e1", "e2")],
        )
        for period in periods:
            db.execute(
                "INSERT INTO replay_backfill_targets VALUES('r1',?,?,'2026-01-01',?,?)",
                (name, str(period), json.dumps(first), json.dumps(second)),
            )
            warmup = "NOT_ELIGIBLE" if period == periods[0] else "COMPLETE"
            add_cell(db, name, "alpha", "e2", "d1", period, warmup)
        add_cell(db, name, "alpha", "e1", "d1", periods[1], "FAILED")
        # 同一期存了兩份、內容相同，要當成一筆。
        add_cell(db, name, "alpha", "e2", "d2", periods[1])
    db.commit()
    db.close()
    return path
