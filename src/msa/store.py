"""正式資料庫：一個 SQLite 檔。擋錯的規則寫在資料庫裡，從哪裡寫入都一樣會被擋。

擋下的錯誤：
1. 同一版本、同一期存兩筆。內容相同就略過，內容不同就報錯，不覆蓋。
2. 組合資料的長度和組數不符。
3. 期號不存在，或計分用的規則不是那一期的規則。
4. 保留期與空窗期的組合或成績。
5. 事前固定的組合：這一期已經有結果、過了截止時間、沒有用到最新的期次，或事後修改。
缺期不給名次的規則在 msa.ranking。
"""

import hashlib
import json
import sqlite3
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from msa import CATEGORIES
from msa.chance import OUTCOMES
from msa.groups import is_valid, unpack
from msa.periods import BOUNDARIES, CUTOFF, Phase, closes_at, following, phase
from msa.rules import B649_WIDENED_AT, RULES, Groups


class StoreError(Exception):
    """資料庫拒絕寫入，或檔案和目前的程式不符。"""


class State(StrEnum):
    COMPLETE = "完成"
    WARMUP = "暖機"
    FAILED = "失敗"
    CLOSED = "不出組合"
    UNEVEN = "組數不同"  # 這一期的組數和策略登記的不同，不能放在一起比較


type Result = tuple[int, State, Sequence[int]]
"""（期號、狀態、組合）。只有狀態是「完成」才有組合。"""
type Score = tuple[int, str, bool, int]
"""（期號、規則、是否達標、精確期望值的分子）。"""


def _listed(values: Iterable[str]) -> str:
    return ",".join(f"'{value}'" for value in values)


# 分段與規則由資料庫自己從期號算出，寫入的人無法填錯。
_PHASE = " ".join(
    f"WHEN category='{category}' THEN CASE"
    f" WHEN period<={b.selection_end} THEN '{Phase.SELECTION}'"
    f" WHEN period<={b.holdout_end} THEN '{Phase.HOLDOUT}'"
    f" WHEN period<={b.gap_end} THEN '{Phase.GAP}' ELSE '{Phase.AFTER}' END"
    for category, b in BOUNDARIES.items()
)
_FIRST = " OR ".join(f"(category='{c}' AND period>={b.first})" for c, b in BOUNDARIES.items())
_RULE = f"WHEN category='B649' AND period>={B649_WIDENED_AT} THEN 'B649-2' ELSE category||'-1'"
_GAP_END = " ".join(f"WHEN '{category}' THEN {b.gap_end}" for category, b in BOUNDARIES.items())
_TOTAL = " ".join(f"WHEN '{rule}' THEN {OUTCOMES[r.category]}" for rule, r in RULES.items())

