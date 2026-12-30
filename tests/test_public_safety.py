import os

import pytest

from public_safety import MAX_BYTES, check_clone, check_file, check_worktree


def test_repository_has_nothing_private() -> None:
    assert check_worktree() == []


@pytest.mark.skipif("CI" in os.environ, reason="GitHub 上不推送，改由 ci.yml 檢查 PR 的提交")
def test_this_clone_is_ready_to_push() -> None:
    assert check_clone() == []


# 樣本分段組合，這個檔案本身才不會被檢查擋下。
@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("notes.md", "/Us" + "ers/someone/work", "本機路徑"),
        ("notes.md", "/ho" + "me/someone/work", "本機路徑"),
        ("notes.md", "someone" + "@" + "mail.example.org", "信箱"),
        ("notes.md", "gh" + "p_" + "a" * 36, "金鑰"),
        ("results.db", "", "不能進公開庫"),
        (".env.local", "", "不能進公開庫"),
        ("big.txt", "a" * (MAX_BYTES + 1), "超過"),
    ],
)
def test_private_content_is_reported(name: str, text: str, expected: str) -> None:
    problems = list(check_file(name, text.encode()))
    assert len(problems) == 1
    assert expected in problems[0]


def test_report_does_not_repeat_the_private_text() -> None:
    secret = "gh" + "p_" + "b" * 36
    assert secret not in "".join(check_file("notes.md", secret.encode()))


def test_anonymous_mail_is_allowed() -> None:
    assert list(check_file("notes.md", b"1+someone@users.noreply.github.com")) == []
