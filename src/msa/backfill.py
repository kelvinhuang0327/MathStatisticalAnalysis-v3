"""補算：只算缺少的期數。多個程序計算，只由一個程序寫入正式資料庫。

隨時可以中斷。寫進去的每一批都是完整的，重新執行只會算還缺的。
保留期與空窗期不算；排在切換後的期次，策略可以看到更早的全部期次。
還沒有實際結果的下一期也一起算，存成事前固定的組合，不計分。
"""

import os
import shutil
import signal
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing, suppress
from multiprocessing import get_context
from multiprocessing.context import BaseContext
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import NamedTuple

from msa import CATEGORIES, places
from msa.groups import unpack
from msa.periods import SEALED
from msa.scoring import KnownShapes, score_periods
from msa.store import SAME_BASIS, Awaited, Result, Score, State, Store, StoreError, decode
from msa.strategies import BEST_LAYOUT, LAYOUT, SOURCE_ORDER, Strategy, find, pick_all
from msa.strategies.base import Draw, InsufficientHistory, NoGroups, Target
from msa.strategies.catalog import ADDED

WORKERS = 4
PERIODS_PER_PIECE = 250  # 有些策略要先暖機半分鐘，一份工作太小會一直重新暖機
PIECES_PER_WORKER = 8  # 策略會記住算過的東西，換新的程序才會釋放記憶體
NEEDED_BYTES = 1_000_000_000
STALL_SECONDS = 600.0  # 超過這麼久沒有任何一份工作完成，就重開計算程序並跳過卡住的
MAX_STALLS = 3  # 連續這麼多次沒有任何進度，就停止補算
RETRY_BUDGET_FACTOR = 3  # 單獨重試的總時間上限是單次上限的幾倍
_TERMINATE_GRACE = 0.2
MAX_FAILURE_LINES = 20

_SEALED = ",".join(f"'{phase}'" for phase in sorted(SEALED))


def _duration_text(seconds: float) -> str:
    if seconds >= 60 and seconds % 60 == 0:
        return f"{int(seconds // 60)} 分鐘"
    if seconds >= 60:
        return f"{seconds / 60:g} 分鐘"
    return f"{seconds:g} 秒"


class BackfillError(Exception):
    """補算不能開始，訊息直接顯示給使用者。"""


class Member(NamedTuple):
    version: int
    code: str
    name: str
    groups: int
    missing: frozenset[int]  # 可能包含還沒有實際結果的下一期
    stored: Result | None  # 最後一筆存好的結果，用來確認程式仍然算得出一樣的組合


class Piece(NamedTuple):
    """一次交給一個程序的工作：同一個母策略的幾個策略，連續的幾期。"""

    category: str
    members: tuple[Member, ...]
    periods: tuple[int, ...]


class Failure(NamedTuple):
    category: str
    code: str
    period: int
    error: str


class Computed(NamedTuple):
    results: dict[int, list[Result]]
    scores: dict[int, list[Score]]
    problems: list[str]
    ahead: tuple[Awaited, dict[int, Result]] | None  # 下一期，以及每個版本的組合
    failures: tuple[Failure, ...] = ()


class Progress(NamedTuple):
    done: int
    total: int
    problems: tuple[str, ...]
    failures: tuple[str, ...] = ()


def unregistered(store: Store, category: str) -> list[str]:
    """登記表新增、資料庫還沒有的策略。母策略一定排在結構版前面。"""
    known = {
        name
        for (name,) in store.db.execute("SELECT name FROM strategy WHERE category=?", (category,))
    }
    return sorted(name for name in ADDED[category] if name not in known)


def register(store: Store, category: str) -> None:
    for name in unregistered(store, category):
        mother = store.db.execute(
            "SELECT v.id FROM version v JOIN strategy s ON s.id=v.strategy "
            "WHERE v.active=1 AND s.category=? AND s.name=?",
            (category, name.removesuffix(BEST_LAYOUT).removesuffix(LAYOUT)),
        ).fetchone()
        with store.writing():
            strategy = store.add_strategy(category, name, find(category, name).groups)
            store.activate(
                store.add_version(strategy, "v1", "msa", {}, parent=mother[0] if mother else None)
            )


