"""正式資料庫的備份與還原。

備份步驟固定，缺一步都不放進 data/backup/：
1. 用 SQLite 的線上備份取得一致的複本（來源只讀）。
2. 內容和最近一份相同時略過。
3. 壓縮到暫存資料夾。
4. 解壓縮到暫存資料夾。
5. 執行 PRAGMA quick_check。
6. 核對結構、每張表的筆數與內容都和複本相同。
7. 放進 data/backup/，最後才刪掉前一份。
"""

import errno
import fcntl
import gzip
import hashlib
import io
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from msa import places
from msa.places import PlaceError
from msa.store import Store, StoreError

TAIPEI = timezone(timedelta(hours=8))
COMPRESS_LEVEL = 6
CHUNK_SIZE = 1024 * 1024
COMPARE_BATCH = 20_000
EXTRA_SPACE = 32 * 1024 * 1024
BACKUP_PATTERN = "msa-*.db.gz"
BACKUP_NAME = re.compile(r"msa-\d{8}-\d{6}\.db\.gz")
_EXTRA_ID = b"MS"
_FEXTRA = 0x04
_SPACE_ERRNOS = (errno.ENOSPC, errno.EDQUOT)
_PERM_ERRNOS = (errno.EACCES, errno.EPERM, errno.EROFS)
RCLONE_TIMEOUT = 600.0
RCLONE_ACTIONS = {
    "copy": "複製到目的地",
    "check": "核對目的地的內容",
    "lsf": "讀取目的地的清單",
    "deletefile": "刪除舊備份",
    "copyto": "從目的地取回備份",
}
# 依序比對 rclone 的錯誤輸出（小寫）。只顯示右邊的說明：原文會帶出目的地名稱與帳號。
RCLONE_REASONS = (
    (("immutable file modified",), "已有同名但內容不同的備份，沒有覆蓋"),
    (("contents differ", "sizes differ"), "內容和本機備份不同"),
    (("failed to authenticate decrypted block",), "內容已損壞，或加密密碼不對"),
    (("didn't find section in config file",), "找不到這個目的地的 rclone 設定"),
    (
        ("x509:", "failed to verify certificate"),
        "連線的憑證不被信任，可能是網路在攔截加密連線",
    ),
    (
        (
            "dial tcp",
            "no such host",
            "connection refused",
            "connection reset",
            "network is unreachable",
            "i/o timeout",
            "tls handshake timeout",
        ),
        "網路連不上",
    ),
    (
        (
            "invalid_grant",
            "couldn't fetch token",
            "empty token found",
            "error 401",
            "401 unauthorized",
            "invalid credentials",
        ),
        "登入已失效，要重新登入 rclone",
    ),
    (
        (
            "no space left on device",
            "quota has been exceeded",
            "quota exceeded",
            "quotaexceeded",
            "insufficient storage",
        ),
        "空間或配額不足",
    ),
    (
        (
            "permission denied",
            "operation not permitted",
            "read-only file system",
            "access denied",
            "accessdenied",
            "error 403",
            "403 forbidden",
        ),
        "沒有權限",
    ),
    (("directory not found",), "找不到目的地的資料夾"),
)


class BackupError(Exception):
    """備份或還原失敗，訊息直接顯示給使用者。"""


class BackupTimings(NamedTuple):
    copy: float
    compress: float
    decompress: float
    quick_check: float
    verify: float
    publish: float
    total: float


class BackupResult(NamedTuple):
    path: Path
    size: int
    skipped: bool
    timings: BackupTimings
    copied: bool = False  # 已另存到 MSA_BACKUP_COPY，內容也核對過
    copy_error: str | None = None  # 另存或清理舊備份失敗的原因；本機備份不受影響


class RestoreTimings(NamedTuple):
    decompress: float
    quick_check: float
    verify: float
    publish: float
    total: float


class RestoreResult(NamedTuple):
    source: Path
    destination: Path
    size: int
    tables: dict[str, int]
    timings: RestoreTimings
    interrupted: bool = False
    sha256: str | None = None
    matched_existing: bool = False


