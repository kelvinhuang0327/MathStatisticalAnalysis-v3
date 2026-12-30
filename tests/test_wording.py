import json
from pathlib import Path

import pytest

from msa.api import create_app
from msa.cli import ROOT
from msa.wording import scan_frontend, scan_text


def test_screens_use_only_approved_wording() -> None:
    assert scan_frontend(ROOT / "frontend") == []


def test_api_uses_only_approved_wording(tmp_path: Path) -> None:
    schema = json.dumps(create_app(tmp_path).openapi(), ensure_ascii=False)
    assert list(scan_text("API", schema)) == []


@pytest.mark.parametrize(
    ("text", "use"),
    [
        ("大樂透排行", "B649"),
        ("今彩539", "T539"),
        ("下次開獎", "期次更新"),
        ("每期買 5 注", "組"),
        ("五注", "組"),
        ("成功率", "達標率"),
        ("BIG_LOTTO", "類別代號"),
        ("ticketCount", "group"),
        ("best_bet", "group"),
        ("bestBet", "group"),
    ],
)
def test_avoided_words_are_reported(text: str, use: str) -> None:
    findings = list(scan_text("sample", text))
    assert [f.use for f in findings] == [use]


@pytest.mark.parametrize("text", ["請多注意", "色彩", "alphabet", "better", "between", "B649 5 組"])
def test_ordinary_words_pass(text: str) -> None:
    assert list(scan_text("sample", text)) == []


def test_file_names_and_contents_are_both_checked(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "public").mkdir()
    (tmp_path / "index.html").write_text("<title>開獎</title>", encoding="utf-8")
    (tmp_path / "src" / "LottoPage.vue").write_text("<p>5 組</p>", encoding="utf-8")
    assert {f.where for f in scan_frontend(tmp_path)} == {"index.html", "src/LottoPage.vue（檔名）"}