def missing(store: Store, category: str) -> int:
    """啟用中的策略還缺幾筆，包括還沒登記的策略。"""
    (expected,) = store.db.execute(
        "SELECT ((SELECT count(*) FROM strategy s JOIN version v ON v.strategy=s.id"
        " WHERE v.active=1 AND s.category=?1)+?2)*(SELECT count(*) FROM period"
        f" WHERE category=?1 AND phase NOT IN ({_SEALED}))",
        (category, len(unregistered(store, category))),
    ).fetchone()
    (stored,) = store.db.execute(
        "SELECT coalesce(sum((SELECT count(*) FROM result r WHERE r.version=v.id)),0)"
        " FROM strategy s JOIN version v ON v.strategy=s.id WHERE v.active=1 AND s.category=?",
        (category,),
    ).fetchone()
    return int(expected - stored)


class Ahead(NamedTuple):
    """下一期的組合固定了沒有。"""

    target: Awaited
    fixed: int
    strategies: int

    @property
    def waiting(self) -> int:
        """現在還來得及固定的有幾個。"""
        return self.strategies - self.fixed if self.target.open else 0


def ahead(store: Store, category: str) -> Ahead | None:
    target = store.awaited(category)
    if not target:
        return None
    strategies, fixed = store.db.execute(
        "SELECT count(*),count(a.version) FROM strategy s JOIN version v ON v.strategy=s.id"
        " LEFT JOIN ahead a ON a.version=v.id AND a.period=? AND a.basis=? AND a.verified=1"
        " WHERE v.active=1 AND s.category=?",
        (target.period, target.basis, category),
    ).fetchone()
    return Ahead(target, fixed, strategies + len(unregistered(store, category)))


def _clock_message(target: Awaited) -> str:
    return (
        f"{target.category} 第 {target.period} 期沒有事前固定："
        "電腦時間早於資料庫已記錄的時間，請確認系統時間後再執行一次"
    )


def _members(store: Store, category: str) -> Iterator[Member]:
    target = store.awaited(category)
    fixed: set[int] = set()
    behind = bool(target) and store.clock_behind()
    if target and not target.open and not behind:
        store.remember_time()  # 記住這一期已經截止過，之後把時鐘往回調也不能再固定
    if target:
        rows = store.db.execute(
            "SELECT version FROM ahead WHERE period=? AND basis=? AND verified=1",
            (target.period, target.basis),
        )
        fixed = {version for (version,) in rows}
    wanted = {
        period
        for (period,) in store.db.execute(
            f"SELECT period FROM period WHERE category=? AND phase NOT IN ({_SEALED})", (category,)
        )
    }
    active = store.db.execute(
        "SELECT v.id,s.code,s.name,s.groups FROM version v JOIN strategy s ON s.id=v.strategy "
        "WHERE v.active=1 AND s.category=? ORDER BY s.name",
        (category,),
    ).fetchall()
    for version, code, name, groups in active:
        have = store.db.execute("SELECT period FROM result WHERE version=?", (version,))
        absent = wanted - {period for (period,) in have}
        if target and target.open and not behind and version not in fixed:
            absent.add(target.period)
        if not absent:
            continue
        last = store.db.execute(
            "SELECT period,state,groups FROM result WHERE version=? AND state<>? "
            "ORDER BY period DESC LIMIT 1",
            (version, State.WARMUP),
        ).fetchone()
        stored = None
        if last:
            period, state, blob = last
            kept = tuple(decode([blob], groups)[0].tolist()) if blob else ()
            stored = (period, State(state), kept)
        yield Member(version, code, name, groups, frozenset(absent), stored)


