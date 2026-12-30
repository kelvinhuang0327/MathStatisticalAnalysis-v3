"""轉檔基準：固定舊系統的一個程式版本與一份正式庫。正式庫一變動，比對與轉換就停止。"""

import hashlib
import json
from importlib.resources import files
from pathlib import Path
from typing import Any

BASELINE: dict[str, Any] = json.loads(
    files("msa.legacy").joinpath("baseline.json").read_text(encoding="utf-8")
)


class BaselineError(Exception):
    """舊正式庫和基準不同。"""


def check(path: Path, *, full: bool = False) -> None:
    """平常看檔案大小與 SQLite 的變更次數；full 會重算整份雜湊（約 1 到 3 分鐘）。"""
    expected = BASELINE["database"]
    with path.open("rb") as file:
        header = file.read(28)
        actual: dict[str, Any] = {
            "bytes": path.stat().st_size,
            "change_counter": int.from_bytes(header[24:28]),
        }
        if full:
            file.seek(0)
            actual["sha256"] = hashlib.file_digest(file, "sha256").hexdigest()
    changed = {name: value for name, value in actual.items() if value != expected[name]}
    if changed:
        raise BaselineError(f"舊正式庫和基準不同，先停下來重新確認基準：{changed}")
