import os
import socket
import tomllib
from pathlib import Path

import numpy
import pytest
from fastapi.testclient import TestClient

from msa import frontend, places
from msa.api import create_app
from msa.cli import HOST, main
from msa.places import ROOT
from msa.store import Store


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<title>MSA</title>", encoding="utf-8")
    return TestClient(create_app(tmp_path), base_url="http://127.0.0.1")


def test_health_lists_the_three_categories(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["categories"] == ["B649", "P638", "T539"]


def test_screen_is_served_from_the_same_address(client: TestClient) -> None:
    assert "<title>MSA</title>" in client.get("/").text


def test_other_host_names_are_refused(client: TestClient) -> None:
    assert client.get("/api/health", headers={"host": "example.com"}).status_code == 400


def test_busy_port_is_explained(capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket() as busy:
        busy.bind((HOST, 0))
        busy.listen()
        port = busy.getsockname()[1]
        assert main(["run", "--no-browser", "--port", str(port)]) == 1
    assert "已被使用" in capsys.readouterr().err


def test_numpy_is_pinned_to_the_installed_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert f"numpy=={numpy.__version__}" in project["dependencies"]


def test_screen_is_rebuilt_only_after_a_change(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "dist").mkdir()
    source = tmp_path / "src" / "App.vue"
    built = tmp_path / "dist" / "index.html"
    source.write_text("a", encoding="utf-8")
    assert frontend.needs_build(tmp_path)
    built.write_text("b", encoding="utf-8")
    os.utime(source, (100, 100))
    os.utime(built, (200, 200))
    assert not frontend.needs_build(tmp_path)
    os.utime(source, (300, 300))
    assert frontend.needs_build(tmp_path)


def test_missing_npm_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(frontend.shutil, "which", lambda _: None)
    with pytest.raises(frontend.FrontendError, match="npm"):
        frontend.ensure_built(tmp_path)


def test_restore_has_no_force_option_and_refuses_existing_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exited:
        main(["run", "--restore", "--force"])
    assert exited.value.code != 0
    for name, value in {
        "ROOT": tmp_path,
        "MAIN": tmp_path,
        "DATABASE": tmp_path / "data" / "msa.db",
    }.items():
        monkeypatch.setattr(places, name, value)
    places.DATABASE.parent.mkdir(parents=True)
    Store(places.DATABASE, create=True).close()
    assert main(["run", "--restore"]) == 1
    assert "不會覆蓋" in capsys.readouterr().err
