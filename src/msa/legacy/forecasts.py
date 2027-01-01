"""讀取舊系統排程已經產生的下期組合。只讀預測檔，不讀實際結果與成績檔。"""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from msa.groups import pack
from msa.periods import Phase, phase
from msa.places import MAIN


class ForecastError(Exception):
    """舊排程預測檔的內容不完整或格式不同。"""


class Proposal(NamedTuple):
    label: str | None
    strategy: str | None
    groups: tuple[int, ...]


class Forecast(NamedTuple):
    source: str
    period: int
    scheduled_at: datetime
    produced_at: datetime
    seen_until: int
    proposals: tuple[Proposal, ...]


CATEGORY = "B649"
"""舊系統只有這個類別會自動產生。"""
FOLDER = MAIN.parent / ".task-data" / "B649_OPERATIONAL_PREDICTION_LOOP_R1"
_CONSENSUS = "B649_11_STREAM_EQUAL_WEIGHT_NUMBER_CONSENSUS/1.0.0/final_forecast_payload.json"
_SPREAD = "B649_SEALED_GEOMETRY_PORTFOLIO/5.0.0/final_portfolio_payload.json"
_FORMATS = {
    "b649-canonical-forecast-v1", "b649-operational-portfolio-v2", "b649-operational-prediction-v1",
}  # fmt: skip


def _load(path: Path, digest: str | None = None) -> dict[str, Any]:
    try:
        data = path.read_bytes()
        found = json.loads(data)
    except (OSError, ValueError) as error:
        raise ForecastError(f"舊系統的預測檔無法讀取：{path.name}") from error
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ForecastError(f"舊系統的預測檔和清單不符：{path.name}")
    if not isinstance(found, dict) or found.get("schema_version") not in _FORMATS:
        raise ForecastError(f"舊系統的預測檔格式不同：{path.name}")
    return found


def _groups(rows: list[dict[str, Any]]) -> tuple[int, ...]:
    ordered = sorted(rows, key=lambda row: row["ticket_position"])
    return tuple(pack(CATEGORY, row["predicted_numbers"]) for row in ordered)


def latest(category: str, folder: Path = FOLDER) -> Forecast | None:
    """最近一期的預測。只看切換後的期次；沒有就回傳空的。"""
    if category != CATEGORY:
        return None
    names = [path.name for path in folder.glob("forecasts/*") if path.name.isdecimal()]
    periods = [int(name) for name in names if phase(CATEGORY, int(name)) == Phase.AFTER]
    if not periods:
        return None
    period = max(periods)
    try:
        return _read(folder, period)
    except (KeyError, TypeError, ValueError) as error:
        raise ForecastError(f"舊系統第 {period} 期的預測內容不完整") from error


def _read(folder: Path, period: int) -> Forecast:
    base = folder / "forecasts" / str(period)
    consensus, spread = _load(base / _CONSENSUS), _load(base / _SPREAD)
    seen = int(consensus["max_data_cutoff"]["draw_number"])
    for found in (consensus, spread):
        if int(found["target_draw"]["draw_number"]) != period or found["target_result_used"]:
            raise ForecastError(f"舊系統第 {period} 期的預測不是事前產生的")
    if seen >= period:
        raise ForecastError(f"舊系統第 {period} 期的預測看過了當期的資料")
    streams = consensus["stream_inputs"]
    shared = _groups(consensus["final_recommended_output"])
    proposals = [Proposal(f"{len(streams)} 個策略的共識", None, shared)]
    proposals += [
        Proposal("固定的分散排法", None, _groups(spread[key]))
        for key in ("k5", "k10", "k20")
        if spread[f"{key}_status"] == "COMPLETE"
    ]
    for stream in streams:
        found = _load(folder / stream["source_relative_path"], stream["source_sha256"])
        if int(found["draw_number"]) != period or found["prediction_temporal_class"] != "PRE_DRAW":
            raise ForecastError(f"舊系統第 {period} 期的預測不是事前產生的")
        if found["availability"] == "AVAILABLE":
            proposals.append(Proposal(None, stream["strategy_id"], _groups(found["tickets"])))
    return Forecast(
        "舊系統",
        period,
        datetime.fromisoformat(consensus["scheduled_at"]),
        datetime.fromisoformat(consensus["created_at"]),
        seen,
        tuple(proposals),
    )
