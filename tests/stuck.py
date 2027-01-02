"""測試用的計算程序：假裝卡住、很慢或失敗。

單獨放一個檔案，計算程序啟動時就不用載入整個測試檔，測試才不會因為電腦忙而失敗。
"""

import os
import signal
import time
from pathlib import Path
from typing import Any

from msa import backfill as core
from msa.store import State


def _record(prefix: str) -> None:
    folder = os.environ.get("MSA_TEST_PID_DIR")
    if folder:
        target = Path(folder) / f"{prefix}-{os.getpid()}"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(str(os.getpid()), encoding="utf-8")
        os.replace(tmp, target)


def worker(piece: core.Piece) -> core.Computed:
    mode = os.environ.get("MSA_TEST_STUCK_MODE", "")
    target = os.environ.get("MSA_TEST_STUCK_TARGET", "")
    names = {member.name for member in piece.members}
    is_target = mode in ("all", "pause_all") or (target and target in names)
    if is_target:
        _record("stuck")
        if mode == "ignore_term":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            while True:
                time.sleep(0.05)
        if mode in ("loop", "all"):
            while True:
                pass
        if mode in ("pause", "pause_all"):
            # 等父程序送 SIGSTOP；若還沒收到就繼續睡著。
            while True:
                time.sleep(0.05)
    if mode == "slow":
        if os.environ.get("MSA_TEST_SLOW_WARMUP") == "1" and not getattr(worker, "_warmed", False):
            worker._warmed = True  # type: ignore[attr-defined]
        else:
            time.sleep(float(os.environ.get("MSA_TEST_SLOW_SECONDS", "0")))
    if mode == "fail" and target in names:
        results: dict[int, list[Any]] = {}
        failures: list[core.Failure] = []
        for member in piece.members:
            if member.name == target:
                results[member.version] = [(p, State.FAILED, ()) for p in piece.periods]
                failures.extend(
                    core.Failure(piece.category, member.code, p, "ValueError：測試失敗")
                    for p in piece.periods
                )
        return core.Computed(results, {v: [] for v in results}, [], None, tuple(failures))
    return core._compute_in_worker(piece)


def started(_: int) -> None:
    """只用來量計算程序要多久才能開始工作。"""
