"""期次更新：從官方網站、上傳資料夾或手動輸入取得期次，和已有的資料核對後才寫入。

- 只從最後一期往後接，中間缺了就停在那裡，不跳過。
- 內容相同就略過；同一期有不同的內容時不寫入，列出來讓使用者選。
"""

import csv
import errno
import io
import json
import re
import ssl
import zipfile
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from datetime import date
from http.client import HTTPException
from pathlib import Path
from typing import Any, NamedTuple
from urllib.error import URLError
from urllib.request import Request, urlopen

from msa import CATEGORIES, places
from msa.groups import SHAPES, pack_outcome
from msa.periods import Phase
from msa.store import PendingConflict, PendingOption, Store

OFFICIAL = "官方網站"
MANUAL = "手動輸入"

_API = "https://api.taiwanlottery.com/TLCAPIWeB/Lottery"
_ENDPOINTS = {
    "B649": ("Lotto649Result", "lotto649Res"),
    "P638": ("SuperLotto638Result", "superLotto638Res"),
    "T539": ("Daily539Result", "daily539Res"),
}
_PAGE_SIZE = 200
_MAX_PAGES = 50
_MAX_BYTES = 8_000_000
_TIMEOUT = 15

# 上傳資料夾安全上限（遠高於數十年的正常使用量）。
MAX_UPLOAD_BYTES = 100_000_000
MAX_UPLOAD_FILES = 100
MAX_ZIP_FILES = 200
MAX_UPLOAD_ROWS = 200_000

# 官方下載檔裡的名稱。只用來認檔案，畫面不顯示。
_NAMES = {"大樂透": "B649", "威力彩": "P638", "今彩539": "T539"} | {c: c for c in CATEGORIES}
_CATEGORY_HEADERS = ("遊戲名稱", "活動名稱", "類別")
_PERIOD_HEADERS = ("期別", "期號")
_DATE_HEADERS = ("開獎日期", "日期")
_NUMBER_HEADERS = ("獎號", "號碼")
_SECOND_HEADERS = ("特別號", "特別號碼", "第二區", "第二區號")

LONGEST_BREAK = 7
"""跨年時期號從 1 重新開始，看不出前一年最後缺了幾期；相隔超過這麼多天就當作有缺。"""


class IntakeError(Exception):
    """期次資料拿不到或看不懂，訊息直接顯示給使用者。"""


class UploadLimitError(IntakeError):
    """上傳資料夾超過安全上限，什麼都不寫入。"""


def _format_bytes(size: int) -> str:
    if size >= 1_000_000:
        return f"{size // 1_000_000} MB"
    return f"{size:,} bytes"


def _explain_os_error(error: OSError, action: str) -> IntakeError | None:
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return IntakeError(f"磁碟空間不足，無法{action}。原有資料已保留，請騰出空間後再試一次。")
    if isinstance(error, PermissionError) or error.errno in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    ):
        return IntakeError(
            f"沒有權限，無法{action}。原有資料已保留，請確認資料夾與檔案權限後再試一次。"
        )
    return None


class Found(NamedTuple):
    category: str
    period: int
    date: str
    outcome: int
    source: str

    @property
    def content(self) -> tuple[str, int]:
        return self.date, self.outcome


class Conflict(NamedTuple):
    """同一期有不同的內容。stored 是資料庫裡的，還沒有這一期就是空的。"""

    category: str
    period: int
    stored: tuple[str, int] | None
    options: tuple[Found, ...]
    fixed: bool  # 挑選期的資料已經核對過，不能改


class Comparison(NamedTuple):
    category: str
    new: tuple[Found, ...]
    conflicts: tuple[Conflict, ...]
    gap: int | None  # 缺這一期，後面的都先不加入


def check(
    category: str, period: int, day: str, numbers: Iterable[int], second: int | None, source: str
) -> Found:
    """一期的內容是否合規則。"""
    try:
        when = date.fromisoformat(day)
        outcome = pack_outcome(category, numbers, second)
    except (KeyError, ValueError) as error:
        raise IntakeError(f"{source}：{category} 第 {period} 期的內容不對：{error}") from error
    if not 1 <= period % 1_000_000 <= 999 or not 96 <= period // 1_000_000 <= 999:
        raise IntakeError(f"{source}：{category} 沒有第 {period} 期")
    if when > date.today():
        raise IntakeError(f"{source}：{category} 第 {period} 期的日期 {day} 還沒到")
    return Found(category, period, when.isoformat(), outcome, source)


