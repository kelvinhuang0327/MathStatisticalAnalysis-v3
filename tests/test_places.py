import re
import subprocess
import sys
from pathlib import Path

import pytest

from msa import places
from msa.places import (
    MAIN,
    PUBLIC,
    ROOT,
    PlaceError,
    misplaced,
    publish,
    publish_backup,
    stray,
    table,
    working,
)
from public_safety import check_copies, check_worktrees


def test_readme_lists_every_place() -> None:
    assert table() in (ROOT / "README.md").read_text(encoding="utf-8")


def test_no_place_is_listed_twice() -> None:
    folders = [place.folder for place in PUBLIC + places.LOCAL]
    assert len(folders) == len(set(folders))


@pytest.mark.parametrize(
    "path",
    [
        "README.md", "src/msa/store.py", "src/msa/strategies/b649/switch_r9.py",
        "src/msa/strategies/tables/pairs.json", "frontend/tsconfig.app.json",
        "frontend/src/views/RankingView.vue", "tests/test_store.py",
    ],
)  # fmt: skip
def test_files_in_their_place_are_accepted(path: str) -> None:
    assert misplaced([path]) == []


@pytest.mark.parametrize(
    "path",
    [
        "NOTES.md", "docs/report.md", "tools/check.py", "scripts/run.sh", "src/other/a.py",
        "src/msa/helpers/a.py", "src/msa/strategies/data/pairs.json", "src/msa/legacy/old.json",
        "src/msa/strategies/b649/deep/a.py", "tests/helper.py", "tests/data/sample.json",
        "frontend/src/views/Ranking.vue", "frontend/src/ranking/Table.vue", "outputs/a.txt",
        "src/msa/.py",
    ],
)  # fmt: skip
def test_files_elsewhere_are_refused(path: str) -> None:
    assert misplaced([path]) == [f"{path}：不在目錄規範裡。先問 Owner，不要自己新增位置"]


@pytest.mark.parametrize(
    "path",
    [
        "src/msa/store_v2.py", "src/msa/ranking_r14.py", "src/msa/fix_20261230.py",
        "tests/test_store_r1.py", "frontend/src/theme.v2.ts",
    ],
)  # fmt: skip
def test_names_do_not_carry_dates_or_revisions(path: str) -> None:
    assert misplaced([path]) == [f"{path}：檔名不能帶日期、任務代號或版次"]


def test_only_known_local_files_are_accepted() -> None:
    known = [
        "data/msa.db", "data/msa.db-wal", "data/backup/msa-20270101.db.gz", "data/upload/期次.csv",
        "data/warm/ranking/12.warm", "work/convert/msa.db", "work/convert/lock",
        "work/backup/copy.db", "work/backup/lock",
        ".venv/bin/python", "frontend/node_modules/a/b.js", "src/msa/__pycache__/a.pyc",
        ".DS_Store", ".claude/worktrees/a/README.md",
    ]  # fmt: skip
    assert stray(known) == []
    unknown = [
        "data/copy.db", "data/msa.db.bak", "data/old/msa.db", "data/warm/12.warm", "work/test.db",
        "work/mine/a.db", "src/msa/results.db", "results.sqlite3", ".env",
    ]  # fmt: skip
    assert [problem.split("：")[0] for problem in stray(unknown)] == unknown


def test_only_two_modules_create_files() -> None:
    """places.py 決定位置，store.py 建立資料庫，backup.py 只在指定暫存資料夾寫檔。"""
    creating = re.compile(
        r"mkdir|makedirs|tempfile|write_text|write_bytes|\.touch\(|shutil\.(?:copy|move)"
        r"|\.rename\(|os\.replace|__file__|open\([^)]*[\"'][rb]*[wax]"
    )
    found = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in sorted((ROOT / "src").rglob("*.py"))
        if path.relative_to(ROOT / "src" / "msa").as_posix()
        not in ("places.py", "store.py", "backup.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if creating.search(line)
    ]
    assert found == []
    managing = re.compile(
        r"mkdir|makedirs|tempfile|write_text|write_bytes|\.touch\(|shutil\.(?:copy|move)"
        r"|\.rename\(|os\.replace|__file__"
    )
    backup_text = (ROOT / "src" / "msa" / "backup.py").read_text(encoding="utf-8")
    assert [
        number for number, line in enumerate(backup_text.splitlines(), 1) if managing.search(line)
    ] == []