def plan(store: Store, category: str) -> tuple[list[Piece], list[str]]:
    """要算的工作，以及沒有程式可以算的策略。同一個母策略的放在一起，母策略就只算一次。"""
    families: dict[str, list[Member]] = defaultdict(list)
    target = store.awaited(category)
    problems = [_clock_message(target)] if target and store.clock_behind() else []
    for member in _members(store, category):
        try:
            find(category, member.name)
        except KeyError:
            problems.append(f"{category} {member.name}：還沒有這個策略的程式")
            continue
        root = member.name.removesuffix(BEST_LAYOUT).removesuffix(LAYOUT).removesuffix(SOURCE_ORDER)
        families[root].append(member)
    pieces = []
    for members in families.values():
        periods = sorted(frozenset().union(*(member.missing for member in members)))
        for start in range(0, len(periods), PERIODS_PER_PIECE):
            chosen = tuple(periods[start : start + PERIODS_PER_PIECE])
            taking = tuple(m for m in members if not m.missing.isdisjoint(chosen))
            pieces.append(
                Piece(
                    category,
                    tuple(m._replace(missing=m.missing.intersection(chosen)) for m in taking),
                    chosen,
                )
            )
    pieces.sort(key=lambda piece: -piece.periods[-1])  # 最新的先算，下一期才趕得上截止時間
    return pieces, problems


class History:
    """一個類別的全部期次。每一期只交出比它更早的。"""

    def __init__(self, store: Store, category: str) -> None:
        rows = store.db.execute(
            "SELECT period,date,rule,outcome FROM period WHERE category=? ORDER BY period",
            (category,),
        ).fetchall()
        self.draws = tuple(Draw(str(p), day, *unpack(outcome)) for p, day, _, outcome in rows)
        self.place = {row[0]: index for index, row in enumerate(rows)}
        self.outcomes = {period: (rule, outcome) for period, _, rule, outcome in rows}
        self.awaited = store.awaited(category)

    def before(self, period: int) -> tuple[tuple[Draw, ...], Target]:
        if self.awaited and period == self.awaited.period:
            return self.draws, Target(str(period), self.awaited.date)
        index = self.place[period]
        return self.draws[:index], Target(self.draws[index].draw, self.draws[index].date)


def judge(groups: int, picked: tuple[int, ...] | Exception) -> tuple[State, tuple[int, ...]]:
    """一期的狀態與要存的組合。"""
    match picked:
        case InsufficientHistory():
            return State.WARMUP, ()
        case NoGroups():
            return State.CLOSED, ()
        case Exception():
            return State.FAILED, ()
        case _ if len(picked) != groups:
            return State.UNEVEN, ()
        case _:
            return State.COMPLETE, picked


def _failure_text(error: Exception) -> str:
    detail = " ".join(str(error).split())
    return f"{type(error).__name__}：{detail}" if detail else type(error).__name__


def _format_failures(counts: Mapping[tuple[str, str, str], tuple[int, int]]) -> tuple[str, ...]:
    ordered = sorted(
        counts.items(), key=lambda item: (item[0][0], item[0][1], item[1][1], item[0][2])
    )
    lines = [
        f"{category} {code}：失敗 {count} 期（第 {first} 期起）：{error}"
        for (category, code, error), (count, first) in ordered[:MAX_FAILURE_LINES]
    ]
    extra = len(ordered) - MAX_FAILURE_LINES
    if extra > 0:
        lines.append(f"另有 {extra} 項")
    return tuple(lines)


def _results(
    history: History, category: str, members: Sequence[Member], period: int
) -> Iterator[tuple[Member, Result, str | None]]:
    strategies: list[Strategy] = [find(category, member.name) for member in members]
    for member, picked in zip(members, pick_all(strategies, *history.before(period)), strict=True):
        state, groups = judge(member.groups, picked)
        reason = (
            _failure_text(picked)
            if state is State.FAILED and isinstance(picked, Exception)
            else None
        )
        yield member, (period, state, groups), reason