def _verified() -> ssl.SSLContext:
    """照常驗證簽發者與網址。

    只略過 Python 3.13 新增的格式檢查：官方網站的憑證缺少一個非必要的欄位，瀏覽器都接受。
    """
    context = ssl.create_default_context()
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def _download(url: str) -> bytes:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=_TIMEOUT, context=_verified()) as response:
        body: bytes = response.read(_MAX_BYTES + 1)
    return body


def official(
    category: str, after: int, download: Callable[[str], bytes] = _download
) -> list[Found]:
    """官方網站上比 after 新的期次；同一頁裡較舊的也一併交回，用來核對。"""
    endpoint, key = _ENDPOINTS[category]
    # 官方網站不照月份篩選，但沒有帶月份就不回資料。
    months = f"startMonth=2007-01&endMonth={date.today():%Y-%m}"
    found: list[Found] = []
    for page in range(1, _MAX_PAGES + 1):
        url = f"{_API}/{endpoint}?pageNum={page}&pageSize={_PAGE_SIZE}&{months}"
        try:
            body = download(url)
        except (OSError, HTTPException) as error:
            reason = error.reason if isinstance(error, URLError) else error
            if isinstance(reason, ssl.SSLCertVerificationError):
                raise IntakeError(
                    f"無法確認連到的是官方網站（{getattr(reason, 'verify_message', reason)}）。"
                    "常見原因是公司網路攔截加密連線，請換網路再試。"
                ) from error
            raise IntakeError("連不上官方網站。請確認網路，或改用上傳資料夾。") from error
        rows = _official_rows(category, key, body)
        found += rows
        if len(rows) < _PAGE_SIZE or min(row.period for row in rows) <= after:
            return found
    raise IntakeError(f"官方網站的 {category} 資料太多頁，先停下來確認")


def _official_rows(category: str, key: str, body: bytes) -> list[Found]:
    size = SHAPES[category].size
    try:
        answer: Any = json.loads(body)
        if len(body) > _MAX_BYTES or answer["rtCode"] != 0:
            raise ValueError("官方網站回報錯誤")
        rows = []
        for row in answer["content"][key]:
            numbers = row["drawNumberSize"]
            second = numbers[size] if len(numbers) == size + 1 else None
            if len(numbers) not in (size, size + 1):
                raise ValueError("號碼的個數不對")
            day = str(row["lotteryDate"])[:10]
            rows.append(check(category, int(row["period"]), day, numbers[:size], second, OFFICIAL))
        return rows
    except (KeyError, TypeError, ValueError) as error:
        raise IntakeError(f"官方網站的 {category} 資料格式和以前不同：{error}") from error


def folder(path: Path) -> list[Found]:
    """上傳資料夾裡的全部檔案：官方下載的 CSV，或裝著 CSV 的 ZIP。其他類別的檔案略過。"""
    try:
        if not path.is_dir():
            return []
        files = [file for file in sorted(path.glob("*")) if not file.name.startswith(".")]
        if len(files) > MAX_UPLOAD_FILES:
            raise UploadLimitError(
                f"上傳資料夾的檔案數超過上限（最多 {MAX_UPLOAD_FILES} 個），沒有寫入任何期次"
            )
        raw_total = 0
        for file in files:
            if file.is_file():
                raw_total += file.stat().st_size
                if raw_total > MAX_UPLOAD_BYTES:
                    raise UploadLimitError(
                        f"上傳資料夾的總大小超過上限（最多 {_format_bytes(MAX_UPLOAD_BYTES)}），"
                        "沒有寫入任何期次"
                    )
        found: list[Found] = []
        remaining_bytes = MAX_UPLOAD_BYTES
        remaining_rows = MAX_UPLOAD_ROWS
        for file in files:
            tables, remaining_bytes = _read_tables(file, remaining_bytes)
            for name, content in tables:
                rows, seen = _table_rows(name, content, remaining_rows)
                remaining_rows -= seen
                found += rows
        return found
    except OSError as error:
        raise _explain_os_error(error, "讀取上傳資料夾") or IntakeError(
            f"無法讀取上傳資料夾：{error}"
        ) from error