def format_bytes(size: int) -> str:
    if size >= 1_000_000_000:
        return f"{size / 1e9:.1f} GB"
    if size >= 1_000_000:
        return f"{size / 1e6:.0f} MB"
    if size >= 1_000:
        return f"{size / 1e3:.0f} KB"
    return f"{size} bytes"


def format_seconds(seconds: float) -> str:
    return f"{seconds:.0f} 秒" if seconds >= 1 else f"{seconds:.1f} 秒"


def format_backup(result: BackupResult) -> str:
    if result.skipped:
        return (
            f"資料庫內容沒有改變，略過備份"
            f"（沿用 {result.path.name}，{format_bytes(result.size)}）。"
        )
    return (
        f"備份完成：{format_bytes(result.size)}，已還原核對，"
        f"用了 {format_seconds(result.timings.total)}"
    )


def format_restore(result: RestoreResult) -> str:
    return (
        f"還原完成：{format_bytes(result.size)}（來自 {result.source.name}），"
        f"已核對，用了 {format_seconds(result.timings.total)}"
    )


def _explain_os_error(error: OSError, action: str) -> BackupError | None:
    if error.errno in _SPACE_ERRNOS:
        return BackupError(
            f"磁碟空間不足，無法{action}。原有資料與備份都已保留，請騰出空間後再試一次。"
        )
    if isinstance(error, PermissionError) or error.errno in _PERM_ERRNOS:
        return BackupError(
            f"沒有權限，無法{action}。原有資料與備份都已保留，請確認資料夾與檔案權限後再試一次。"
        )
    return None


def _encode_generation(generation: int) -> bytes:
    return _EXTRA_ID + (8).to_bytes(2, "little") + generation.to_bytes(8, "big")


class _GzipExtraWriter:
    """在 gzip 檔頭寫入 FEXTRA 世代號，檔名格式與解壓縮方式都維持不變。"""

    def __init__(self, target: io.BufferedWriter, extra: bytes) -> None:
        self._target = target
        self._extra = extra
        self._header = bytearray()
        self._done = False

    def write(self, data: bytes | bytearray | memoryview) -> int:
        raw = bytes(data)
        if self._done:
            return self._target.write(raw)
        need = 10 - len(self._header)
        self._header.extend(raw[:need])
        if len(self._header) == 10:
            self._header[3] |= _FEXTRA
            self._target.write(bytes(self._header))
            self._target.write(len(self._extra).to_bytes(2, "little"))
            self._target.write(self._extra)
            self._done = True
            if len(raw) > need:
                self._target.write(raw[need:])
        return len(raw)

    def flush(self) -> None:
        self._target.flush()


def _read_generation(path: Path) -> int:
    """從 gzip 檔頭讀世代號。只有完整、合法的舊式 header 才回傳 0。"""
    try:
        with path.open("rb") as stream:
            header = stream.read(10)
            if len(header) != 10 or header[:2] != b"\x1f\x8b" or header[2] != 8:
                raise BackupError(f"備份檔檔頭不完整或格式錯誤：{path.name}")
            if not (header[3] & _FEXTRA):
                marker = stream.read(4)
                if marker == _EXTRA_ID + (8).to_bytes(2, "little"):
                    raise BackupError(f"備份檔的世代標記損壞：{path.name}")
                return 0
            raw_len = stream.read(2)
            if len(raw_len) != 2:
                raise BackupError(f"備份檔世代標記不完整：{path.name}")
            extra_len = int.from_bytes(raw_len, "little")
            extra = stream.read(extra_len)
            if len(extra) != extra_len:
                raise BackupError(f"備份檔世代標記不完整：{path.name}")
    except OSError:
        raise BackupError(f"無法讀取備份檔檔頭：{path.name}") from None
    pos = 0
    generation: int | None = None
    while pos + 4 <= len(extra):
        sub_id = extra[pos : pos + 2]
        sub_len = int.from_bytes(extra[pos + 2 : pos + 4], "little")
        end = pos + 4 + sub_len
        if end > len(extra):
            raise BackupError(f"備份檔世代標記格式錯誤：{path.name}")
        if sub_id == _EXTRA_ID and sub_len == 8:
            if generation is not None:
                raise BackupError(f"備份檔有重複世代標記：{path.name}")
            generation = int.from_bytes(extra[pos + 4 : end], "big")
        pos = end
    if pos != len(extra) or generation is None or generation <= 0:
        raise BackupError(f"備份檔缺少有效世代標記：{path.name}")
    return generation