SCHEMA = {
    "period": f"""CREATE TABLE period(
  category TEXT NOT NULL CHECK(category IN ({_listed(CATEGORIES)})),
  period INTEGER NOT NULL CHECK({_FIRST}),
  date TEXT NOT NULL CHECK(date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
  outcome INTEGER NOT NULL CHECK(outcome>0),
  fingerprint TEXT NOT NULL CHECK(length(fingerprint)=64),
  phase TEXT NOT NULL GENERATED ALWAYS AS (CASE {_PHASE} END) STORED,
  rule TEXT NOT NULL GENERATED ALWAYS AS (CASE {_RULE} END) STORED,
  PRIMARY KEY(category,period)
) STRICT, WITHOUT ROWID""",
    "strategy": f"""CREATE TABLE strategy(
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  category TEXT NOT NULL CHECK(category IN ({_listed(CATEGORIES)})),
  name TEXT NOT NULL,
  groups INTEGER NOT NULL CHECK(groups>0),
  UNIQUE(category,name,groups)
) STRICT""",
    "version": """CREATE TABLE version(
  id INTEGER PRIMARY KEY,
  strategy INTEGER NOT NULL REFERENCES strategy(id),
  label TEXT NOT NULL,
  code TEXT NOT NULL,
  parameters TEXT NOT NULL CHECK(json_valid(parameters)),
  seed INTEGER,
  parent INTEGER REFERENCES version(id),
  fingerprint TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0,1))
) STRICT""",
    "version_active": "CREATE UNIQUE INDEX version_active ON version(strategy) WHERE active=1",
    "result": f"""CREATE TABLE result(
  version INTEGER NOT NULL REFERENCES version(id),
  period INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ({_listed(State)})),
  groups BLOB NOT NULL,
  PRIMARY KEY(version,period)
) STRICT, WITHOUT ROWID""",
    "score": """CREATE TABLE score(
  version INTEGER NOT NULL,
  period INTEGER NOT NULL,
  rule TEXT NOT NULL,
  success INTEGER NOT NULL CHECK(success IN (0,1)),
  ways INTEGER NOT NULL,
  PRIMARY KEY(version,period),
  FOREIGN KEY(version,period) REFERENCES result(version,period)
) STRICT, WITHOUT ROWID""",
    "period_fixed": """CREATE TRIGGER period_fixed BEFORE UPDATE ON period BEGIN
  SELECT RAISE(ABORT,'期次資料不能直接修改');
END""",
    "period_kept": """CREATE TRIGGER period_kept BEFORE DELETE ON period BEGIN
  SELECT RAISE(ABORT,'期次資料不能刪除');
END""",
    "period_once": """CREATE TRIGGER period_once BEFORE INSERT ON period
WHEN EXISTS(SELECT 1 FROM period WHERE category=NEW.category AND period=NEW.period) BEGIN
  SELECT CASE WHEN EXISTS(SELECT 1 FROM period WHERE category=NEW.category AND period=NEW.period
    AND date=NEW.date AND outcome=NEW.outcome AND fingerprint=NEW.fingerprint)
    THEN RAISE(IGNORE) ELSE RAISE(ABORT,'同一期已有內容不同的資料') END;
END""",
    "version_fixed": """CREATE TRIGGER version_fixed BEFORE UPDATE ON version
WHEN (NEW.id,NEW.strategy,NEW.label,NEW.code,NEW.parameters,NEW.fingerprint)
  IS NOT (OLD.id,OLD.strategy,OLD.label,OLD.code,OLD.parameters,OLD.fingerprint)
  OR NEW.seed IS NOT OLD.seed OR NEW.parent IS NOT OLD.parent BEGIN
  SELECT RAISE(ABORT,'策略版本不能修改，內容改變就是新版本');
END""",
    "strategy_fixed": """CREATE TRIGGER strategy_fixed BEFORE UPDATE ON strategy BEGIN
  SELECT RAISE(ABORT,'策略的類別、名稱與組數不能修改');
END""",
    "result_checked": f"""CREATE TRIGGER result_checked BEFORE INSERT ON result BEGIN
  SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM version WHERE id=NEW.version)
    THEN RAISE(ABORT,'沒有這個策略版本') END;
  SELECT CASE (SELECT phase FROM period WHERE period=NEW.period AND category=
      (SELECT s.category FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=NEW.version))
    WHEN '{Phase.HOLDOUT}' THEN RAISE(ABORT,'保留期的結果不能存放')
    WHEN '{Phase.GAP}' THEN RAISE(ABORT,'空窗期的結果不能存放')
    WHEN '{Phase.SELECTION}' THEN NULL
    WHEN '{Phase.AFTER}' THEN NULL
    ELSE RAISE(ABORT,'沒有這一期') END;
  SELECT CASE WHEN length(NEW.groups)<>CASE WHEN NEW.state='{State.COMPLETE}' THEN
      8*(SELECT s.groups FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=NEW.version)
      ELSE 0 END
    THEN RAISE(ABORT,'組合資料的長度和組數不符') END;
  SELECT CASE WHEN EXISTS(SELECT 1 FROM result WHERE version=NEW.version AND period=NEW.period)
    THEN CASE WHEN EXISTS(SELECT 1 FROM result WHERE version=NEW.version AND period=NEW.period
      AND state=NEW.state AND groups=NEW.groups)
      THEN RAISE(IGNORE) ELSE RAISE(ABORT,'同一版本同一期已有內容不同的結果') END END;
END""",
    "result_fixed": """CREATE TRIGGER result_fixed BEFORE UPDATE ON result BEGIN
  SELECT RAISE(ABORT,'結果不能覆蓋');
END""",
    "result_kept": """CREATE TRIGGER result_kept BEFORE DELETE ON result
WHEN EXISTS(SELECT 1 FROM score WHERE version=OLD.version AND period=OLD.period) BEGIN
  SELECT RAISE(ABORT,'要先刪除成績，才能刪除結果');
END""",
    "score_checked": f"""CREATE TRIGGER score_checked BEFORE INSERT ON score BEGIN
  SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM result
      WHERE version=NEW.version AND period=NEW.period AND state='{State.COMPLETE}')
    THEN RAISE(ABORT,'這一期沒有組合，不能計分') END;
  SELECT CASE WHEN NEW.rule IS NOT (SELECT rule FROM period WHERE period=NEW.period AND category=
      (SELECT s.category FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=NEW.version))
    THEN RAISE(ABORT,'計分規則不是這一期的規則') END;
  SELECT CASE WHEN NEW.ways NOT BETWEEN 1 AND CASE NEW.rule {_TOTAL} END
    THEN RAISE(ABORT,'精確期望值超出範圍') END;
  SELECT CASE WHEN EXISTS(SELECT 1 FROM score WHERE version=NEW.version AND period=NEW.period)
    THEN CASE WHEN EXISTS(SELECT 1 FROM score WHERE version=NEW.version AND period=NEW.period
      AND rule=NEW.rule AND success=NEW.success AND ways=NEW.ways)
      THEN RAISE(IGNORE) ELSE RAISE(ABORT,'同一版本同一期已有內容不同的成績') END END;
END""",
    "score_fixed": """CREATE TRIGGER score_fixed BEFORE UPDATE ON score BEGIN
  SELECT RAISE(ABORT,'成績不能覆蓋');
END""",
}
# 事前固定的組合。basis 是當時最後一期的指紋，而每期的指紋都接著前一期算，
# 所以能證明用的是哪些資料。更正期次後指紋會變，就另外存一筆，原本的保留。
_AHEAD = {
    "ahead": f"""CREATE TABLE ahead(
  version INTEGER NOT NULL REFERENCES version(id),
  period INTEGER NOT NULL,
  basis TEXT NOT NULL,
  date TEXT NOT NULL,
  made INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ({_listed(State)})),
  groups BLOB NOT NULL,
  PRIMARY KEY(version,period,basis)
) STRICT, WITHOUT ROWID""",
    "ahead_checked": f"""CREATE TRIGGER ahead_checked BEFORE INSERT ON ahead BEGIN
  SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM version WHERE id=NEW.version)
    THEN RAISE(ABORT,'沒有這個策略版本') END;
  SELECT CASE WHEN NEW.period<=(SELECT CASE s.category {_GAP_END} END
      FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=NEW.version)
    THEN RAISE(ABORT,'只有切換後的期次可以事前固定') END;
  SELECT CASE WHEN (SELECT p.fingerprint=NEW.basis AND p.period<NEW.period FROM period p
      WHERE p.category=(SELECT s.category FROM version v JOIN strategy s ON s.id=v.strategy
        WHERE v.id=NEW.version) ORDER BY p.period DESC LIMIT 1) IS NOT 1
    THEN RAISE(ABORT,'這一期已經有結果，或沒有用到最新的期次') END;
  SELECT CASE WHEN abs(NEW.made-unixepoch())>60
      OR (NEW.made<unixepoch(NEW.date||'{CUTOFF}')) IS NOT 1
    THEN RAISE(ABORT,'已經過了截止時間，不能算是事前固定') END;
  SELECT CASE WHEN length(NEW.groups)<>CASE WHEN NEW.state='{State.COMPLETE}' THEN
      8*(SELECT s.groups FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=NEW.version)
      ELSE 0 END
    THEN RAISE(ABORT,'組合資料的長度和組數不符') END;
  SELECT CASE WHEN EXISTS(SELECT 1 FROM ahead
      WHERE version=NEW.version AND period=NEW.period AND basis=NEW.basis)
    THEN CASE WHEN EXISTS(SELECT 1 FROM ahead WHERE version=NEW.version AND period=NEW.period
      AND basis=NEW.basis AND state=NEW.state AND groups=NEW.groups)
      THEN RAISE(IGNORE) ELSE RAISE(ABORT,'同一版本同一期已經固定了不同的組合') END END;
END""",
    "ahead_fixed": """CREATE TRIGGER ahead_fixed BEFORE UPDATE ON ahead BEGIN
  SELECT RAISE(ABORT,'事前固定的組合不能修改');
END""",
    "ahead_kept": """CREATE TRIGGER ahead_kept BEFORE DELETE ON ahead BEGIN
  SELECT RAISE(ABORT,'事前固定的組合不能刪除');
END""",
}
_BEFORE_AHEAD = dict(SCHEMA)
SCHEMA |= _AHEAD
_BEFORE_VERIFIED = dict(SCHEMA)
_AHEAD_V1 = _AHEAD
# verified：固定的組合提交之後，確認當時還沒截止，才算數。
_AHEAD = _AHEAD | {
    "ahead": _AHEAD["ahead"].replace(
        "  PRIMARY KEY(version,period,basis)",
        "  verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),\n"
        "  PRIMARY KEY(version,period,basis)",
    ),
    "ahead_fixed": """CREATE TRIGGER ahead_fixed BEFORE UPDATE ON ahead
WHEN (NEW.version,NEW.period,NEW.basis,NEW.date,NEW.made,NEW.state,NEW.groups)
  IS NOT (OLD.version,OLD.period,OLD.basis,OLD.date,OLD.made,OLD.state,OLD.groups)
  OR NEW.verified<OLD.verified BEGIN
  SELECT RAISE(ABORT,'事前固定的組合不能修改');
END""",
}
_GUARDS = {
    # 看過的最晚系統時間。
    "clock_guard": """CREATE TABLE clock_guard(
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  max_wall INTEGER NOT NULL
) STRICT""",
    # 同一期有不同內容、還沒有選定的，讓另一個程序的畫面也看得到。
    "pending_conflict": """CREATE TABLE pending_conflict(
  category TEXT NOT NULL,
  period INTEGER NOT NULL,
  content TEXT NOT NULL,
  PRIMARY KEY(category,period)
) STRICT, WITHOUT ROWID""",
}
SCHEMA |= _AHEAD | _GUARDS

