"""唯一的指令入口。新功能加在 `msa run` 裡，不另外新增工具。"""

import argparse
import signal
import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Iterator, Sequence
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from typing import TextIO

import uvicorn

from msa import CATEGORIES, places
from msa.api import create_app
from msa.backfill import BackfillError, Progress, ahead, backfill
from msa.backup import (
    BACKUP_NAME,
    BackupError,
    backup,
    format_backup,
    format_restore,
    local_backups,
    restore,
)
from msa.frontend import FrontendError, ensure_built
from msa.intake import Intake, IntakeError
from msa.legacy.baseline import BaselineError
from msa.legacy.migrate import MigrationError, migrate
from msa.notify import notify_failure
from msa.places import ROOT, PlaceError
from msa.store import Store, StoreError, outdated, upgrade

HOST = "127.0.0.1"
DEFAULT_PORT = 8630


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return False
    return True


def _open_when_ready(server: uvicorn.Server, url: str) -> None:
    while not server.should_exit:
        if server.started:
            webbrowser.open(url)
            return
        time.sleep(0.1)


def run(port: int, open_browser: bool) -> int:
    if not port_is_free(port):
        print(f"連接埠 {port} 已被使用。請改用其他號碼，例如 --port {port + 1}", file=sys.stderr)
        return 1
    try:
        prepare()
        dist = ensure_built(ROOT / "frontend")
    except (PlaceError, StoreError, FrontendError) as error:
        print(error, file=sys.stderr)
        return 1

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(dist, log=Path.home() / "Library/Logs/msa-v3/nightly-update.log"),
            host=HOST,
            port=port,
            log_level="warning",
        )
    )
    url = f"http://{HOST}:{port}/"
    print(f"已啟動：{url}（按 Ctrl+C 結束）", flush=True)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(server, url), daemon=True).start()
    server.run()
    return 0


def _stop_once(*_: object) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # 直到程式結束都不再理會，收尾才不會被打斷
    raise KeyboardInterrupt