def _next_generation(directory: Path) -> int:
    if not directory.is_dir():
        return 1
    generations = [
        _read_generation(path) for path in directory.glob(BACKUP_PATTERN) if path.is_file()
    ]
    return max(generations, default=0) + 1


def latest_backup(folder: Path | None = None) -> Path | None:
    """最新的備份檔；先比較 gzip 檔頭的遞增世代號，再比較台灣時間檔名。"""
    directory = places.backup_folder() if folder is None else folder
    try:
        directory.stat()
    except FileNotFoundError:
        return None
    except OSError:
        raise BackupError(f"無法讀取備份資料夾：{directory}") from None
    if not directory.is_dir():
        return None
    try:
        found = [path for path in directory.glob(BACKUP_PATTERN) if path.is_file()]
        versions = [(path, _read_generation(path)) for path in found]
    except OSError:
        raise BackupError(f"無法列出備份資料夾：{directory}") from None
    versioned = [generation for _, generation in versions if generation > 0]
    if len(versioned) != len(set(versioned)):
        raise BackupError("備份檔有重複世代，無法判定哪一份最新。")
    found = [path for path, _ in sorted(versions, key=lambda item: (item[1], item[0].name))]
    return found[-1] if found else None


def _rclone_destination(folder: str, name: str) -> str:
    return f"{folder.rstrip('/')}/{name}"


def _rclone_reason(stderr: str, code: int) -> str:
    text = stderr.lower()
    for phrases, reason in RCLONE_REASONS:
        if any(phrase in text for phrase in phrases):
            return reason
    return f"原因不明（rclone 結束代碼 {code}）"


def _run_rclone(args: list[str], deadline: float) -> str:
    executable = shutil.which("rclone")
    if executable is None:
        raise BackupError("已設定 MSA_BACKUP_COPY，但找不到 rclone。")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise BackupError("rclone 作業超過 10 分鐘。")
    command = [executable, *args, "--tpslimit", "1", "--retries", "3"]
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except OSError:
        raise BackupError("無法啟動 rclone。") from None
    try:
        stdout, stderr = process.communicate(timeout=remaining)
    except subprocess.TimeoutExpired:
        _stop_rclone(process)
        raise BackupError("rclone 作業超過 10 分鐘。") from None
    except KeyboardInterrupt:
        _stop_rclone(process)
        raise
    if process.returncode:
        reason = _rclone_reason(stderr or "", process.returncode)
        raise BackupError(f"{RCLONE_ACTIONS[args[0]]}時出錯：{reason}。")
    return stdout or ""