def compute(
    history: History,
    piece: Piece,
    known: KnownShapes,
    stopped: Callable[[], bool] = lambda: False,
) -> Computed:
    """算一份工作並計分。要求停止時，交回已經算好的部分。"""
    problems = []
    failures: list[Failure] = []
    trusted = []
    for member in piece.members:
        if stopped():
            break
        if member.stored:
            ((_, again, _),) = _results(history, piece.category, [member], member.stored[0])
            if again != member.stored:
                problems.append(f"{piece.category} {member.name}：重算的結果和存好的不同，沒有補算")
                continue
        trusted.append(member)
    results: dict[int, list[Result]] = defaultdict(list)
    fixed: dict[int, Result] = {}
    for period in piece.periods:
        if stopped():
            break
        members = [member for member in trusted if period in member.missing]
        for member, result, reason in _results(history, piece.category, members, period):
            if reason is not None:
                failures.append(Failure(piece.category, member.code, period, reason))
            if period in history.outcomes:
                results[member.version].append(result)
            else:
                fixed[member.version] = result
    scores = {}
    for version, rows in results.items():
        played = [(period, groups) for period, state, groups in rows if state is State.COMPLETE]
        scores[version] = score_periods(history.outcomes, played, known) if played else []
    target = history.awaited
    return Computed(
        dict(results),
        scores,
        problems,
        (target, fixed) if target and fixed else None,
        tuple(failures),
    )


_worker_store: Store
_worker_stop: Event
_worker_known: KnownShapes
_worker_histories: dict[str, History]


def _start_worker(database: Path, stop: Event) -> None:
    global _worker_store, _worker_stop, _worker_known, _worker_histories
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # 按 Ctrl+C 時立刻結束，不印錯誤
    os.nice(10)  # 補算時電腦仍可以正常使用
    _worker_store = Store(database, read_only=True)
    _worker_stop, _worker_known, _worker_histories = stop, {}, {}


def _compute_in_worker(piece: Piece) -> Computed:
    if piece.category not in _worker_histories:
        _worker_histories[piece.category] = History(_worker_store, piece.category)
    history = _worker_histories[piece.category]
    return compute(history, piece, _worker_known, _worker_stop.is_set)


def _write(store: Store, computed: Computed) -> tuple[int, list[str]]:
    """寫入一份，回傳（幾筆、要告訴使用者的問題）。"""
    count = sum(map(len, computed.results.values()))
    problems = []
    if computed.results:
        with store.writing():
            for version, results in computed.results.items():
                store.add_results(version, results)
                store.add_scores(version, computed.scores[version])
                problems += _differences(store, version, min(result[0] for result in results))
    if computed.ahead:
        target, fixed = computed.ahead
        count += len(fixed)
        if target.open and not store.clock_behind():
            with store.writing():
                for version, (_, state, groups) in fixed.items():
                    store.add_ahead(version, target, state, groups)
        if not store.verify_ahead(target):
            behind = store.clock_behind()
            if not behind:
                store.remember_time()  # 記住這一期已經截止過，之後把時鐘往回調也不能再固定
            problems.append(
                _clock_message(target)
                if behind
                else f"{target.category} 第 {target.period} 期過了截止時間，沒有全部固定"
            )
    return count, problems


def _differences(store: Store, version: int, since: int) -> list[str]:
    """用同樣的資料，事後重算卻和事前固定的不同：程式不穩定或被改過，要停下來查。"""
    rows = store.db.execute(
        "SELECT s.category,s.name,r.period FROM result r JOIN version v ON v.id=r.version"
        " JOIN strategy s ON s.id=v.strategy"
        " JOIN period p ON p.category=s.category AND p.period=r.period"
        f" JOIN ahead a ON {SAME_BASIS} AND a.verified=1"
        " WHERE r.version=? AND r.period>=? AND (a.state<>r.state OR a.groups<>r.groups)",
        (version, since),
    )
    return [f"{c} {name}：第 {period} 期重算的組合和事前固定的不同" for c, name, period in rows]


def backfill(
    categories: Sequence[str],
    report: Callable[[Progress], None],
    stop: threading.Event | None = None,
) -> Progress:
    """補算全部缺少的期數，寫入正式資料庫。stop 被設定時，寫完手上的部分就結束。"""
    if not places.DATABASE.is_file():
        raise BackfillError("還沒有資料。請先從備份還原。")
    if shutil.disk_usage(places.DATABASE.parent).free < NEEDED_BYTES:
        raise BackfillError(f"可用空間不足 {NEEDED_BYTES / 1e9:.0f} GB，先騰出空間再補算。")
    stop = stop or threading.Event()
    with places.working("backfill"):
        store = Store(places.DATABASE)
        try:
            return _run(store, categories, report, stop)
        finally:
            store.close()