def _read_tables(file: Path, remaining_bytes: int) -> tuple[list[tuple[str, bytes]], int]:
    size = file.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise UploadLimitError(
            f"上傳資料夾的總大小超過上限（最多 {_format_bytes(MAX_UPLOAD_BYTES)}），"
            "沒有寫入任何期次"
        )
    if size > _MAX_BYTES:
        raise IntakeError(f"{file.name}：檔案太大")
    tables: list[tuple[str, bytes]] = []
    if file.suffix.lower() == ".csv":
        data = file.read_bytes()
        if len(data) > remaining_bytes:
            raise UploadLimitError(
                f"上傳資料夾的總大小超過上限（最多 {_format_bytes(MAX_UPLOAD_BYTES)}），"
                "沒有寫入任何期次"
            )
        remaining_bytes -= len(data)
        tables.append((file.name, data))
    elif file.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(file) as archive:
                infos = archive.infolist()
                if len(infos) > MAX_ZIP_FILES:
                    raise UploadLimitError(
                        f"{file.name}：壓縮檔內的檔案數超過上限（最多 {MAX_ZIP_FILES} 個），"
                        "沒有寫入任何期次"
                    )
                members = [m for m in infos if m.filename.lower().endswith(".csv")]
                declared = sum(member.file_size for member in members)
                if declared > remaining_bytes:
                    raise UploadLimitError(
                        f"上傳資料夾的總大小超過上限（最多 {_format_bytes(MAX_UPLOAD_BYTES)}），"
                        "沒有寫入任何期次"
                    )
                if declared > _MAX_BYTES * 5:
                    raise IntakeError(f"{file.name}：解開後太大")
                zip_bytes = 0
                for member in members:
                    limit = min(remaining_bytes, _MAX_BYTES * 5 - zip_bytes)
                    with archive.open(member) as stream:
                        data = stream.read(limit + 1)
                    if len(data) > remaining_bytes:
                        limit_label = _format_bytes(MAX_UPLOAD_BYTES)
                        raise UploadLimitError(
                            f"上傳資料夾的總大小超過上限（最多 {limit_label}），沒有寫入任何期次"
                        )
                    if zip_bytes + len(data) > _MAX_BYTES * 5:
                        raise IntakeError(f"{file.name}：解開後太大")
                    zip_bytes += len(data)
                    remaining_bytes -= len(data)
                    tables.append((f"{file.name}／{member.filename}", data))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
            raise IntakeError(f"{file.name}：無法解開") from error
    else:
        raise IntakeError(f"{file.name}：只能讀 CSV，或裝著 CSV 的 ZIP")
    return tables, remaining_bytes


def _table_rows(
    name: str, content: bytes, remaining_rows: int = MAX_UPLOAD_ROWS
) -> tuple[list[Found], int]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("cp950")
        except UnicodeDecodeError as error:
            raise IntakeError(f"{name}：看不懂文字編碼") from error
    found = []
    rows_seen = 0
    for line, row in enumerate(csv.DictReader(io.StringIO(text)), 2):
        rows_seen += 1
        if rows_seen > remaining_rows:
            raise UploadLimitError(
                f"上傳資料夾的總筆數超過上限（最多 {MAX_UPLOAD_ROWS:,} 筆），沒有寫入任何期次"
            )
        cells = {str(k).strip(): (v or "").strip() for k, v in row.items() if isinstance(v, str)}
        category = _NAMES.get(_first(cells, _CATEGORY_HEADERS))
        if category is None:
            continue
        size = SHAPES[category].size
        numbers = [_first(cells, [f"{h}{i}" for h in _NUMBER_HEADERS]) for i in range(1, size + 1)]
        second = _first(cells, _SECOND_HEADERS)
        period = _first(cells, _PERIOD_HEADERS)
        day = "-".join(part.zfill(2) for part in re.split(r"[-/.]", _first(cells, _DATE_HEADERS)))
        if not all(value.isascii() and value.isdigit() for value in (*numbers, period)) or (
            second and not (second.isascii() and second.isdigit())
        ):
            raise IntakeError(f"{name} 第 {line} 行：期號或號碼不是數字，或缺少欄位")
        found.append(
            check(
                category, int(period), day, map(int, numbers), int(second) if second else None,
                f"{name}",
            )
        )  # fmt: skip
    return found, rows_seen


def _first(cells: dict[str, str], headers: Iterable[str]) -> str:
    return next((cells[header] for header in headers if cells.get(header)), "")


def last_period(store: Store, category: str) -> tuple[int, str]:
    found = store.db.execute(
        "SELECT period,date FROM period WHERE category=? ORDER BY period DESC LIMIT 1", (category,)
    ).fetchone()
    if not found:
        raise IntakeError(f"{category} 還沒有任何期次。先轉入舊系統的結果。")
    return int(found[0]), str(found[1])