def _stop_rclone(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            with suppress(OSError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def _remote_backups(folder: str, deadline: float) -> list[str]:
    output = _run_rclone(["lsf", "--files-only", folder], deadline)
    return sorted(name for name in output.splitlines() if BACKUP_NAME.fullmatch(name))


def _copy_and_check(archive: Path, folder: str, deadline: float) -> None:
    only = ["--include", archive.name, str(archive.parent), folder]
    # 單檔的 copyto 不理會 --immutable，會蓋掉同名的檔案，所以用 copy。
    # --size-only：大小相同就不傳，修改時間不同也不算衝突；內容是否相同由下一步判定。
    _run_rclone(["copy", "--immutable", "--size-only", *only], deadline)
    # --download：加密的目的地沒有可比的雜湊，不下載就只會比大小。
    _run_rclone(["check", "--one-way", "--download", *only], deadline)


def _remove_old_copies(saved: str, folder: str, deadline: float) -> None:
    for name in _remote_backups(folder, deadline)[:-3]:
        if name != saved:  # 目的地有檔名更新的備份時，剛存的這份也不能刪
            _run_rclone(["deletefile", _rclone_destination(folder, name)], deadline)


def _save_copy(archive: Path) -> tuple[bool, str | None]:
    """另存一份，回傳（是否已存好並核對，失敗原因）。本機備份已經完成，所以失敗不往外拋。"""
    folder = os.environ.get("MSA_BACKUP_COPY")
    if not folder:
        return False, None
    deadline = time.monotonic() + RCLONE_TIMEOUT
    saved = False
    try:
        _copy_and_check(archive, folder, deadline)
        saved = True
        _remove_old_copies(archive.name, folder, deadline)
    except BackupError as error:
        return saved, str(error)
    except KeyboardInterrupt:
        return saved, "已由使用者停止。"
    return True, None


def _restore_remote_backup(folder: str, work: Path, deadline: float) -> Path:
    names = _remote_backups(folder, deadline)
    if not names:
        raise BackupError("rclone 目的地沒有可還原的備份檔。")
    archive = work / names[-1]
    _run_rclone(["copyto", _rclone_destination(folder, names[-1]), str(archive)], deadline)
    return archive


@contextmanager
def _work_dir(work: Path | None) -> Iterator[Path]:
    if work is None:
        with places.working("backup") as folder:
            yield folder
        return
    if not work.is_dir():
        raise BackupError(f"找不到暫存資料夾：{work}")
    with (work / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PlaceError(f"已經有一份「{places.WORK['backup']}」在執行。") from None
        yield work


def _clean_work(folder: Path) -> None:
    for entry in folder.iterdir():
        if entry.name == "lock":
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink(missing_ok=True)


def _check_space(path: Path, needed: int) -> None:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    if usage.free < needed:
        shortfall = needed - usage.free
        raise BackupError(
            f"可用空間不足，還需要 {format_bytes(shortfall)}"
            f"（需要 {format_bytes(needed)}，目前可用 {format_bytes(usage.free)}）。"
        )


def _open_ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _online_copy(source: Path, destination: Path) -> None:
    try:
        with closing(_open_ro(source)) as src_db, closing(sqlite3.connect(destination)) as dst_db:
            src_db.backup(dst_db)
    except sqlite3.OperationalError as error:
        text = str(error).lower()
        code = getattr(error, "sqlite_errorcode", None)
        if (
            code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            or "locked" in text
            or "busy" in text
        ):
            raise BackupError(
                "正式資料庫目前被其他程式占用，無法備份。"
                "原有資料與備份都已保留，請等其他作業結束後再試一次。"
            ) from error
        if code == sqlite3.SQLITE_FULL or "full" in text:
            raise BackupError(
                "磁碟空間不足，無法備份。原有資料與備份都已保留，請騰出空間後再試一次。"
            ) from error
        if (
            code in (sqlite3.SQLITE_READONLY, sqlite3.SQLITE_PERM)
            or "readonly" in text
            or "permission" in text
        ):
            raise BackupError(
                "沒有權限讀取正式資料庫或寫入暫存檔。原有資料與備份都已保留，請確認權限後再試一次。"
            ) from error
        raise BackupError(f"無法讀取正式資料庫：{error}") from error
    except sqlite3.Error as error:
        raise BackupError(f"無法讀取正式資料庫：{error}") from error


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _same_as_latest(copy_sha256: str, latest: Path) -> bool:
    digest = hashlib.sha256()
    try:
        with gzip.open(latest, "rb") as stream:
            while chunk := stream.read(CHUNK_SIZE):
                digest.update(chunk)
    except (OSError, EOFError, zlib.error):
        return False
    return digest.hexdigest() == copy_sha256


def _compress(source: Path, destination: Path, generation: int = 0) -> None:
    try:
        with source.open("rb") as src, destination.open("wb") as raw_out:
            target: io.BufferedWriter | _GzipExtraWriter = (
                _GzipExtraWriter(raw_out, _encode_generation(generation))
                if generation > 0
                else raw_out
            )
            with gzip.GzipFile(
                filename="", mode="wb", compresslevel=COMPRESS_LEVEL, fileobj=target
            ) as gz:
                while chunk := src.read(CHUNK_SIZE):
                    gz.write(chunk)
            raw_out.flush()
            os.fsync(raw_out.fileno())
    except OSError as error:
        raise _explain_os_error(error, "建立備份") or BackupError(
            f"建立備份時發生錯誤：{error}"
        ) from error


def _decompress(source: Path, destination: Path) -> str:
    digest = hashlib.sha256()
    try:
        with gzip.open(source, "rb") as src, destination.open("wb") as out:
            while chunk := src.read(CHUNK_SIZE):
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
    except OSError as error:
        raise _explain_os_error(error, "解壓縮備份") or BackupError(
            f"備份檔無法解壓縮或已損壞：{error}"
        ) from error
    except (EOFError, zlib.error) as error:
        raise BackupError(f"備份檔無法解壓縮或已損壞：{error}") from error
    return digest.hexdigest()


def _quick_check(path: Path) -> None:
    try:
        with closing(_open_ro(path)) as db:
            rows = db.execute("PRAGMA quick_check").fetchall()
    except sqlite3.Error as error:
        raise BackupError(f"資料庫已損壞：{error}") from error
    if rows != [("ok",)]:
        detail = rows[0][0] if rows else "無結果"
        raise BackupError(f"資料庫檢查不通過：{detail}")


def _schema(db: sqlite3.Connection) -> list[tuple[str, str, str, str | None]]:
    return db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
    ).fetchall()


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _order_columns(db: sqlite3.Connection, table: str) -> str:
    cols = db.execute(f"PRAGMA table_xinfo({_quote(table)})").fetchall()
    pk = [col[1] for col in sorted((c for c in cols if c[5] > 0), key=lambda c: c[5])]
    chosen = pk or [col[1] for col in cols]
    return ", ".join(_quote(name) for name in chosen)


def _check_store_schema(path: Path) -> None:
    try:
        with closing(Store(path, read_only=True)):
            pass
    except StoreError as error:
        raise BackupError(f"資料庫結構不符：{error}") from error


def verify_equal(copy_path: Path, restored_path: Path) -> dict[str, int]:
    """核對結構、觸發條件、每張表的筆數與內容都和複本完全相同。"""
    counts: dict[str, int] = {}
    try:
        with closing(_open_ro(copy_path)) as copy_db, closing(_open_ro(restored_path)) as rest_db:
            copy_schema = _schema(copy_db)
            rest_schema = _schema(rest_db)
            if copy_schema != rest_schema:
                raise BackupError("還原後的結構或觸發條件與複本不同。")
            _check_store_schema(restored_path)
            tables = [name for kind, name, _, _ in copy_schema if kind == "table"]
            for table in tables:
                quoted = _quote(table)
                (copy_count,) = copy_db.execute(f"SELECT count(*) FROM {quoted}").fetchone()
                (rest_count,) = rest_db.execute(f"SELECT count(*) FROM {quoted}").fetchone()
                if copy_count != rest_count:
                    raise BackupError(
                        f"表 {table} 的筆數與複本不同（複本 {copy_count}，還原 {rest_count}）。"
                    )
                order = _order_columns(copy_db, table)
                query = f"SELECT * FROM {quoted} ORDER BY {order}"
                left = copy_db.execute(query)
                right = rest_db.execute(query)
                seen = 0
                while True:
                    left_rows = left.fetchmany(COMPARE_BATCH)
                    right_rows = right.fetchmany(COMPARE_BATCH)
                    if left_rows != right_rows:
                        raise BackupError(f"表 {table} 的內容與複本不同。")
                    if not left_rows:
                        break
                    seen += len(left_rows)
                if seen != copy_count:
                    raise BackupError(f"表 {table} 的讀取筆數與預期不符。")
                counts[table] = copy_count
    except sqlite3.Error as error:
        raise BackupError(f"核對資料庫內容時發生錯誤：{error}") from error
    return counts


def verify_restored(restored_path: Path, expected_sha256: str | None = None) -> dict[str, int]:
    """核對解壓縮後的資料庫：內容雜湊、quick_check、結構與每張表皆可讀。"""
    if expected_sha256 is not None and _sha256_file(restored_path) != expected_sha256:
        raise BackupError("還原檔案寫入內容不符。")
    _quick_check(restored_path)
    _check_store_schema(restored_path)
    counts: dict[str, int] = {}
    try:
        with closing(_open_ro(restored_path)) as db:
            tables = [name for kind, name, _, _ in _schema(db) if kind == "table"]
            for table in tables:
                quoted = _quote(table)
                (total,) = db.execute(f"SELECT count(*) FROM {quoted}").fetchone()
                order = _order_columns(db, table)
                cursor = db.execute(f"SELECT * FROM {quoted} ORDER BY {order}")
                seen = 0
                while batch := cursor.fetchmany(COMPARE_BATCH):
                    seen += len(batch)
                if seen != total:
                    raise BackupError(f"表 {table} 的讀取筆數與預期不符。")
                counts[table] = total
    except sqlite3.Error as error:
        raise BackupError(f"核對還原資料庫時發生錯誤：{error}") from error
    return counts


def backup(
    source: Path | None = None,
    destination: Path | None = None,
    work: Path | None = None,
    now: Callable[[], datetime] | None = None,
) -> BackupResult:
    """備份正式資料庫。任何一步失敗，前一份備份都會完整保留。

    本機備份完成後才另存；另存失敗不會拋出，原因在結果的 copy_error。
    """
    started = time.monotonic()
    src = places.DATABASE if source is None else source
    dest_dir = places.backup_folder() if destination is None else destination
    if not src.is_file():
        raise BackupError("找不到正式資料庫，無法備份。")
    source_size = src.stat().st_size
    needed = source_size * 3 + EXTRA_SPACE

    try:
        with _work_dir(work) as folder:
            _clean_work(folder)
            _check_space(folder, needed)
            _check_space(dest_dir, source_size + EXTRA_SPACE)

            copy_path = folder / "copy.db"
            staged_gz = folder / "archive.db.gz"
            restored_path = folder / "restored.db"

            try:
                t0 = time.monotonic()
                _online_copy(src, copy_path)
                t_copy = time.monotonic() - t0

                copy_sha = _sha256_file(copy_path)
                latest = latest_backup(dest_dir)
                if latest is not None and _same_as_latest(copy_sha, latest):
                    _clean_work(folder)
                    total = time.monotonic() - started
                    timings = BackupTimings(t_copy, 0.0, 0.0, 0.0, 0.0, 0.0, total)
                    size = latest.stat().st_size
                    return BackupResult(latest, size, True, timings, *_save_copy(latest))

                stamp = (now() if now else datetime.now(TAIPEI)).astimezone(TAIPEI)
                name = f"msa-{stamp.strftime('%Y%m%d-%H%M%S')}.db.gz"
                generation = _next_generation(dest_dir)

                t0 = time.monotonic()
                _compress(copy_path, staged_gz, generation)
                t_compress = time.monotonic() - t0

                t0 = time.monotonic()
                _decompress(staged_gz, restored_path)
                t_decompress = time.monotonic() - t0

                t0 = time.monotonic()
                _quick_check(restored_path)
                t_quick = time.monotonic() - t0

                t0 = time.monotonic()
                verify_equal(copy_path, restored_path)
                t_verify = time.monotonic() - t0

                t0 = time.monotonic()
                published = places.publish_backup(staged_gz, name, dest_dir)
                t_publish = time.monotonic() - t0
                size = published.stat().st_size
                total = time.monotonic() - started
                saved = _save_copy(published)
            finally:
                with suppress(OSError):
                    _clean_work(folder)
    except OSError as error:
        raise _explain_os_error(error, "建立備份") or BackupError(
            f"建立備份時發生錯誤：{error}"
        ) from error

    timings = BackupTimings(t_copy, t_compress, t_decompress, t_quick, t_verify, t_publish, total)
    return BackupResult(published, size, False, timings, *saved)


def restore(
    source: Path | None = None,
    destination: Path | None = None,
    work: Path | None = None,
) -> RestoreResult:
    """從備份還原正式資料庫。已經有正式資料庫或舊的日誌檔時一律拒絕，不覆蓋。"""
    started = time.monotonic()
    target = places.DATABASE if destination is None else destination
    target_exists = target.exists()
    if target_exists:
        endings = ("-journal", "-wal", "-shm")
        sidecars = [target.with_name(target.name + ending) for ending in endings]
        if any(path.exists() for path in sidecars):
            raise PlaceError("正式資料庫旁還有日誌檔，不會把它當成已完成的還原。")
    else:
        places.check_vacant(target)

    if source is None:
        archive = latest_backup()
    elif source.is_dir():
        archive = latest_backup(source)
    else:
        archive = source
    remote_destination = os.environ.get("MSA_BACKUP_COPY") if source is None else None
    if (archive is None or not archive.is_file()) and not remote_destination:
        raise BackupError("找不到備份檔案，無法還原。")

    interrupted = False
    sha: str | None = None
    tables: dict[str, int] = {}
    size = 0
    matched_existing = False
    t_decompress = t_quick = t_verify = t_publish = 0.0
    try:
        with _work_dir(work) as folder:
            _clean_work(folder)
            restored_path = folder / "restored.db"
            try:
                if (archive is None or not archive.is_file()) and remote_destination:
                    archive = _restore_remote_backup(
                        remote_destination, folder, time.monotonic() + RCLONE_TIMEOUT
                    )
                if archive is None or not archive.is_file():
                    raise BackupError("找不到備份檔案，無法還原。")
                needed = archive.stat().st_size * 8 + EXTRA_SPACE
                _check_space(folder, needed)
                _check_space(target.parent, needed)
                t0 = time.monotonic()
                sha = _decompress(archive, restored_path)
                t_decompress = time.monotonic() - t0

                t0 = time.monotonic()
                _quick_check(restored_path)
                t_quick = time.monotonic() - t0

                t0 = time.monotonic()
                tables = verify_restored(restored_path, expected_sha256=sha)
                t_verify = time.monotonic() - t0

                if target.exists():
                    if _sha256_file(target) != sha:
                        raise PlaceError("已經有正式資料庫，不會覆蓋。")
                    tables = verify_restored(target, expected_sha256=sha)
                    size = target.stat().st_size
                    matched_existing = True
                else:
                    t0 = time.monotonic()
                    places.publish(restored_path, target)
                    t_publish = time.monotonic() - t0
                    size = target.stat().st_size
            except KeyboardInterrupt:
                if sha is None or not target.is_file():
                    raise
                tables = verify_restored(target, expected_sha256=sha)
                size = target.stat().st_size
                interrupted = True
            finally:
                with suppress(OSError):
                    _clean_work(folder)
    except KeyboardInterrupt:
        if sha is None or not target.is_file():
            raise
        tables = verify_restored(target, expected_sha256=sha)
        size = target.stat().st_size
        interrupted = True
    except OSError as error:
        raise _explain_os_error(error, "還原備份") or BackupError(
            f"還原備份時發生錯誤：{error}"
        ) from error

    timings = RestoreTimings(t_decompress, t_quick, t_verify, t_publish, time.monotonic() - started)
    return RestoreResult(
        archive,
        target,
        size,
        tables,
        timings,
        interrupted=interrupted,
        sha256=sha,
        matched_existing=matched_existing,
    )
