"""期次更新：從官方網站、上傳資料夾或手動輸入取得期次，和已有的資料核對後才寫入。

- 只從最後一期往後接，中間缺了就停在那裡，不跳過。
- 內容相同就略過；同一期有不同的內容時不寫入，列出來讓使用者選。
"""

import csv
import io
import json
import re
import ssl
import time
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import closing
from datetime import date
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from typing import Any, NamedTuple
from urllib.error import URLError
from urllib.request import Request, urlopen

from msa import CATEGORIES, places
from msa.groups import SHAPES, pack_outcome
from msa.periods import Phase, following
from msa.store import Store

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
_TOTAL_TIMEOUT = 600.0
_READ_CHUNK = 65_536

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


def _download(url: str, *, deadline: float | None = None) -> bytes:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    limit = _TIMEOUT if deadline is None else min(_TIMEOUT, deadline - time.monotonic())
    if limit <= 0:
        raise TimeoutError("超過取得期次的總時間上限")
    with urlopen(request, timeout=limit, context=_verified()) as response:
        raw = getattr(getattr(response, "fp", None), "raw", None)
        sock = getattr(raw, "_sock", None)
        chunks: list[bytes] = []
        total = 0
        while total <= _MAX_BYTES:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("超過取得期次的總時間上限")
                if sock is not None:
                    sock.settimeout(min(_TIMEOUT, left))
            chunk: bytes = response.read1(min(_READ_CHUNK, _MAX_BYTES + 1 - total))
            if not chunk:
                expected = getattr(response, "length", None)
                if expected is not None and expected > 0:
                    raise IncompleteRead(b"".join(chunks), expected)
                break
            chunks.append(chunk)
            total += len(chunk)
    return b"".join(chunks)


def official(
    category: str,
    after: int,
    download: Callable[[str], bytes] = _download,
    *,
    deadline: float | None = None,
) -> list[Found]:
    """官方網站上比 after 新的期次；同一頁裡較舊的也一併交回，用來核對。"""
    if deadline is None:
        deadline = time.monotonic() + _TOTAL_TIMEOUT
    endpoint, key = _ENDPOINTS[category]
    # 官方網站不照月份篩選，但沒有帶月份就不回資料。
    months = f"startMonth=2007-01&endMonth={date.today():%Y-%m}"
    found: list[Found] = []
    for page in range(1, _MAX_PAGES + 1):
        if time.monotonic() >= deadline:
            raise IntakeError("連不上官方網站。請確認網路，或改用上傳資料夾。")
        url = f"{_API}/{endpoint}?pageNum={page}&pageSize={_PAGE_SIZE}&{months}"
        try:
            body = _download(url, deadline=deadline) if download is _download else download(url)
        except (OSError, HTTPException) as error:
            reason = error.reason if isinstance(error, URLError) else error
            if isinstance(reason, ssl.SSLCertVerificationError):
                raise IntakeError(
                    f"無法確認連到的是官方網站（{getattr(reason, 'verify_message', reason)}）。"
                    "常見原因是公司網路攔截加密連線，請換網路再試。"
                ) from error
            raise IntakeError("連不上官方網站。請確認網路，或改用上傳資料夾。") from error
        if time.monotonic() >= deadline:
            raise IntakeError("連不上官方網站。請確認網路，或改用上傳資料夾。")
        rows = _official_rows(category, key, body)
        full = len(rows) == _PAGE_SIZE
        if full and rows[0].period < rows[-1].period and max(row.period for row in rows) < after:
            # 一直都是新的在前；反過來排時，新的期次在後面的頁，不能當成沒有新的。
            raise IntakeError(
                f"官方網站的 {category} 資料格式和以前不同：期次改成由舊到新排列，可能漏掉新的期次"
            )
        found += rows
        if not full or min(row.period for row in rows) <= after:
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
            period = row["period"]
            number = int(period)
            if isinstance(period, float) and period != number:
                raise ValueError("期號不是整數")
            rows.append(check(category, number, day, numbers[:size], second, OFFICIAL))
        return rows
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise IntakeError(f"官方網站的 {category} 資料格式和以前不同：{error}") from error


def folder(path: Path) -> list[Found]:
    """上傳資料夾裡的全部檔案：官方下載的 CSV，或裝著 CSV 的 ZIP。其他類別的檔案略過。"""
    found: list[Found] = []
    for file in sorted(path.glob("*")) if path.is_dir() else ():
        if file.name.startswith("."):
            continue
        for name, content in _tables(file):
            found += _table_rows(name, content)
    return found


def _tables(file: Path) -> Iterator[tuple[str, bytes]]:
    if file.stat().st_size > _MAX_BYTES:
        raise IntakeError(f"{file.name}：檔案太大")
    if file.suffix.lower() == ".csv":
        yield file.name, file.read_bytes()
    elif file.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(file) as archive:
                members = [m for m in archive.infolist() if m.filename.lower().endswith(".csv")]
                if sum(member.file_size for member in members) > _MAX_BYTES * 5:
                    raise IntakeError(f"{file.name}：解開後太大")
                for member in members:
                    yield f"{file.name}／{member.filename}", archive.read(member)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
            raise IntakeError(f"{file.name}：無法解開") from error
    else:
        raise IntakeError(f"{file.name}：只能讀 CSV，或裝著 CSV 的 ZIP")


def _table_rows(name: str, content: bytes) -> list[Found]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("cp950")
        except UnicodeDecodeError as error:
            raise IntakeError(f"{name}：看不懂文字編碼") from error
    found = []
    for line, row in enumerate(csv.DictReader(io.StringIO(text)), 2):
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
    return found


def _first(cells: dict[str, str], headers: Iterable[str]) -> str:
    return next((cells[header] for header in headers if cells.get(header)), "")


