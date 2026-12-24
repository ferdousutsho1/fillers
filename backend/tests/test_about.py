import json

import pytest
from fastapi.testclient import TestClient

from textcut import __version__, about
from textcut.api import create_app
from textcut.config import AppConfig, save_config


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(about, "nvidia_card", lambda: "NVIDIA GeForce RTX 5060 Ti")
    path = tmp_path / "c.json"
    save_config(AppConfig(data_dir=tmp_path, elevenlabs_api_key="sk_secret_value"), path)
    return TestClient(create_app(config_path=path), base_url="http://127.0.0.1", headers={"X-TextCut": "1"})


def test_a_report_only_knows_about_the_pc(client, tmp_path):
    got = client.get("/api/about").json()
    assert got == {"version": __version__, "windows": about.windows(), "graphics": "NVIDIA GeForce RTX 5060 Ti",
                   "logs": False}
    assert "secret" not in json.dumps(got) and str(tmp_path) not in json.dumps(got)


def test_windows_11_is_not_called_10(monkeypatch):
    v = type("V", (), {"build": 26300})()
    monkeypatch.setattr(about.sys, "getwindowsversion", lambda: v, raising=False)
    monkeypatch.setattr(about.sys, "platform", "win32")
    assert about.windows().startswith("Windows 11") and "26300" in about.windows()
    v.build = 19045
    assert about.windows().startswith("Windows 10")


def test_the_log_folder_opens_only_when_there_is_one(client, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("os.startfile", opened.append, raising=False)
    assert client.post("/api/about/logs").status_code == 404 and not opened
    (tmp_path / "logs").mkdir()
    assert client.get("/api/about").json()["logs"] is True
    assert client.post("/api/about/logs").status_code == 200 and opened == [tmp_path / "logs"]


def test_the_licence_is_shown(client):
    got = client.get("/api/licences").json()
    assert "Commons Clause" in got["licence"] and "MIT License" in got["licence"]
    assert all(p["name"] and p["licence"] for p in got["parts"])