WRITE_TIMEOUT_SECONDS = 50
"""寫入最多等其他連線多久。固定下一期時，開始等待到寫入不能超過 60 秒，所以留 10 秒。"""
READ_TIMEOUT_SECONDS = 5
"""唯讀查詢維持原本的五秒等待上限。"""
WRITE_HOLD_SECONDS = (0.25, 0.5, 1, 2, 3)
"""寫入排隊時，每一輪擋住新讀者多久；要比讀取的等待上限短，讀者才不會失敗。"""
WRITE_PAUSE_SECONDS = 0.25
"""兩輪之間讓等著的讀者先讀。"""

CLOCK_TOLERANCE = 60
"""自動校時的小幅回調不算倒退（秒）。"""

SAME_BASIS = (
    "a.version=r.version AND a.period=r.period AND a.basis=(SELECT q.fingerprint FROM period q "
    "WHERE q.category=p.category AND q.period<p.period ORDER BY q.period DESC LIMIT 1)"
)
"""ahead a 和 result r、period p 是同一版本、同一期，而且用了完全相同的資料。"""
FIXED_AHEAD = (
    f"EXISTS(SELECT 1 FROM ahead a WHERE {SAME_BASIS} AND a.verified=1 "
    "AND a.state=r.state AND a.groups=r.groups "
    f"AND a.made<unixepoch(p.date||'{CUTOFF}'))"
)
"""這一筆結果是不是事前就固定的。預定日期可能推錯，所以這裡用實際日期再檢查一次。"""


