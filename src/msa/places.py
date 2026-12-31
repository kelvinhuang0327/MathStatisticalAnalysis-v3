"""目錄規範的唯一來源：哪些檔案能放在哪裡、由誰寫、什麼時候清掉。

- 測試與推送前檢查都照這份清單擋下放錯位置的檔案；README 的目錄表也由這裡產生。
- 沒有適合的位置時先問 Owner。Owner 同意後才修改這份清單。
- 程式要建立資料夾，只能透過這個模組。
"""

import errno
import fcntl
import os
import re
import shutil
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import NamedTuple


class Place(NamedTuple):
    folder: str  # 結尾有斜線；根目錄是空字串
    files: tuple[str, ...]  # 星號代表檔名的任意部分，不包含下層目錄
    purpose: str


# 會提交到公開庫的檔案。
PUBLIC = (
    Place(
        "",
        (
            "AGENTS.md", "CLAUDE.md", "LICENSE", "README.md", "msa", "pyproject.toml", "uv.lock",
            ".gitignore", ".python-version",
        ),
        "說明、規則、設定，以及唯一的指令",
    ),
    Place(".githooks/", ("pre-push",), "推送前檢查"),
    Place(".github/workflows/", ("*.yml",), "GitHub 自動測試"),
    Place("src/msa/", ("*.py",), "後端。一個檔案只負責一件事"),
    Place("src/msa/legacy/", ("*.py", "baseline.json"), "讀取舊系統、轉換與比對。切換後整個刪除"),
    Place("src/msa/strategies/", ("*.py",), "策略的登記與共同介面"),
    Place("src/msa/strategies/b649/", ("*.py",), "只給 B649 用的策略"),
    Place("src/msa/strategies/p638/", ("*.py",), "只給 P638 用的策略"),
    Place("src/msa/strategies/t539/", ("*.py",), "只給 T539 用的策略"),
    Place("src/msa/strategies/shared/", ("*.py",), "兩個以上類別共用的策略程式"),
    Place(
        "src/msa/strategies/tables/", ("*.json",),
        "策略的固定參數表。逐期組合與成績不能放",
    ),
    Place(
        "frontend/",
        (
            "index.html", "package.json", "package-lock.json", "tsconfig.json", "tsconfig.*.json",
            "vite.config.ts",
        ),
        "畫面的設定",
    ),
    Place("frontend/public/", ("*.svg",), "圖示"),
    Place("frontend/src/", ("*.vue", "*.ts", "*.css"), "畫面共用的程式與樣式"),
    Place("frontend/src/views/", ("*View.vue",), "一個畫面一個檔案"),
    Place("frontend/src/components/", ("*.vue",), "畫面共用的元件與策略詳情抽屜"),
    Place("frontend/tests/", ("*.test.ts",), "畫面測試"),
    Place(
        "tests/", ("test_*.py", "legacy_sample.py", "public_safety.py", "reference.py"),
        "後端測試、推送前檢查，以及獨立的核對程式",
    ),
)  # fmt: skip

# 只留在這台電腦的資料。除了 data/upload/，都只由 ./msa run 建立、寫入與清除。
LOCAL = (
    Place(
        "data/",
        ("msa.db", "msa.db-wal", "msa.db-shm", "msa.db-journal"),
        "唯一的正式資料庫。核對過才會放進來",
    ),
    Place("data/backup/", ("msa-*.db.gz",), "正式資料庫的備份，只留最新一份"),
    Place("data/warm/ranking/", ("*.warm",), "排行用的暖機狀態，只算到挑選期終點（階段 10）"),
    Place("data/warm/next/", ("*.warm",), "預測下一期用的暖機狀態，排行不能讀（階段 10）"),
    Place("data/upload/", ("*",), "你放進來的期次檔案。程式只讀，不改也不刪"),
)

# 每種工作固定一個暫存資料夾，同時只能跑一份；完成後由程式刪除，中斷時留著接續。
WORK = {
    "convert": "把舊正式庫轉進新資料庫",
    "backfill": "補算缺少的期數",
    "backup": "備份與還原正式資料庫",
    "import": "轉入等待匯入的結果（階段 12）",
}

# 工具自己產生、隨時可以刪掉重建的東西。
CACHES = (
    ".venv/", ".pytest_cache/", ".ruff_cache/", "frontend/node_modules/", "frontend/dist/",
    ".claude/",
)  # fmt: skip
CACHE_NAMES = ("__pycache__", ".DS_Store")

