"""公開庫檢查：資料檔、本機路徑、信箱與金鑰都不能進庫。

- 測試時檢查工作目錄。
- 推送前（.githooks/pre-push）檢查每個新提交，包含中途加過又刪掉的檔案。
"""

import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 1_000_000
DATA_SUFFIXES = {
    ".csv", ".db", ".env", ".gz", ".jsonl", ".key", ".parquet", ".pem", ".pkl",
    ".sqlite", ".sqlite3", ".zip",
}  # fmt: skip
CONTENT_RULES = {
    "本機路徑": re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\"),
    # 只從字串開頭比對，超長的單行才不會越跑越慢。
    "信箱": re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}"),
    "金鑰": re.compile(
        r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}"
        r"|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    ),
}
# npm 產生的鎖定檔會寫入套件作者自己公開的聯絡信箱。
MAIL_EXEMPT = {"frontend/package-lock.json"}
PRIVATE_MAIL = re.compile(r"@(?:users\.noreply\.github\.com|anthropic\.com)$")


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def check_file(name: str, data: bytes) -> Iterator[str]:
    path = Path(name)
    if path.suffix.lower() in DATA_SUFFIXES or path.name.startswith(".env"):
        yield f"{name}：這類檔案不能進公開庫"
    if len(data) > MAX_BYTES:
        yield f"{name}：{len(data):,} bytes，超過 {MAX_BYTES:,}"
    # 只回報位置與類別，不印出內容，以免再次外洩。
    for number, line in enumerate(data.decode("utf-8", errors="ignore").splitlines(), start=1):
        for label, rule in CONTENT_RULES.items():
            if label == "信箱" and name in MAIL_EXEMPT:
                continue
            hits = (m.group() for m in rule.finditer(line))
            if any(label != "信箱" or not PRIVATE_MAIL.search(hit) for hit in hits):
                yield f"{name}:{number}：含有{label}"


def check_worktree() -> list[str]:
    names = git("ls-files", "-co", "--exclude-standard", "-z").decode().split("\0")
    problems: list[str] = []
    for name in filter(None, names):
        path = ROOT / name
        if path.is_file():
            problems.extend(check_file(name, path.read_bytes()))
    return problems


def check_clone() -> list[str]:
    """這份複本推送前需要的兩項設定。工作樹共用同一份設定。"""
    problems: list[str] = []
    if not PRIVATE_MAIL.search(git("var", "GIT_AUTHOR_IDENT").decode().split("<")[1].split(">")[0]):
        problems.append(
            "提交信箱不是匿名信箱。請執行：git config user.email "
            '"$(gh api user -q \'"\\(.id)+\\(.login)@users.noreply.github.com"\')"'
        )
    hooks = subprocess.run(
        ["git", "config", "core.hooksPath"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if hooks.stdout.strip() != ".githooks":
        problems.append("推送前檢查沒有啟用。請執行：git config core.hooksPath .githooks")
    return problems


def check_commits(tip: str, *known: str) -> list[str]:
    """檢查 tip 比 known 多出來的提交：作者信箱、訊息與每個檔案版本。"""
    new = (tip, "--not", *(known or ("--remotes=origin",)))
    problems: list[str] = []
    for line in git("log", "--format=%h %ae %ce", *new).decode().splitlines():
        commit, *mails = line.split(" ")
        if not all(PRIVATE_MAIL.search(mail) for mail in mails):
            problems.append(f"提交 {commit}：作者信箱不是 GitHub 匿名信箱")
    problems.extend(check_file("提交訊息", git("log", "--format=%B", *new)))
    for line in git("rev-list", "--objects", *new).decode().splitlines():
        sha, _, name = line.partition(" ")
        if name and git("cat-file", "-t", sha).strip() == b"blob":
            problems.extend(check_file(name, git("cat-file", "blob", sha)))
    return problems


def main() -> int:
    """推送前由 git 從標準輸入給提交清單；自動測試則用兩個參數指定起訖提交。"""
    problems: list[str] = []
    if len(sys.argv) == 3:  # 自動測試：檢查 PR 帶進來的提交
        problems.extend(check_commits(sys.argv[2], sys.argv[1]))
    else:
        for line in sys.stdin:
            tip = line.split()[1]
            if tip.strip("0"):
                problems.extend(check_commits(tip))
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print("檢查沒有通過：這是公開庫，請先移除上列內容。", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
