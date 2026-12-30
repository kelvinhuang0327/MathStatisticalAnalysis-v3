"""唯讀讀取舊正式庫。只讀挑選期；之後的期數連內容都不讀。"""

import json
import sqlite3
from collections.abc import Iterator
from itertools import groupby
from pathlib import Path
from typing import Any, Literal

from msa.groups import pack, pack_outcome
from msa.legacy.records import ConflictError, Key, Mark, Record
from msa.periods import BOUNDARIES
from msa.store import State

CATEGORY_NAMES = {"B649": "BIG_LOTTO", "P638": "POWER_LOTTO", "T539": "DAILY_539"}
_CATEGORY_OF = {name: category for category, name in CATEGORY_NAMES.items()}
_STATES = {
    "COMPLETE": State.COMPLETE,
    "NOT_ELIGIBLE": State.WARMUP,
    "FAILED": State.FAILED,
    "TYPED_CLOSURE": State.CLOSED,
}
_SELECT = """
FROM replay_backfill_cells c {join}
WHERE c.lottery_type=? AND c.strategy_id=? AND c.strategy_version=? AND c.execution_version=?
  AND CAST(c.target_draw_id AS INTEGER)<=?
"""


class LegacyDatabase:
    """讀法有兩種，資料來自不同的地方，可以互相核對：

    - table：逐組表格（轉檔用這個）
    - payload：每期保存的原始紀錄
    """

    def __init__(self, path: Path, route: Literal["table", "payload"] = "table") -> None:
        self._db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        self._route = route
        self._active = self._active_versions()

    def close(self) -> None:
        self._db.close()

    def _active_versions(self) -> dict[Key, str]:
        """每個策略從啟用的版本開始，沿著接替紀錄走到最後一個。"""
        active: dict[Key, str] = {}
        successor: dict[tuple[Key, str], str] = {}
        for kind, name, strategy, version, execution, replacement in self._db.execute(
            "SELECT decision_type,lottery_type,strategy_id,strategy_version,execution_version,"
            "replacement_execution_version FROM replay_backfill_execution_lineage"
        ):
            key = Key(_CATEGORY_OF[name], strategy, version)
            if kind == "ACTIVATE":
                active[key] = execution
            else:
                successor[key, execution] = replacement
        for key, execution in active.items():
            seen = {execution}
            while (key, execution) in successor:
                execution = successor[key, execution]
                if execution in seen:
                    raise ValueError(f"{key} 的接替紀錄繞成一圈")
                seen.add(execution)
            active[key] = execution
        return active

    def strategies(self) -> list[Key]:
        return sorted(self._active)

    def execution(self, key: Key) -> str:
        """啟用中的執行版本，也就是舊系統的程式指紋。"""
        return self._active[key]

    def mother_of(self, key: Key) -> Key | None:
        """排法版本沿用母策略的組合。母策略沒有啟用時回傳 None。"""
        if not key.name.endswith("_layout"):
            return None
        name, version = key.name.removesuffix("_layout"), key.version.removesuffix("+layout_v1")
        found = [k for k in self._active if (k.category, k.name) == (key.category, name)]
        # 少數排法版本自己另外編版本號；母策略只有一個啟用版本時，就是那一個。
        same = [k for k in found if k.version == version] or found
        if len(same) > 1:
            raise ValueError(f"{key} 有多個可能的母策略版本")
        return same[0] if same else None

    def declared_groups(self, key: Key) -> int:
        """策略登記的組數。沒有任何一期完成時，只能從這裡得知。"""
        for (text,) in self._db.execute(
            "SELECT c.payload_json" + _SELECT.format(join=""), self._parameters(key)
        ):
            payload = json.loads(text)
            for name in ("expected_native_ticket_count", "native_ticket_count"):
                if payload.get(name):
                    return int(payload[name])
        raise ValueError(f"{key} 沒有登記組數")

    def dates(self, category: str) -> dict[int, str]:
        rows = self._db.execute(
            "SELECT DISTINCT CAST(target_draw_id AS INTEGER),target_draw_date "
            "FROM replay_backfill_targets "
            "WHERE lottery_type=? AND CAST(target_draw_id AS INTEGER)<=?",
            (CATEGORY_NAMES[category], BOUNDARIES[category].selection_end),
        ).fetchall()
        if len(rows) != len(dict(rows)):
            raise ConflictError(f"{category} 有期次的日期不一致")
        return dict(rows)

    def outcomes(self, category: str) -> dict[int, int]:
        """挑選期每一期的實際結果。各次執行保存的內容必須一致；有一次執行留了 1 筆空白，略過。"""
        found: dict[int, int] = {}
        rows = self._db.execute(
            "SELECT DISTINCT CAST(target_draw_id AS INTEGER),actual_main_numbers_json,"
            "actual_special_numbers_json FROM replay_backfill_targets "
            "WHERE lottery_type=? AND CAST(target_draw_id AS INTEGER)<=? "
            "AND actual_main_numbers_json<>'null'",
            (CATEGORY_NAMES[category], BOUNDARIES[category].selection_end),
        )
        for period, first, second in rows:
            value = pack_outcome(category, json.loads(first), *json.loads(second))
            if found.setdefault(period, value) != value:
                raise ConflictError(f"{category} 第 {period} 期的實際結果不一致")
        return found

    def results(self, key: Key) -> dict[int, Record]:
        found: dict[int, Record] = {}
        read = self._from_table if self._route == "table" else self._from_payload
        for period, record in read(key):
            if found.setdefault(period, record) != record:
                raise ConflictError(f"第 {period} 期")
        return found

    def _parameters(self, key: Key) -> tuple[str | int, ...]:
        return (
            CATEGORY_NAMES[key.category],
            key.name,
            key.version,
            self._active[key],
            BOUNDARIES[key.category].selection_end,
        )

    def _from_table(self, key: Key) -> Iterator[tuple[int, Record]]:
        rows = self._db.execute(
            "SELECT c.cell_identity,CAST(c.target_draw_id AS INTEGER),c.execution_status,"
            "t.ticket_position,t.main_numbers_json,t.special_numbers_json,t.main_hit_count,"
            "t.special_hit,t.prize_tier"
            + _SELECT.format(join="LEFT JOIN replay_backfill_tickets t USING(cell_identity)"),
            self._parameters(key),
        )
        for _, cell in groupby(rows, key=lambda row: row[0]):
            lines = list(cell)
            groups = [
                (place, pack(key.category, json.loads(first), *json.loads(second)),
                 Mark(hits, bool(second_hit), tier is not None))
                for _, _, _, place, first, second, hits, second_hit, tier in lines
                if place is not None
            ]  # fmt: skip
            yield lines[0][1], _record(lines[0][2], groups)

    def _from_payload(self, key: Key) -> Iterator[tuple[int, Record]]:
        for period, status, text in self._db.execute(
            "SELECT CAST(c.target_draw_id AS INTEGER),c.execution_status,c.payload_json"
            + _SELECT.format(join=""),
            self._parameters(key),
        ):
            payload: dict[str, Any] = json.loads(text)
            details = {d["ticket_position"]: d for d in payload.get("hit_details") or []}
            groups = []
            for item in payload.get("predicted_tickets") or []:
                place = item["ticket_position"]
                detail = details[place]
                value = pack(key.category, item["main_numbers"], item["special_number"])
                mark = Mark(detail["zone1_hits"], detail["zone2_hit"], detail["is_winner"])
                groups.append((place, value, mark))
            yield period, _record(status, groups)


def _record(status: str, groups: list[tuple[int, int, Mark]]) -> Record:
    groups.sort()
    if [place for place, _, _ in groups] != list(range(1, len(groups) + 1)):
        raise ValueError("組的位置不是從 1 開始連續編號")
    return Record(
        _STATES[status],
        tuple(value for _, value, _ in groups),
        tuple(mark for _, _, mark in groups),
    )