# 檔名不帶日期、任務代號或版次，改版就改原檔。策略沿用自己的名稱，不受此限。
_DATED = re.compile(r"(?:19|20)\d{6}|(?:^|[-_.])[rv]\d+(?=[-_.]|$)", re.IGNORECASE)


def _matches(place: Place, path: str) -> bool:
    name = path.rpartition("/")[2]
    return path == place.folder + name and any(
        re.fullmatch(".+".join(map(re.escape, pattern.split("*"))), name) for pattern in place.files
    )


def misplaced(paths: Iterable[str]) -> list[str]:
    """公開庫裡放錯位置或命名不合規範的檔案。"""
    problems: list[str] = []
    for path in paths:
        if not any(_matches(place, path) for place in PUBLIC):
            problems.append(f"{path}：不在目錄規範裡。先問 Owner，不要自己新增位置")
        elif not path.startswith("src/msa/strategies/") and _DATED.search(path.rpartition("/")[2]):
            problems.append(f"{path}：檔名不能帶日期、任務代號或版次")
    return problems


def stray(paths: Iterable[str]) -> list[str]:
    """不會提交、但出現在專案資料夾裡的東西，只能是快取或 data/、work/ 裡規定的內容。"""
    problems: list[str] = []
    for path in paths:
        if (
            path.startswith(CACHES)
            or any(name in path.split("/") for name in CACHE_NAMES)
            or any(_matches(place, path) for place in LOCAL)
            or (path.startswith("work/") and path.split("/")[1] in WORK and path.count("/") > 1)
        ):
            continue
        problems.append(f"{path}：不在目錄規範裡。先看清楚內容，再問 Owner 要不要留")
    return problems


def table() -> str:
    """README 的目錄表。"""
    rows = ["| 位置 | 可以放的檔案 | 用途 |", "|---|---|---|"]
    for place in PUBLIC + LOCAL:
        files = "、".join(f"`{name}`" if name != "*" else "不限" for name in place.files)
        rows.append(f"| `{place.folder or '最上層'}` | {files} | {place.purpose} |")
    rows += [f"| `work/{name}/` | 程式自己的暫存 | {purpose} |" for name, purpose in WORK.items()]
    return "\n".join(rows)


def _main_checkout(root: Path) -> Path:
    """工作樹的 .git 是一個檔案，內容指向主資料夾。"""
    git = root / ".git"
    if git.is_file():
        return Path(git.read_text(encoding="utf-8").removeprefix("gitdir:").strip()).parents[2]
    return root


ROOT = Path(__file__).resolve().parents[2]
MAIN = _main_checkout(ROOT)
DATABASE = MAIN / "data" / "msa.db"
UPLOAD = MAIN / "data" / "upload"


def backup_folder() -> Path:
    return MAIN / "data" / "backup"


class PlaceError(Exception):
    """現在不能使用這個位置，訊息直接顯示給使用者。"""


@contextmanager
def working(purpose: str) -> Iterator[Path]:
    """取得這種工作的暫存資料夾。正常結束就刪除；中途出錯會留下，下次接續。"""
    if purpose not in WORK:
        raise ValueError(f"目錄規範沒有這種工作：{purpose}")
    if ROOT != MAIN:
        raise PlaceError("工作樹只能讀正式資料。請到主資料夾執行。")
    folder = MAIN / "work" / purpose
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "lock").open("w") as lock:
        try:
            # 程式結束或當掉時，系統會自動放開，不會留下解不開的鎖。
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PlaceError(f"已經有一份「{WORK[purpose]}」在執行。") from None
        yield folder
        shutil.rmtree(folder)


def work_states() -> dict[str, bool]:
    """留有暫存資料夾的工作，以及現在是不是正在執行。沒有在執行就是中斷了，等待接續。"""
    states: dict[str, bool] = {}
    for purpose in WORK:
        try:
            with (MAIN / "work" / purpose / "lock").open() as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    states[purpose] = False
                except OSError:
                    states[purpose] = True
        except FileNotFoundError:
            continue
    return states