def _run(
    store: Store,
    categories: Sequence[str],
    report: Callable[[Progress], None],
    stop: threading.Event,
) -> Progress:
    pieces: list[Piece] = []
    problems: list[str] = []
    for category in categories:
        register(store, category)
        found, unknown = plan(store, category)
        pieces += found
        problems += unknown
    done, total = 0, sum(len(member.missing) for piece in pieces for member in piece.members)
    failure_counts: dict[tuple[str, str, str], tuple[int, int]] = {}
    progress = Progress(done, total, tuple(problems))
    report(progress)
    with closing(_computed(pieces, stop)) as finished:
        for computed in finished:
            count, found = _write(store, computed)
            done += count
            for failure in computed.failures:
                key = (failure.category, failure.code, failure.error)
                prev_count, prev_first = failure_counts.get(key, (0, failure.period))
                failure_counts[key] = (prev_count + 1, min(prev_first, failure.period))
            problems += [each for each in computed.problems + found if each not in problems]
            progress = Progress(done, total, tuple(problems), _format_failures(failure_counts))
            report(progress)
    return progress


def _kill_pool(pool: ProcessPoolExecutor, stopping: Event) -> None:
    """真正結束所有計算程序與管理執行緒，避免離開或程式結束時永遠等待。"""
    stopping.set()
    processes = list((getattr(pool, "_processes", None) or {}).values())
    manager = getattr(pool, "_executor_manager_thread", None)
    pool.shutdown(wait=False, cancel_futures=True)
    for proc in processes:
        with suppress(OSError):
            proc.terminate()
    deadline = time.monotonic() + _TERMINATE_GRACE
    for proc in processes:
        remaining = max(0.0, deadline - time.monotonic())
        proc.join(remaining)
    for proc in processes:
        if proc.is_alive():
            with suppress(OSError):
                proc.kill()
    for proc in processes:
        proc.join(timeout=5)
    if manager is not None:
        manager.join(timeout=5)


def _run_batch(
    batch: Sequence[Piece],
    workers: int,
    stop: threading.Event,
    context: BaseContext,
    limit: float,
) -> Generator[Computed, None, tuple[bool, bool, list[Piece], list[Piece]]]:
    """跑一批工作。回傳（有進度、逾時卡住、沒開始的工作、可能卡住的工作）。"""
    stopping = context.Event()
    pool = ProcessPoolExecutor(workers, context, _start_worker, (places.DATABASE, stopping))
    killed = False
    made_progress = False
    stalled = False
    in_flight: list[Piece] = []
    unstarted: list[Piece] = []
    max_in_flight = workers * 2 if workers > 1 else 1
    try:
        running: dict[Future[Computed], Piece] = {}
        waiting = deque(batch)
        last_progress = time.monotonic()
        while True:
            while len(running) < max_in_flight and waiting and not stop.is_set():
                piece = waiting.popleft()
                running[pool.submit(_compute_in_worker, piece)] = piece
            if not running:
                break
            remaining = last_progress + limit - time.monotonic()
            if remaining <= 0:
                stalled = True
                not_started: list[Piece] = []
                for future, piece in list(running.items()):
                    if future.cancel():
                        not_started.append(piece)
                    else:
                        in_flight.append(piece)
                # 計算程序照順序拿工作，所以只有最前面幾份真的在算，後面的只是在排隊。
                unstarted = in_flight[workers:] + not_started + list(waiting)
                in_flight = in_flight[:workers]
                _kill_pool(pool, stopping)
                killed = True
                break
            finished, _ = wait(running, timeout=min(1.0, remaining), return_when=FIRST_COMPLETED)
            if stop.is_set():
                stopping.set()
            if finished:
                last_progress = time.monotonic()
                made_progress = True
                for future in finished:
                    running.pop(future)
                    yield future.result()
    except BrokenProcessPool:
        _kill_pool(pool, stopping)
        killed = True
        raise BackfillError("計算程序中途結束。已經寫入的都保留，重新執行會接續。") from None
    except BaseException:
        _kill_pool(pool, stopping)
        killed = True
        raise
    finally:
        if not killed:
            pool.shutdown(wait=True)
    return made_progress, stalled, unstarted, in_flight