def last_period(store: Store, category: str) -> tuple[int, str]:
    found = store.db.execute(
        "SELECT period,date FROM period WHERE category=? ORDER BY period DESC LIMIT 1", (category,)
    ).fetchone()
    if not found:
        raise IntakeError(f"{category} 還沒有任何期次。請先從備份還原。")
    return int(found[0]), str(found[1])


def follows(category: str, earlier: tuple[int, str], later: tuple[int, str]) -> bool:
    """later 是不是緊接在 earlier 後面的一期。"""
    days = (date.fromisoformat(later[1]) - date.fromisoformat(earlier[1])).days
    if days < 0:
        return False
    if later[0] == earlier[0] + 1:
        return True
    earlier_year = earlier[0] // 1_000_000
    new_year_first = (earlier_year + 1) * 1_000_000 + 1
    if later[0] != new_year_first or days > LONGEST_BREAK:
        return False
    next_period, next_day = following(category, earlier[0], earlier[1])
    missed_old_year_period = next_period // 1_000_000 == earlier_year and date.fromisoformat(
        next_day
    ) < date.fromisoformat(later[1])
    return not missed_old_year_period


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
        if not follows(category, last, (item.period, item.date)):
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


def _remembered(text: str) -> Conflict:
    category, period, stored, options, fixed = json.loads(text)
    content = (stored[0], stored[1]) if stored else None
    return Conflict(category, period, content, tuple(Found(*item) for item in options), fixed)


class Intake:
    """記住這次找到的期次與使用者的選擇，直到服務結束。寫入時和補算共用同一把鎖。"""

    def __init__(
        self, download: Callable[[str], bytes] = _download, *, database: Path | None = None
    ) -> None:
        self._download = download
        self._database = database
        self._found: list[Found] = []
        self._chosen: dict[tuple[str, int], tuple[str, int]] = {}
        self.latest: Updated | None = None

    @property
    def database(self) -> Path:
        return places.DATABASE if self._database is None else self._database

    def pending(self) -> tuple[Conflict, ...]:
        """資料庫裡記著、還沒有選定的內容。另一個程序發現的也看得到。"""
        with closing(Store(self.database, read_only=True)) as store:
            return tuple(map(_remembered, store.conflicts()))

    def _recall(self, store: Store) -> None:
        for text in store.conflicts():
            self._found += [i for i in _remembered(text).options if i not in self._found]

    def update(self) -> Updated:
        """官方網站加上上傳資料夾。其中一個讀不到時，另一個照常。"""
        if not self.database.is_file():
            raise IntakeError("還沒有資料。請先從備份還原。")
        found: list[Found] = [item for item in self._found if item.source == MANUAL]
        problems: list[str] = []
        with places.working("backfill"):
            store = Store(self.database)
            try:
                self._found = found
                self._recall(store)
                found = list(self._found)
                deadline = time.monotonic() + _TOTAL_TIMEOUT
                for category in CATEGORIES:
                    try:
                        last, _ = last_period(store, category)
                        found += official(category, last, self._download, deadline=deadline)
                    except IntakeError as error:
                        if str(error) not in problems:
                            problems.append(str(error))
                try:
                    found += folder(places.UPLOAD)
                except IntakeError as error:
                    problems.append(str(error))
                self._found = found
                return self._apply(store, problems)
            finally:
                store.close()

    def enter(self, item: Found) -> Updated:
        """手動加入一期。"""
        with places.working("backfill"):
            store = Store(self.database)
            try:
                self._recall(store)
                replaced = (item.category, item.period, MANUAL)
                self._found = [
                    each for each in self._found
                    if (each.category, each.period, each.source) != replaced
                ] + [item]  # fmt: skip
                return self._apply(store, [])
            finally:
                store.close()

    def choose(self, category: str, period: int, content: tuple[str, int]) -> Updated:
        """同一期有不同的內容時，使用者選定其中一個。"""
        with places.working("backfill"):
            store = Store(self.database)
            try:
                self._recall(store)
                known = compare(store, category, self._found, self._chosen).conflicts
                conflict = next((c for c in known if c.period == period), None)
                if conflict is None or content not in {
                    conflict.stored, *(option.content for option in conflict.options)
                }:  # fmt: skip
                    raise IntakeError(f"{category} 第 {period} 期已經沒有這個選項，請重新整理")
                if conflict.stored is None:
                    self._chosen[category, period] = content
                elif content != conflict.stored:
                    if conflict.fixed:
                        raise IntakeError("挑選期的資料已經核對過，不能改")
                    store.correct_period(category, period, *content)
                if conflict.stored is not None:
                    # 不選的那些不再提起，直到下次重新取得。
                    self._found = [
                        item for item in self._found
                        if (item.category, item.period) != (category, period)
                        or item.content == content
                    ]  # fmt: skip
                return self._apply(store, [])
            finally:
                store.close()

    def _apply(self, store: Store, problems: Sequence[str]) -> Updated:
        added: dict[str, int] = {}
        gaps: dict[str, int] = {}
        conflicts: list[Conflict] = []
        for category in CATEGORIES:
            if not any(item.category == category for item in self._found):
                continue
            compared = compare(store, category, self._found, self._chosen)
            store.add_periods(category, [(i.period, i.date, i.outcome) for i in compared.new])
            added[category] = len(compared.new)
            conflicts += compared.conflicts
            if compared.gap is not None:
                gaps[category] = compared.gap
        kept = [(c.category, c.period, json.dumps(c, ensure_ascii=False)) for c in conflicts]
        if sorted(text for *_, text in kept) != sorted(store.conflicts()):
            store.keep_conflicts(kept)
        self.latest = Updated(added, tuple(conflicts), gaps, tuple(problems))
        return self.latest