def check_vacant(target: Path) -> None:
    """正式位置必須是空的。SQLite 會把旁邊的舊日誌檔寫進新放的資料庫，所以日誌檔也不能有。"""
    if target.exists():
        raise PlaceError("已經有正式資料庫，不會覆蓋。")
    beside = [target.with_name(target.name + end) for end in ("-journal", "-wal", "-shm")]
    left = "、".join(path.name for path in beside if path.exists())
    if left:
        raise PlaceError(
            f"{target.parent.name}/ 裡還有舊資料庫留下的 {left}，會混進新的資料庫。"
            "請先把它移到別的地方，再執行一次。"
        )


def _publish_error(error: OSError, action: str) -> PlaceError | None:
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return PlaceError(
            f"磁碟空間不足，無法{action}。原有資料與備份都已保留，請騰出空間後再試一次。"
        )
    if isinstance(error, PermissionError) or error.errno in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    ):
        return PlaceError(
            f"沒有權限，無法{action}。原有資料與備份都已保留，請確認資料夾與檔案權限後再試一次。"
        )
    return None


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        with suppress(OSError):
            os.fsync(fd)
    finally:
        os.close(fd)


def publish(finished: Path, destination: Path | None = None) -> None:
    """把核對過的資料庫放到正式位置。那裡已經有資料庫或舊的日誌檔時拒絕，不覆蓋。"""
    target = DATABASE if destination is None else destination
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        if explained := _publish_error(error, "建立正式資料庫資料夾"):
            raise explained from error
        raise
    check_vacant(target)
    try:
        target.hardlink_to(finished)  # 目的地已存在時會失敗，不會蓋掉
    except FileExistsError:
        raise PlaceError("已經有正式資料庫，不會覆蓋。") from None
    except OSError as error:
        if error.errno != errno.EXDEV:
            if explained := _publish_error(error, "放入正式資料庫"):
                raise explained from error
            raise
        staged = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except OSError as stage_error:
            if explained := _publish_error(stage_error, "寫入暫存資料庫"):
                raise explained from stage_error
            raise
        try:
            with os.fdopen(fd, "wb") as out, finished.open("rb") as src:
                shutil.copyfileobj(src, out)
                out.flush()
                os.fsync(out.fileno())
            check_vacant(target)
            try:
                os.link(staged, target)
            except FileExistsError:
                raise PlaceError("已經有正式資料庫，不會覆蓋。") from None
            except OSError as link_error:
                if explained := _publish_error(link_error, "放入正式資料庫"):
                    raise explained from link_error
                if link_error.errno in (errno.EXDEV, errno.EOPNOTSUPP):
                    raise PlaceError(
                        "目前的檔案系統不支援安全發布還原資料庫；正式位置沒有被更動，請改在可建立硬連結的磁碟還原。"
                    ) from link_error
                raise
        except OSError as copy_error:
            staged.unlink(missing_ok=True)
            if explained := _publish_error(copy_error, "放入正式資料庫"):
                raise explained from copy_error
            raise
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
        finally:
            staged.unlink(missing_ok=True)
    for stale in target.parent.glob(f".{target.name}.*.tmp"):
        with suppress(OSError):
            stale.unlink(missing_ok=True)
    _fsync_dir(target.parent)
    finished.unlink(missing_ok=True)


def publish_backup(finished: Path, name: str, folder: Path | None = None) -> Path:
    """把核對過的備份放進 data/backup/，放好之後才刪掉前一份。"""
    if "/" in name or not re.fullmatch(r"msa-.+\.db\.gz", name):
        raise ValueError(f"備份檔名不合規範：{name}")
    directory = backup_folder() if folder is None else folder
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        if explained := _publish_error(error, "建立備份資料夾"):
            raise explained from error
        raise
    target = directory / name
    previous = [path for path in directory.glob("msa-*.db.gz") if path != target]
    try:
        os.replace(finished, target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            if explained := _publish_error(error, "放入新備份"):
                raise explained from error
            raise
        staged = directory / f".{name}.tmp"
        try:
            with finished.open("rb") as src, staged.open("wb") as out:
                shutil.copyfileobj(src, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(staged, target)
        except OSError as copy_error:
            staged.unlink(missing_ok=True)
            if explained := _publish_error(copy_error, "放入新備份"):
                raise explained from copy_error
            raise
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
        finished.unlink(missing_ok=True)
    _fsync_dir(directory)
    for old in previous:
        with suppress(OSError):
            old.unlink(missing_ok=True)
    return target