def follows(earlier: tuple[int, str], later: tuple[int, str]) -> bool:
    """later 是不是緊接在 earlier 後面的一期。"""
    days = (date.fromisoformat(later[1]) - date.fromisoformat(earlier[1])).days
    if days < 0:
        return False
    if later[0] == earlier[0] + 1:
        return True
    return later[0] == (earlier[0] // 1_000_000 + 1) * 1_000_000 + 1 and days <= LONGEST_BREAK


def compare(
    store: Store,
    category: str,
    found: Iterable[Found],
    chosen: dict[tuple[str, int], tuple[str, int]] | None = None,
) -> Comparison:
    """和資料庫核對。chosen 是使用者對還沒寫入的期次做過的選擇。"""
    options: dict[int, dict[tuple[str, int], Found]] = {}
    for item in found:
        if item.category == category:
            options.setdefault(item.period, {}).setdefault(item.content, item)
    stored = {
        period: (day, outcome, phase)
        for period, day, outcome, phase in store.db.execute(
            "SELECT period,date,outcome,phase FROM period WHERE category=?", (category,)
        )
    }
    last = last_period(store, category)
    new: list[Found] = []
    conflicts: list[Conflict] = []
    gap = None
    for period, contents in sorted(options.items()):
        if period in stored:
            day, outcome, phase = stored[period]
            others = tuple(item for key, item in contents.items() if key != (day, outcome))
            if others:
                conflicts.append(
                    Conflict(category, period, (day, outcome), others, phase == Phase.SELECTION)
                )
            continue
        if gap is not None or period < last[0]:
            continue
        pick = (chosen or {}).get((category, period))
        if len(contents) > 1 and pick not in contents:
            conflicts.append(Conflict(category, period, None, tuple(contents.values()), False))
            break  # 後面的要接在這一期之後，等選好再加
        item = contents[pick] if pick in contents else next(iter(contents.values()))
        if not follows(last, (item.period, item.date)):
            gap = last[0] + 1
            break
        new.append(item)
        last = (item.period, item.date)
    return Comparison(category, tuple(new), tuple(conflicts), gap)


class Updated(NamedTuple):
    """一次更新的結果。"""

    added: dict[str, int]
    conflicts: tuple[Conflict, ...]
    gaps: dict[str, int]
    problems: tuple[str, ...]


class Intake:
    """記住這次找到的期次與使用者的選擇，直到服務結束。寫入時和補算共用同一把鎖。"""

    def __init__(
        self, download: Callable[[str], bytes] = _download, *, database: Path | None = None
    ) -> None:
        self._download = download
        self.database = places.DATABASE if database is None else database
        self._found: list[Found] = []
        self._chosen: dict[tuple[str, int], tuple[str, int]] = {}
        self.latest: Updated | None = None

    @staticmethod
    def _as_conflict(pending: PendingConflict) -> Conflict:
        return Conflict(
            pending.category,
            pending.period,
            pending.stored,
            tuple(
                Found(
                    pending.category,
                    pending.period,
                    option.date,
                    option.outcome,
                    option.source,
                )
                for option in pending.options
            ),
            pending.fixed,
        )

    @staticmethod
    def _as_pending(conflict: Conflict) -> PendingConflict:
        return PendingConflict(
            conflict.category,
            conflict.period,
            conflict.stored,
            tuple(PendingOption(item.date, item.outcome, item.source) for item in conflict.options),
            conflict.fixed,
        )

    def pending_conflicts(self) -> tuple[Conflict, ...]:
        """讀取跨程序保存、尚未由使用者處理的期次衝突。"""
        with closing(Store(self.database, read_only=True)) as store:
            return tuple(self._as_conflict(item) for item in store.pending_conflicts())

    def update(self) -> Updated:
        """官方網站加上上傳資料夾。其中一個讀不到時，另一個照常。"""
        found: list[Found] = [item for item in self._found if item.source == MANUAL]
        problems: list[str] = []
        try:
            with places.working("backfill"):
                store = Store(self.database)
                try:
                    for category in CATEGORIES:
                        try:
                            last, _ = last_period(store, category)
                            found += official(category, last, self._download)
                        except IntakeError as error:
                            if str(error) not in problems:
                                problems.append(str(error))
                    try:
                        found += folder(places.UPLOAD)
                    except UploadLimitError:
                        raise
                    except IntakeError as error:
                        problems.append(str(error))
                    self._found = found
                    return self._apply(store, problems)
                finally:
                    store.close()
        except OSError as error:
            raise _explain_os_error(error, "更新期次") or IntakeError(
                f"更新期次時發生錯誤：{error}"
            ) from error

    def enter(self, item: Found) -> Updated:
        """手動加入一期。"""
        try:
            with places.working("backfill"):
                store = Store(self.database)
                try:
                    replaced = (item.category, item.period, MANUAL)
                    self._found = [
                        each for each in self._found
                        if (each.category, each.period, each.source) != replaced
                    ] + [item]  # fmt: skip
                    return self._apply(store, [])
                finally:
                    store.close()
        except OSError as error:
            raise _explain_os_error(error, "新增期次") or IntakeError(
                f"新增期次時發生錯誤：{error}"
            ) from error

    def choose(self, category: str, period: int, content: tuple[str, int]) -> Updated:
        """同一期有不同的內容時，使用者選定其中一個。"""
        try:
            with places.working("backfill"):
                store = Store(self.database)
                try:
                    all_pending = store.pending_conflicts()
                    for unresolved in all_pending:
                        for option in unresolved.options:
                            item = Found(
                                unresolved.category,
                                unresolved.period,
                                option.date,
                                option.outcome,
                                option.source,
                            )
                            if item not in self._found:
                                self._found.append(item)
                    pending = next(
                        (item for item in all_pending
                         if item.category == category and item.period == period),
                        None,
                    )
                    conflict = self._as_conflict(pending) if pending else None
                    if conflict is None or content not in {
                        conflict.stored, *(option.content for option in conflict.options)
                    }:  # fmt: skip
                        raise IntakeError(f"{category} 第 {period} 期已經沒有這個選項，請重新整理")
                    if conflict.stored is None:
                        self._chosen[category, period] = content
                        compared = compare(store, category, self._found, self._chosen)
                        selected = next(
                            (item for item in compared.new if item.period == period), None
                        )
                        if selected is None:
                            raise IntakeError(
                                f"{category} 第 {period} 期前面還有未處理的期次，請先處理較早的一期"
                            )
                        store.add_periods(
                            category, [(selected.period, selected.date, selected.outcome)]
                        )
                    elif content != conflict.stored:
                        if conflict.fixed:
                            raise IntakeError("挑選期的資料已經核對過，不能改")
                        store.correct_period(category, period, *content)
                    store.clear_pending_conflict(category, period)
                    self._found = [
                        item for item in self._found
                        if (item.category, item.period) != (category, period)
                    ]
                    self._chosen.pop((category, period), None)
                    updated = self._apply(store, [])
                    if conflict.stored is None:
                        added = dict(updated.added)
                        added[category] = added.get(category, 0) + 1
                        updated = updated._replace(added=added)
                    self.latest = updated
                    return updated
                finally:
                    store.close()
        except OSError as error:
            raise _explain_os_error(error, "更新期次選擇") or IntakeError(
                f"更新期次選擇時發生錯誤：{error}"
            ) from error

    def _apply(self, store: Store, problems: Sequence[str]) -> Updated:
        added: dict[str, int] = {}
        gaps: dict[str, int] = {}
        conflicts: list[Conflict] = []
        for pending in store.pending_conflicts():
            for option in pending.options:
                item = Found(
                    pending.category,
                    pending.period,
                    option.date,
                    option.outcome,
                    option.source,
                )
                if item not in self._found:
                    self._found.append(item)
        comparisons = []
        for category in CATEGORIES:
            if not any(item.category == category for item in self._found):
                continue
            compared = compare(store, category, self._found, self._chosen)
            comparisons.append((category, compared))
            conflicts += compared.conflicts
            if compared.gap is not None:
                gaps[category] = compared.gap
        if conflicts:
            store.remember_conflicts(self._as_pending(conflict) for conflict in conflicts)
        pending = tuple(self._as_conflict(item) for item in store.pending_conflicts())
        if pending:
            blocked = {conflict.category for conflict in pending if conflict.stored is not None}
            for category, compared in comparisons:
                if category in blocked:
                    added[category] = 0
                    continue
                store.add_periods(category, [(i.period, i.date, i.outcome) for i in compared.new])
                added[category] = len(compared.new)
            self.latest = Updated(added, pending, gaps, tuple(problems))
            return self.latest
        for category, compared in comparisons:
            store.add_periods(category, [(i.period, i.date, i.outcome) for i in compared.new])
            added[category] = len(compared.new)
        self.latest = Updated(added, tuple(conflicts), gaps, tuple(problems))
        return self.latest
