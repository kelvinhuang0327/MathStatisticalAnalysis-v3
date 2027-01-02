import errno
import sqlite3
import subprocess

import pytest

from msa import api, cli, notify


@pytest.mark.parametrize(
    ("output", "exit_code", "reason"),
    [
        (
            "B649 缺第 115000100 期，之後的先不加入",
            1,
            "中間缺了期次，之後的先沒有加入。",
        ),
        ("連不上官方網站", 1, "連不上官方網站，請確認網路。"),
        (
            "資料庫正在被其他程式使用，請等它結束後再試一次。",
            1,
            "資料庫正在被其他程式使用，請等它結束後再試一次。",
        ),
        (
            "T539 第 116000005 期過了截止時間，沒有全部固定",
            1,
            "有期次過了截止時間，沒有全部事前固定。",
        ),
        (
            "T539 T-0007：算了 10 分鐘還沒有完成，這次先跳過",
            1,
            "計算卡住，這次沒有全部算完。",
        ),
        (
            "T539 T-0007：單獨重試已達 30 分鐘上限，這次先跳過",
            1,
            "計算卡住，這次沒有全部算完。",
        ),
        (
            "計算卡住：連續 3 次超過 10 分鐘沒有任何進度，停止補算。",
            1,
            "計算卡住，這次沒有全部算完。",
        ),
        ("補算失敗：原始錯誤內容", 1, notify.NIGHTLY_DEFAULT_REASON),
        ("備份失敗：原始錯誤內容", 1, "備份沒有完成。"),
        ("期次更新已停止。", 130, notify.NIGHTLY_STOPPED_REASON),
    ],
)
def test_scheduled_update_uses_safe_reason_and_preserves_exit_code(
    monkeypatch: pytest.MonkeyPatch,
    output: str,
    exit_code: int,
    reason: str,
) -> None:
    monkeypatch.setenv("XPC_SERVICE_NAME", notify.NIGHTLY_SERVICE)

    def update() -> int:
        print(output)
        return exit_code

    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command: list[str], **options: object) -> None:
        calls.append((command, options))

    monkeypatch.setattr(cli, "update", update)
    monkeypatch.setattr(notify.subprocess, "run", fake_run)

    assert cli.main(["run", "--update"]) == exit_code
    assert len(calls) == 1
    command, options = calls[0]
    assert command[0] == "/usr/bin/osascript"
    assert "on run argv" in command[2]
    assert command[-2:] == [
        notify.NIGHTLY_TITLE,
        f"{reason}請開啟系統狀態頁查看。",
    ]
    assert options["timeout"] == 5
    assert options["check"] is False


@pytest.mark.parametrize("exit_code", [0, 1])
def test_update_only_notifies_for_scheduled_failures(
    monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    monkeypatch.setenv("XPC_SERVICE_NAME", "manual-run")
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_options: object) -> None:
        calls.append(command)

    monkeypatch.setattr(cli, "update", lambda: exit_code)
    monkeypatch.setattr(notify.subprocess, "run", fake_run)

    assert cli.main(["run", "--update"]) == exit_code
    assert calls == []


def test_successful_scheduled_update_does_not_notify(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XPC_SERVICE_NAME", notify.NIGHTLY_SERVICE)
    calls: list[list[str]] = []
    monkeypatch.setattr(cli, "update", lambda: 0)
    monkeypatch.setattr(notify.subprocess, "run", lambda command, **_: calls.append(command))

    assert cli.main(["run", "--update"]) == 0
    assert calls == []


@pytest.mark.parametrize(
    "failure",
    [
        FileNotFoundError("missing osascript"),
        subprocess.TimeoutExpired("/usr/bin/osascript", 5),
    ],
    ids=["missing-osascript", "timeout"],
)
def test_notification_errors_do_not_change_update_exit_code(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    monkeypatch.setenv("XPC_SERVICE_NAME", notify.NIGHTLY_SERVICE)

    def fail_run(_command: list[str], **_options: object) -> None:
        raise failure

    monkeypatch.setattr(cli, "update", lambda: 1)
    monkeypatch.setattr(notify.subprocess, "run", fail_run)

    assert cli.main(["run", "--update"]) == 1


@pytest.mark.parametrize(
    ("service", "expected"),
    [(notify.NIGHTLY_SERVICE, 1), ("manual-run", 0)],
    ids=["scheduled", "manual"],
)
@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (OSError(errno.ENOSPC, "No space left on device"), "磁碟空間不足。"),
        (sqlite3.OperationalError("disk I/O error"), notify.NIGHTLY_DEFAULT_REASON),
        (RuntimeError("unexpected"), notify.NIGHTLY_DEFAULT_REASON),
    ],
    ids=["disk-full", "database", "crash"],
)
def test_an_error_during_the_scheduled_update_still_notifies(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    reason: str,
    service: str,
    expected: int,
) -> None:
    monkeypatch.setenv("XPC_SERVICE_NAME", service)
    calls: list[list[str]] = []

    def update() -> int:
        raise error

    monkeypatch.setattr(cli, "update", update)
    monkeypatch.setattr(notify.subprocess, "run", lambda command, **_: calls.append(command))

    if isinstance(error, OSError):
        assert cli.main(["run", "--update"]) == 1
    else:
        with pytest.raises(type(error)):
            cli.main(["run", "--update"])
    assert [command[-1] for command in calls] == [f"{reason}請開啟系統狀態頁查看。"] * expected


def test_notification_arguments_keep_quotes_and_newlines_out_of_script() -> None:
    local_path = "/Users/" + "local"
    email = "user@" + "example.com"
    output = f'連不上官方網站"\ndisplay alert "未授權內容" {local_path} {email}'
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_options: object) -> None:
        calls.append(command)

    notify.notify_failure(
        1,
        output,
        env={"XPC_SERVICE_NAME": notify.NIGHTLY_SERVICE},
        run=fake_run,
    )

    assert len(calls) == 1
    command = calls[0]
    assert command[2].count("display notification") == 1
    assert output not in command[2]
    assert command[-1] == "連不上官方網站，請確認網路。請開啟系統狀態頁查看。"
    assert local_path not in command[-1]
    assert email not in command[-1]


def test_api_and_notification_share_the_status_reason_mapping() -> None:
    assert api.NIGHTLY_REASONS is notify.NIGHTLY_REASONS


def test_database_busy_reason_keeps_existing_priority() -> None:
    busy = "資料庫正在被其他程式使用，請等它結束後再試一次。"
    assert notify.nightly_reason(busy) == busy
    assert notify.nightly_reason(f"備份失敗；{busy}") == "備份沒有完成。"


def test_nonzero_osascript_result_is_ignored() -> None:
    calls: list[list[str]] = []
    options_seen: list[dict[str, object]] = []

    def failed_run(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        options_seen.append(options)
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="private error")

    notify.notify_failure(
        1,
        "備份失敗",
        env={"XPC_SERVICE_NAME": notify.NIGHTLY_SERVICE},
        run=failed_run,
    )

    assert len(calls) == 1
    assert options_seen[0]["check"] is False
    assert "private error" not in calls[0][-1]
