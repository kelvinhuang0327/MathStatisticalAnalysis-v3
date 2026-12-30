"""畫面用語檢查：出現避用的詞就列出位置與建議用語。"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

# 順序有意義：較長、較明確的詞放前面。
AVOID: tuple[tuple[str, str], ...] = (
    (r"大樂透", "B649"),
    (r"威力彩", "P638"),
    (r"今彩(?:539)?", "T539"),
    (r"樂透", "類別代號"),
    (r"彩種", "類別"),
    (r"彩[券票]", "組合"),
    (r"開獎", "期次更新"),
    (r"選號", "下期組合"),
    (r"中獎", "達標"),
    (r"獎", "等級"),
    (r"成功率", "達標率"),
    (r"注數", "組數"),
    (r"下注|投注", "組合"),
    (r"[0-9０-９一二三四五六七八九十幾每單多]\s*注(?![意重明入音])", "組"),
    (r"票", "組合"),
    (r"lott(?:o|ery|eries)", "類別代號"),
    (r"powerball|jackpot|gambl\w*", "類別代號"),
    # 也要抓到 ticketCount、bestBet 這種大小寫相連的名稱，但放過 better、alphabet。
    (r"(?<![a-z])(?:tickets?|bets?|betting)(?-i:(?![a-z]))", "group"),
    (r"(?-i:(?<=[a-z])(?:Tickets?|Bets?|Betting)(?![a-z]))", "group"),
)
_PATTERN = re.compile(
    "|".join(f"(?P<r{i}>{pattern})" for i, (pattern, _) in enumerate(AVOID)), re.IGNORECASE
)
TEXT_SUFFIXES = {".vue", ".ts", ".css", ".html", ".json", ".svg", ".webmanifest"}


class Finding(NamedTuple):
    where: str
    line: int
    found: str
    use: str


def scan_text(where: str, text: str) -> Iterator[Finding]:
    for number, line in enumerate(text.splitlines(), start=1):
        for match in _PATTERN.finditer(line):
            assert match.lastgroup is not None
            yield Finding(where, number, match.group(), AVOID[int(match.lastgroup[1:])][1])


def scan_frontend(frontend: Path) -> list[Finding]:
    """檢查使用者看得到的檔案，包含檔名。"""
    files = [frontend / "index.html"]
    for folder in ("src", "public"):
        files.extend(p for p in sorted((frontend / folder).rglob("*")) if p.is_file())
    findings: list[Finding] = []
    for path in files:
        name = path.relative_to(frontend).as_posix()
        findings.extend(scan_text(f"{name}（檔名）", name))
        if path.suffix in TEXT_SUFFIXES:
            findings.extend(scan_text(name, path.read_text(encoding="utf-8")))
    return findings
