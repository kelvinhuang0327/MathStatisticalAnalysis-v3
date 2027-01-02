"""用安全的白話原因通知排程更新失敗。"""

import os
import subprocess
from collections.abc import Callable, Mapping
from contextlib import suppress

NIGHTLY_SERVICE = "com.msa-v3.nightly-update"
NIGHTLY_TITLE = "MSA 自動更新沒有完成"
NIGHTLY_DEFAULT_REASON = "有步驟沒有完成。請按「更新到最新」查看原因。"
NIGHTLY_STOPPED_REASON = "更新在完成前被停止。"

# 紀錄裡出現的字句換成一句白話原因；排在前面的優先。
NIGHTLY_REASONS = (
    (("無法確認連到的是官方網站", "連不上官方網站"), "連不上官方網站，請確認網路。"),
    (("資料格式和以前不同",), "官方網站的資料格式改變了，暫時讀不到。"),
    (("有不同的內容",), "同一期有不同的內容，需要你選擇。"),
    (("缺第",), "中間缺了期次，之後的先沒有加入。"),
    (("計算卡住", "還沒有完成，這次先跳過", "這次先跳過"), "計算卡住，這次沒有全部算完。"),
    (("過了截止時間",), "有期次過了截止時間，沒有全部事前固定。"),
    (("空間不足",), "磁碟空間不足。"),
    (("備份失敗",), "備份沒有完成。"),
    (("另存失敗", "清理舊的另存備份失敗"), "另一份備份沒有存好；本機備份不受影響。"),
    (("正在被其他程式使用",), "資料庫正在被其他程式使用，請等它結束後再試一次。"),
)

_SCRIPT = "on run argv\n display notification (item 2 of argv) with title (item 1 of argv)\nend run"


def nightly_reason(output: str, exit_code: int | None = None) -> str:
    if exit_code == 130:
        return NIGHTLY_STOPPED_REASON
    return next(
        (plain for words, plain in NIGHTLY_REASONS if any(word in output for word in words)),
        NIGHTLY_DEFAULT_REASON,
    )


def _show_notification(title: str, message: str, run: Callable[..., object] | None = None) -> None:
    execute = subprocess.run if run is None else run
    execute(
        ["/usr/bin/osascript", "-e", _SCRIPT, title, message],
        check=False,
        stderr=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        timeout=5,
    )


def notify_failure(
    exit_code: int,
    output: str,
    *,
    env: Mapping[str, str] | None = None,
    run: Callable[..., object] | None = None,
) -> None:
    environment = os.environ if env is None else env
    if exit_code == 0 or environment.get("XPC_SERVICE_NAME") != NIGHTLY_SERVICE:
        return
    message = f"{nightly_reason(output, exit_code)}請開啟系統狀態頁查看。"
    with suppress(OSError, subprocess.SubprocessError):
        _show_notification(NIGHTLY_TITLE, message, run)