def _skip_messages(pieces: Sequence[Piece], reason: str) -> list[str]:
    return [
        f"{piece.category} {member.code}：{reason}" for piece in pieces for member in piece.members
    ]


def _computed(pieces: Sequence[Piece], stop: threading.Event) -> Generator[Computed]:
    """用多個程序計算，算好一份就交回一份；卡住時先把其他做完，最後單獨重試。

    程序算久了記憶體會變多，所以每批換一組新的。不用 max_tasks_per_child：
    Python 3.13 在換程序時可能漏補新的，工作就會停住不動。
    """
    context = get_context("spawn")
    pending = deque(pieces)
    suspects: list[Piece] = []
    stall_streak = 0
    batch_size = WORKERS * PIECES_PER_WORKER
    while pending and not stop.is_set():
        batch = [pending.popleft() for _ in range(min(batch_size, len(pending)))]
        made_progress, stalled, unstarted, in_flight = yield from _run_batch(
            batch, WORKERS, stop, context, STALL_SECONDS
        )
        if made_progress:
            stall_streak = 0
        if stalled:
            stall_streak += 1
            suspects.extend(in_flight)
            for piece in reversed(unstarted):
                pending.appendleft(piece)
            if stall_streak >= MAX_STALLS:
                yield Computed(
                    {},
                    {},
                    [
                        f"計算卡住：連續 {MAX_STALLS} 次超過 {_duration_text(STALL_SECONDS)}"
                        "沒有任何進度，停止補算。已寫入的都保留，下次更新會再試。"
                    ],
                    None,
                )
                return

    if not suspects or stop.is_set():
        return

    retry_budget = STALL_SECONDS * RETRY_BUDGET_FACTOR
    retry_deadline = time.monotonic() + retry_budget
    limit_text = _duration_text(STALL_SECONDS)
    budget_text = _duration_text(retry_budget)
    for index, piece in enumerate(suspects):
        if stop.is_set():
            break
        budget_left = retry_deadline - time.monotonic()
        if budget_left <= 0:
            yield Computed(
                {},
                {},
                _skip_messages(suspects[index:], f"單獨重試已達 {budget_text}上限，這次先跳過"),
                None,
            )
            break
        _, stalled, _, _ = yield from _run_batch(
            [piece], 1, stop, context, min(STALL_SECONDS, budget_left)
        )
        if stalled:
            if budget_left < STALL_SECONDS and time.monotonic() >= retry_deadline:
                yield Computed(
                    {},
                    {},
                    _skip_messages(suspects[index:], f"單獨重試已達 {budget_text}上限，這次先跳過"),
                    None,
                )
                break
            yield Computed(
                {},
                {},
                _skip_messages([piece], f"算了 {limit_text}還沒有完成，這次先跳過"),
                None,
            )


class Runner:
    """在網頁服務裡補算，同時只跑一份。"""

    def __init__(self) -> None:
        self.progress: Progress | None = None
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def stopping(self) -> bool:
        return self.running and self._stop.is_set()

    def start(self) -> None:
        if self.running:
            raise BackfillError("已經在補算。")
        self.progress, self.error = None, None
        self._stop.clear()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """寫完手上的部分就結束。"""
        self._stop.set()

    def close(self) -> None:
        """網頁服務結束時呼叫，等手上的部分寫完。"""
        self.stop()
        if self._thread:
            self._thread.join()

    def _work(self) -> None:
        def keep(progress: Progress) -> None:
            self.progress = progress

        try:
            backfill(CATEGORIES, keep, self._stop)
        except (BackfillError, places.PlaceError, StoreError) as error:
            self.error = str(error)
        except Exception as error:
            self.error = f"補算意外停止：{type(error).__name__}：{error}"
            raise