def convert(source: Path) -> int:
    signal.signal(signal.SIGINT, _stop_once)
    try:
        migrate(source)
    except (PlaceError, MigrationError, BaselineError, StoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已停止。重新執行同一個指令會接續。", file=sys.stderr)
        return 130
    return 0


def update() -> int:
    """取得新的期次，再補算。適合排程執行：有需要選擇的內容時，結束代碼不是 0。"""
    signal.signal(signal.SIGINT, _stop_once)
    try:
        prepare()
        found = Intake().update()
    except (PlaceError, IntakeError, StoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("期次更新已停止。重新執行同一個指令會接續。", file=sys.stderr)
        return 130
    print("新增期次：" + "、".join(f"{c} {n} 期" for c, n in found.added.items()))
    for problem in found.problems:
        print(problem, file=sys.stderr)
    for category, period in found.gaps.items():
        print(f"{category} 缺第 {period} 期，之後的先不加入", file=sys.stderr)
    for conflict in found.conflicts:
        text = f"{conflict.category} 第 {conflict.period} 期有不同的內容，請到系統狀態頁選擇"
        print(text, file=sys.stderr)
    filled = fill()
    if filled == 130:
        return 130
    backed = make_backup()
    return filled or backed or int(bool(found.problems or found.gaps or found.conflicts))


def make_backup() -> int:
    signal.signal(signal.SIGINT, _stop_once)
    try:
        result = backup()
    except (PlaceError, BackupError, StoreError) as error:
        print(f"備份失敗：{error}", file=sys.stderr)
        return 1
    except OSError as error:
        message = places.explain_os_error(error, "建立備份")
        if message is None:
            raise
        print(f"備份失敗：{message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("備份已停止。前一份備份不受影響。", file=sys.stderr)
        return 130
    print(format_backup(result))
    for error in result.cleanup_errors:
        print(f"清理舊的本機備份失敗：{error}。新的一份已存好。", file=sys.stderr)
    if result.copied:
        print("已另存一份並核對內容。")
    if result.copy_error:
        if result.copied:
            print(f"清理舊的另存備份失敗：{result.copy_error}新的一份已存好。", file=sys.stderr)
        else:
            text = f"另存失敗：{result.copy_error}本機備份已完成，不受影響。"
            print(text, file=sys.stderr)
        return 1
    return 0


def restore_database(name: str | None = None) -> int:
    signal.signal(signal.SIGINT, _stop_once)
    source = None
    if name is not None:
        choices = local_backups()
        source = next((path for path in choices if path.name == name), None)
        if not BACKUP_NAME.fullmatch(name) or source is None:
            print("備份檔名無效或不存在。現有備份：", file=sys.stderr)
            print("\n".join(path.name for path in choices) or "沒有備份", file=sys.stderr)
            return 1
    existed = places.DATABASE.exists()
    try:
        result = restore(source=source)
    except (PlaceError, BackupError, StoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        # 資料庫是核對完才一次放上去的，檔案在就是完整的。
        if not existed and places.DATABASE.exists():
            print("收到中斷訊號時，正式資料庫已經核對並放好，不必重新還原。")
            return 0
        print("還原已停止。", file=sys.stderr)
        return 130
    if result.existed:
        print("正式資料庫和備份內容相同，還原已經完成，不必重新還原。")
        return 0
    print(format_restore(result))
    return 0


def fill() -> int:
    signal.signal(signal.SIGINT, _stop_once)
    started = shown = time.monotonic()

    def show(progress: Progress) -> None:
        nonlocal shown
        now = time.monotonic()
        if progress.done in (0, progress.total) or now - shown >= 10:
            shown = now
            print(
                f"  已補 {progress.done} / {progress.total}（{now - started:.0f} 秒）", flush=True
            )

    try:
        prepare()
        finished = backfill(CATEGORIES, show)
    except (PlaceError, BackfillError, StoreError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已停止。已經寫入的都保留，重新執行會接續。", file=sys.stderr)
        return 130
    for problem in finished.problems:
        print(problem, file=sys.stderr)
    print("沒有缺少的期數。" if not finished.total else "補算完成。")
    for line in _ahead_lines():
        print(line)
    return 1 if finished.problems else 0


class _Tee:
    def __init__(self, stream: TextIO, output: list[str]) -> None:
        self.stream = stream
        self.output = output

    def write(self, text: str) -> int:
        self.output.append(text)
        return self.stream.write(text)

    def flush(self) -> None:
        self.stream.flush()

    def __getattr__(self, name: str) -> object:
        return getattr(self.stream, name)


def _update_with_notification() -> int:
    output: list[str] = []
    result = 1  # 更新途中丟出錯誤也算失敗，一樣要通知
    try:
        with redirect_stdout(_Tee(sys.stdout, output)), redirect_stderr(_Tee(sys.stderr, output)):
            result = update()
    except OSError as error:
        output.append(places.explain_os_error(error, "完成這個動作") or "")
        raise
    finally:
        notify_failure(result, "".join(output))
    return result


def _ahead_lines() -> Iterator[str]:
    with closing(Store(places.DATABASE, read_only=True)) as store:
        for category in CATEGORIES:
            if found := ahead(store, category):
                late = "" if found.target.open else "，已過截止時間"
                yield (
                    f"下一期 {category} {found.target.period}（{found.target.date}）："
                    f"{found.fixed} / {found.strategies} 個策略已事前固定{late}"
                )


def prepare() -> None:
    """舊的資料庫先補上後來新增的表。和補算、更新期次共用同一把鎖。"""
    if places.DATABASE.is_file() and outdated(places.DATABASE):
        with places.working("backfill"):
            upgrade(places.DATABASE)
        print("資料庫已補上「事前固定」的表，原有內容沒有改變。")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="msa", description="數學統計分析")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="啟動系統並開啟畫面")
    run_parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    run_parser.add_argument("--no-browser", action="store_true", help="不要自動開啟瀏覽器")
    run_parser.add_argument(
        "--convert", type=Path, metavar="舊正式庫", help="轉入舊系統的全部結果，核對通過才啟用"
    )
    run_parser.add_argument(
        "--backfill", action="store_true", help="只補算缺少的期數，不啟動畫面；可以隨時中斷"
    )
    run_parser.add_argument(
        "--update", action="store_true", help="取得新的期次、補算並備份，不啟動畫面"
    )
    run_parser.add_argument(
        "--restore",
        nargs="?",
        const=True,
        metavar="檔名",
        help="從最新或指定的備份還原正式資料庫；已有正式資料庫時拒絕",
    )
    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except OSError as error:
        message = places.explain_os_error(error, "完成這個動作")
        if message is None:
            raise
        print(message, file=sys.stderr)
        return 1


def _dispatch(args: argparse.Namespace) -> int:
    if args.convert:
        return convert(args.convert)
    if args.restore:
        return restore_database(None if args.restore is True else args.restore)
    if args.update:
        return _update_with_notification()
    if args.backfill:
        return fill()
    return run(args.port, not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