class Awaited(NamedTuple):
    """下一期，以及算它的組合時用到的最後一期。"""

    category: str
    period: int
    date: str  # 預定日期
    basis: str  # 目前最後一期的指紋

    @property
    def open(self) -> bool:
        """還沒過截止時間，現在固定的組合才算事前。"""
        return datetime.now(UTC) < closes_at(self.date)


def _check(category: str, period: int, groups: Iterable[int]) -> None:
    for group in groups:
        if not is_valid(category, group):
            raise StoreError(f"第 {period} 期有不合規則的組合：{unpack(group)}")


def encode(groups: Sequence[int]) -> bytes:
    return np.array(groups, dtype="<u8").tobytes()


def decode(blobs: Sequence[bytes], groups: int) -> Groups:
    """每列一期、每欄一組。"""
    return np.frombuffer(b"".join(blobs), dtype="<u8").reshape(len(blobs), groups)


def _digest(*parts: object) -> str:
    text = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _structure(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL"))


_PROBLEMS = (
    (("locked", "busy"), "正在被其他程式使用，請等它結束後再試一次"),
    (("disk is full",), "寫不進去：磁碟空間不足。原有資料已保留，請騰出空間後再試一次"),
    (("readonly", "permission"), "寫不進去：沒有權限。請確認 data/ 的權限後再試一次"),
)


@contextmanager
def _plainly() -> Iterator[None]:
    """常見的資料庫錯誤改成白話。"""
    try:
        yield
    except sqlite3.OperationalError as error:
        for words, message in _PROBLEMS:
            if any(word in str(error) for word in words):
                raise StoreError(f"資料庫{message}。") from error
        raise


def _begin_write(db: sqlite3.Connection) -> None:
    """取得獨佔鎖。

    排隊的時候擋住新讀者，舊讀者離開就輪到寫入，讀取一直不斷也不會永遠等下去。
    每一輪只擋幾秒，中間放行，遇到讀很久的程式時，其他頁面仍然能回應。
    """
    deadline = time.monotonic() + WRITE_TIMEOUT_SECONDS
    holds = iter(WRITE_HOLD_SECONDS)
    hold = 0.0
    try:
        while True:
            hold = next(holds, hold)
            remaining = max(deadline - time.monotonic(), 0)
            db.execute(f"PRAGMA busy_timeout={int(min(hold, remaining) * 1000)}")
            try:
                db.execute("BEGIN EXCLUSIVE")
                return
            except sqlite3.OperationalError as error:
                if not any(word in str(error).lower() for word in ("locked", "busy")):
                    raise
                if time.monotonic() + WRITE_PAUSE_SECONDS >= deadline:
                    raise
                time.sleep(WRITE_PAUSE_SECONDS)
    finally:
        db.execute(f"PRAGMA busy_timeout={int(WRITE_TIMEOUT_SECONDS * 1000)}")


def outdated(path: Path) -> bool:
    """是不是少了後來新增的表或欄位的舊檔案。"""
    with closing(
        sqlite3.connect(
            f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=READ_TIMEOUT_SECONDS
        )
    ) as db:
        try:
            with _plainly():
                return _structure(db) in (_BEFORE_AHEAD, _BEFORE_VERIFIED)
        except sqlite3.Error as error:
            raise StoreError(f"資料庫無法讀取：{error}") from error


def upgrade(path: Path) -> None:
    """替舊檔案補上後來新增的表與欄位。既有的內容不動，原本的事前固定照樣算數。"""
    with closing(
        sqlite3.connect(
            f"{path.resolve().as_uri()}?mode=rw", uri=True, timeout=WRITE_TIMEOUT_SECONDS
        )
    ) as db:
        db.isolation_level = None
        try:
            with _plainly():
                _begin_write(db)
                structure = _structure(db)
                if structure == _BEFORE_AHEAD:
                    for statement in (_AHEAD | _GUARDS).values():
                        db.execute(statement)
                elif structure == _BEFORE_VERIFIED:
                    for name in ("ahead_checked", "ahead_fixed", "ahead_kept"):
                        db.execute(f"DROP TRIGGER {name}")
                    db.execute("ALTER TABLE ahead RENAME TO ahead_old")
                    db.execute(_AHEAD["ahead"])
                    db.execute("INSERT INTO ahead SELECT *,1 FROM ahead_old")
                    db.execute("DROP TABLE ahead_old")
                    for name in ("ahead_checked", "ahead_fixed", "ahead_kept"):
                        db.execute(_AHEAD[name])
                    for statement in _GUARDS.values():
                        db.execute(statement)
                db.execute("COMMIT")
        except sqlite3.Error as error:
            raise StoreError(f"資料庫沒有補上新的表：{error}") from error


class Store:
    def __init__(self, path: Path, *, create: bool = False, read_only: bool = False) -> None:
        """平常只開啟既有的檔案；create 只建立新檔，不會動到已經存在的檔案。"""
        if create:
            path.touch(exist_ok=False)
        mode = "ro" if read_only else "rw"
        timeout = READ_TIMEOUT_SECONDS if read_only else WRITE_TIMEOUT_SECONDS
        self.db = sqlite3.connect(
            f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=timeout
        )
        self._writing_started_at: int | None = None
        self.db.isolation_level = None
        with _plainly():
            self.db.execute("PRAGMA foreign_keys=ON")
            if create:
                with self.writing():
                    for statement in SCHEMA.values():
                        self.db.execute(statement)
            structure = _structure(self.db)
        if structure != SCHEMA:
            self.db.close()
            raise StoreError("資料庫的結構和目前的程式不同，先停下來確認")

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def writing(self) -> Iterator[None]:
        """一批寫入：全部成功才算數，中途出錯就全部取消。包在外層的一批裡時，跟著外層走。"""
        if self.db.in_transaction:
            yield
            return
        started_at = int(datetime.now(UTC).timestamp())
        with _plainly():
            _begin_write(self.db)
        self._writing_started_at = started_at
        try:
            with _plainly():
                try:
                    yield
                    self.db.execute("COMMIT")
                except BaseException as error:
                    if self.db.in_transaction:
                        with suppress(sqlite3.Error):
                            self.db.execute("ROLLBACK")
                    if isinstance(error, sqlite3.IntegrityError):
                        raise StoreError(str(error)) from error
                    raise
        finally:
            self._writing_started_at = None

    def add_periods(self, category: str, periods: Iterable[tuple[int, str, int]]) -> None:
        """依序加入（期號、日期、實際結果）。每期的指紋都接著前一期的指紋算。"""
        with self.writing():
            for period, date, outcome in periods:
                previous = self.db.execute(
                    "SELECT fingerprint FROM period WHERE category=? AND period<? "
                    "ORDER BY period DESC LIMIT 1",
                    (category, period),
                ).fetchone()
                later = self.db.execute(
                    "SELECT 1 FROM period WHERE category=? AND period>? AND NOT EXISTS"
                    "(SELECT 1 FROM period WHERE category=? AND period=?)",
                    (category, period, category, period),
                ).fetchone()
                if later:
                    raise StoreError(f"{category} 第 {period} 期之後已有資料，不能從中間插入")
                fingerprint = _digest(
                    previous[0] if previous else "", category, period, date, outcome
                )
                self.db.execute(
                    "INSERT INTO period(category,period,date,outcome,fingerprint) "
                    "VALUES(?,?,?,?,?)",
                    (category, period, date, outcome, fingerprint),
                )

    def correct_period(self, category: str, period: int, date: str, outcome: int) -> int:
        """更正挑選期以後的一期，回傳要重新補算幾筆。

        之後每一期的指紋都接著前一期算，策略也看過錯的內容，所以從這一期起的結果全部刪除重算。
        """
        with self.writing():
            rows = self.db.execute(
                "SELECT period,date,outcome,phase FROM period WHERE category=? AND period>=? "
                "ORDER BY period",
                (category, period),
            ).fetchall()
            if not rows or rows[0][0] != period:
                raise StoreError("沒有這一期")
            if rows[0][3] == Phase.SELECTION:
                raise StoreError("挑選期的資料已經核對過，不能修改")
            versions = (
                "version IN (SELECT v.id FROM version v JOIN strategy s ON s.id=v.strategy "
                "WHERE s.category=?) AND period>=?"
            )
            self.db.execute(f"DELETE FROM score WHERE {versions}", (category, period))
            removed = self.db.execute(f"DELETE FROM result WHERE {versions}", (category, period))
            # 平常不能刪除期次。只在這一批裡暫時解除，中途出錯會連同解除一起取消。
            self.db.execute("DROP TRIGGER period_kept")
            self.db.execute("DELETE FROM period WHERE category=? AND period>=?", (category, period))
            self.db.execute(SCHEMA["period_kept"])
            self.add_periods(
                category, [(period, date, outcome), *((p, d, o) for p, d, o, _ in rows[1:])]
            )
            return removed.rowcount

    def add_strategy(self, category: str, name: str, groups: int) -> int:
        """已經有就回傳原本的編號。組數不同就是不同的策略。"""
        with self.writing():
            found = self.db.execute(
                "SELECT id FROM strategy WHERE category=? AND name=? AND groups=?",
                (category, name, groups),
            ).fetchone()
            if found:
                return int(found[0])
            (count,) = self.db.execute(
                "SELECT count(*) FROM strategy WHERE category=?", (category,)
            ).fetchone()
            row = self.db.execute(
                "INSERT INTO strategy(code,category,name,groups) VALUES(?,?,?,?) RETURNING id",
                (f"{category[0]}-{count + 1:04d}", category, name, groups),
            ).fetchone()
            return int(row[0])

    def add_version(
        self, strategy: int, label: str, code: str, parameters: Mapping[str, Any],
        *, seed: int | None = None, parent: int | None = None,
    ) -> int:  # fmt: skip
        """程式指紋、參數、種子、母策略版本，任何一項改變就是新版本。新版本要另外啟用。"""
        text = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        fingerprint = _digest(strategy, label, code, text, seed, parent)
        with self.writing():
            found = self.db.execute(
                "SELECT id FROM version WHERE fingerprint=?", (fingerprint,)
            ).fetchone()
            if found:
                return int(found[0])
            row = self.db.execute(
                "INSERT INTO version(strategy,label,code,parameters,seed,parent,fingerprint) "
                "VALUES(?,?,?,?,?,?,?) RETURNING id",
                (strategy, label, code, text, seed, parent, fingerprint),
            ).fetchone()
            return int(row[0])

    def activate(self, version: int) -> None:
        with self.writing():
            self.db.execute(
                "UPDATE version SET active=0 WHERE active=1 AND id<>? AND strategy="
                "(SELECT strategy FROM version WHERE id=?)",
                (version, version),
            )
            changed = self.db.execute("UPDATE version SET active=1 WHERE id=?", (version,))
            if changed.rowcount != 1:
                raise StoreError("沒有這個策略版本")

    def add_results(self, version: int, results: Iterable[Result]) -> None:
        found = self.db.execute(
            "SELECT s.category FROM version v JOIN strategy s ON s.id=v.strategy WHERE v.id=?",
            (version,),
        ).fetchone()
        if not found:
            raise StoreError("沒有這個策略版本")
        checked: set[int] = set()
        with self.writing():
            for period, state, groups in results:
                _check(found[0], period, set(groups) - checked)
                checked.update(groups)
                self.db.execute(
                    "INSERT INTO result VALUES(?,?,?,?)", (version, period, state, encode(groups))
                )

    def add_scores(self, version: int, scores: Iterable[Score]) -> None:
        with self.writing():
            self.db.executemany(
                "INSERT INTO score VALUES(?,?,?,?,?)",
                ((version, p, rule, int(success), ways) for p, rule, success, ways in scores),
            )

    def clock_behind(self) -> bool:
        """系統時間是不是倒退到已經記錄過的時間之前。重新開機、睡眠與跨日都不受影響。"""
        (seen,) = self.db.execute(
            "SELECT max(t) FROM (SELECT max_wall t FROM clock_guard"
            " UNION ALL SELECT max(made) FROM ahead)"
        ).fetchone()
        return seen is not None and datetime.now(UTC).timestamp() < seen - CLOCK_TOLERANCE

    def remember_time(self) -> None:
        with self.writing():
            self.db.execute(
                "INSERT INTO clock_guard VALUES(1,?) ON CONFLICT(singleton) "
                "DO UPDATE SET max_wall=max(max_wall,excluded.max_wall)",
                (int(datetime.now(UTC).timestamp()),),
            )

    def verify_ahead(self, target: Awaited) -> bool:
        """固定的組合提交之後才看時間：這時還沒截止，就證明提交發生在截止前。"""
        if self.clock_behind() or not target.open:
            return False
        with self.writing():
            self.db.execute(
                "UPDATE ahead SET verified=1 WHERE period=? AND basis=? AND verified=0"
                " AND version IN (SELECT v.id FROM version v JOIN strategy s ON s.id=v.strategy"
                " WHERE s.category=?)",
                (target.period, target.basis, target.category),
            )
        return True

    def conflicts(self) -> list[str]:
        rows = self.db.execute("SELECT content FROM pending_conflict ORDER BY category,period")
        return [content for (content,) in rows]

    def keep_conflicts(self, rows: Iterable[tuple[str, int, str]]) -> None:
        with self.writing():
            self.db.execute("DELETE FROM pending_conflict")
            self.db.executemany("INSERT INTO pending_conflict VALUES(?,?,?)", rows)

    def add_ahead(self, version: int, target: Awaited, state: State, groups: Sequence[int]) -> None:
        """固定下一期的組合。時間由資料庫填，之後不能修改或刪除。

        包在呼叫端的交易裡時，提交之後要自己呼叫 verify_ahead。
        """
        alone = not self.db.in_transaction
        with self.writing():
            if self.clock_behind():
                raise StoreError("電腦時間早於資料庫已記錄的時間，不能寫入事前固定")
            _check(target.category, target.period, groups)
            made = self._writing_started_at
            if made is None:
                made = int(datetime.now(UTC).timestamp())
            self.db.execute(
                "INSERT INTO ahead(version,period,basis,date,made,state,groups) "
                "VALUES(?,?,?,?,?,?,?)",
                (version, target.period, target.basis, target.date, made, state, encode(groups)),
            )
        if alone:
            self.verify_ahead(target)

    def awaited(self, category: str) -> Awaited | None:
        """還沒有實際結果的下一期。不在切換後，或還沒有任何期次時是空的。"""
        last = self.db.execute(
            "SELECT period,date,fingerprint FROM period WHERE category=? "
            "ORDER BY period DESC LIMIT 1",
            (category,),
        ).fetchone()
        if not last:
            return None
        period, day = following(category, *last[:2])
        if phase(category, period) != Phase.AFTER:
            return None
        return Awaited(category, period, day, last[2])