def test_nothing_depends_on_the_old_system_except_the_command() -> None:
    """legacy/ 切換後要能整個刪除。"""
    found = [
        path.name
        for path in sorted((ROOT / "src" / "msa").rglob("*.py"))
        if path.parent.name != "legacy" and "msa.legacy" in path.read_text(encoding="utf-8")
    ]
    assert found in ([], ["cli.py"])


@pytest.fixture
def main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(places, "ROOT", tmp_path)
    monkeypatch.setattr(places, "MAIN", tmp_path)
    monkeypatch.setattr(places, "DATABASE", tmp_path / "data" / "msa.db")
    return tmp_path


def test_work_folder_is_removed_when_done_and_kept_after_an_error(main: Path) -> None:
    with pytest.raises(RuntimeError), working("convert") as folder:
        (folder / "half").touch()
        raise RuntimeError
    with working("convert") as folder:
        assert folder == main / "work" / "convert"
        assert (folder / "half").exists()  # 接續上次的進度
    assert not folder.exists()


def test_the_same_work_cannot_run_twice(main: Path) -> None:
    hold = (
        "import fcntl,sys;f=open(sys.argv[1],'w');fcntl.flock(f,fcntl.LOCK_EX);"
        "print('ready',flush=True);sys.stdin.read()"
    )
    folder = main / "work" / "convert"
    folder.mkdir(parents=True)
    with subprocess.Popen(
        [sys.executable, "-c", hold, str(folder / "lock")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as other:  # fmt: skip
        assert other.stdout and other.stdout.readline() == b"ready\n"
        with pytest.raises(PlaceError, match="已經有一份"), working("convert"):
            pass
        other.kill()
    with working("convert"):  # 對方當掉後不必手動解鎖
        with pytest.raises(PlaceError, match="已經有一份"), working("convert"):
            pass
        assert folder.exists()


def test_unknown_work_and_worktrees_are_refused(
    main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="沒有這種工作"), working("mine"):
        pass
    monkeypatch.setattr(places, "ROOT", main / "somewhere")
    with pytest.raises(PlaceError, match="工作樹只能讀"), working("convert"):
        pass
    assert not (main / "work").exists()


def test_publishing_never_replaces_the_database(main: Path) -> None:
    (main / "first").write_text("1", encoding="utf-8")
    (main / "second").write_text("2", encoding="utf-8")
    publish(main / "first")
    with pytest.raises(PlaceError, match="不會覆蓋"):
        publish(main / "second")
    assert (main / "data" / "msa.db").read_text(encoding="utf-8") == "1"
    assert not (main / "first").exists()
    assert (main / "second").exists()


@pytest.mark.parametrize("end", ["-journal", "-wal", "-shm"])
def test_publishing_refuses_files_left_by_an_old_database(main: Path, end: str) -> None:
    (main / "data").mkdir(exist_ok=True)
    left = main / "data" / f"msa.db{end}"
    left.write_bytes(b"old")
    (main / "new").write_bytes(b"new")
    with pytest.raises(PlaceError, match=left.name):
        publish(main / "new")
    assert not places.DATABASE.exists()
    assert left.read_bytes() == b"old"


def test_backup_folder_and_publish_backup(main: Path) -> None:
    assert places.backup_folder() == main / "data" / "backup"
    first = main / "first.gz"
    second = main / "second.gz"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    saved_first = publish_backup(first, "msa-20261231-120000.db.gz")
    assert saved_first.read_bytes() == b"first"
    assert not first.exists()
    saved_second = publish_backup(second, "msa-20261231-130000.db.gz")
    assert saved_second.read_bytes() == b"second"
    assert not saved_first.exists()
    assert list(places.backup_folder().iterdir()) == [saved_second]
    with pytest.raises(ValueError, match="不合規範"):
        publish_backup(second, "other.db.gz")
    with working("backup") as folder:
        assert folder == main / "work" / "backup"
    assert not (main / "work" / "backup").exists()


def test_a_worktree_uses_the_data_of_the_main_folder(tmp_path: Path) -> None:
    (tmp_path / "tree").mkdir()
    (tmp_path / "tree" / ".git").write_text(
        f"gitdir: {tmp_path}/main/.git/worktrees/tree\n", encoding="utf-8"
    )
    assert places._main_checkout(tmp_path / "tree") == tmp_path / "main"
    (tmp_path / "main" / ".git").mkdir(parents=True)
    assert places._main_checkout(tmp_path / "main") == tmp_path / "main"


def test_worktrees_stay_in_their_place_and_do_not_pile_up() -> None:
    allowed = [
        str(MAIN), str(MAIN.parent / ".task-worktrees/a"), str(MAIN / ".claude/worktrees/b"),
        "/x/.codex/worktrees/c/repo",
    ]  # fmt: skip
    assert check_worktrees(allowed) == []
    assert "只能建在" in check_worktrees([str(MAIN), str(MAIN.parent / "copy")])[0]
    many = [str(MAIN / f".claude/worktrees/{number}") for number in range(9)]
    assert check_worktrees(many[:8]) == []
    assert check_worktrees(many) == ["有 9 個工作樹，最多 8 個。先刪掉已合併的"]


def test_other_copies_next_to_the_repository_are_reported(tmp_path: Path) -> None:
    for name in ("repo", "repo-test", "other"):
        (tmp_path / name).mkdir()
    assert check_copies(tmp_path / "repo") == [
        "repo-test：不要在旁邊另外複製一份。需要分開修改時用工作樹"
    ]


def test_cross_device_publish_killed_mid_copy_leaves_no_partial_database(
    main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno
    import os
    import select
    import shutil
    import signal

    source = main / "finished.db"
    payload = b"SQLite format 3\x00" + b"x" * 2048
    source.write_bytes(payload)

    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_fd)

            def exdev(self: Path, target: Path) -> None:
                raise OSError(errno.EXDEV, "cross device")

            def partial(src: object, dst: object, *args: object, **kwargs: object) -> None:
                data = src.read(100)  # type: ignore[attr-defined]
                dst.write(data)  # type: ignore[attr-defined]
                dst.flush()  # type: ignore[attr-defined]
                os.fsync(dst.fileno())  # type: ignore[attr-defined]
                os.write(write_fd, b"G")
                os.read(write_fd, 1)

            Path.hardlink_to = exdev  # type: ignore[method-assign]
            shutil.copyfileobj = partial  # type: ignore[assignment]
            publish(source)
        finally:
            os._exit(0)
    os.close(write_fd)
    try:
        ready, _, _ = select.select([read_fd], [], [], 30)
        assert ready and os.read(read_fd, 1) == b"G"
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    finally:
        os.close(read_fd)

    assert not places.DATABASE.exists()
    assert source.read_bytes() == payload

    def exdev_retry(self: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "cross device")

    monkeypatch.setattr(Path, "hardlink_to", exdev_retry)
    publish(source)
    assert places.DATABASE.read_bytes() == payload
    assert not source.exists()
    assert list(places.DATABASE.parent.glob(".msa.db.*.tmp")) == []


def test_cross_device_publish_refuses_existing_database_and_cleans_temp(
    main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno

    (main / "data").mkdir(exist_ok=True)
    places.DATABASE.write_bytes(b"existing")
    source = main / "new.db"
    source.write_bytes(b"new")

    def exdev(self: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "cross device")

    monkeypatch.setattr(Path, "hardlink_to", exdev)
    with pytest.raises(PlaceError, match="不會覆蓋"):
        publish(source)
    assert places.DATABASE.read_bytes() == b"existing"
    assert source.read_bytes() == b"new"
    assert list(places.DATABASE.parent.glob(".msa.db.*.tmp")) == []


def test_cross_device_publish_does_not_overwrite_racing_database(
    main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno

    source = main / "finished.db"
    source.write_bytes(b"verified source")

    def exdev(self: Path, target: Path) -> None:
        raise OSError(errno.EXDEV, "cross device")

    def race(source_path: Path, target: Path) -> None:
        target.write_bytes(b"created by another process")
        raise OSError(errno.EOPNOTSUPP, "no hard links")

    monkeypatch.setattr(Path, "hardlink_to", exdev)
    monkeypatch.setattr("msa.places.os.link", race)
    with pytest.raises(PlaceError, match="不支援安全發布"):
        publish(source)
    assert places.DATABASE.read_bytes() == b"created by another process"
    assert source.read_bytes() == b"verified source"
    assert list(places.DATABASE.parent.glob(".msa.db.*.tmp")) == []
