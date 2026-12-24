import os
import socket
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient

from textcut import desktop
from textcut.api import create_app
from textcut.jobs import JobManager

H = {"X-TextCut": "1"}


class FakeWindow:
    def __init__(self):
        self.asked, self.focused = [], 0

    def pick(self, kind):
        self.asked.append(kind)
        return ("a.wav", "b.wav") if kind == "files" else "a.wav"

    def focus(self):
        self.focused += 1


def client(tmp_path, window=None):
    os.environ["TEXTCUT_DATA_DIR"] = str(tmp_path)
    return TestClient(create_app(tmp_path / "config.json", window=window), base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def _data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("TEXTCUT_DATA_DIR", str(tmp_path))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_app_says_who_it_is(tmp_path):
    d = client(tmp_path).get("/api/app").json()
    assert d["name"] == "fillers" and d["version"] and d["windowed"] is False
    assert client(tmp_path, FakeWindow()).get("/api/app").json()["windowed"] is True


def test_focus_brings_the_window_forward(tmp_path):
    w = FakeWindow()
    assert client(tmp_path, w).post("/api/window/focus", headers=H).json() == {"focused": True}
    assert w.focused == 1
    assert client(tmp_path).post("/api/window/focus", headers=H).json() == {"focused": False}


def test_pickers_use_the_window(tmp_path):
    w = FakeWindow()
    c = client(tmp_path, w)
    assert c.post("/api/pick-file", headers=H).json() == {"path": "a.wav"}
    assert c.post("/api/pick-files", headers=H).json() == {"paths": ["a.wav", "b.wav"]}
    assert c.post("/api/pick-folder", headers=H).json() == {"path": "a.wav"}
    assert w.asked == ["file", "files", "folder"]


def test_startup_animation_setting(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/config").json()["startup_animation"] is True
    c.put("/api/config", json={"startup_animation": False}, headers=H)
    assert c.get("/api/config").json()["startup_animation"] is False


def test_bundled_ffmpeg_comes_first(tmp_path, monkeypatch):
    (tmp_path / "ffmpeg").mkdir()
    monkeypatch.setenv("PATH", "C:\\other")
    desktop.use_bundled_tools(tmp_path)
    assert os.environ["PATH"].split(os.pathsep) == [str(tmp_path / "ffmpeg"), "C:\\other"]


def test_port_states(tmp_path):
    port = free_port()
    t0 = time.monotonic()
    assert desktop.instance_state(port) == "free"
    assert time.monotonic() - t0 < 0.5
    with socket.socket() as s:  # some other program that never answers like Fillers
        s.bind(("127.0.0.1", port))
        s.listen()
        assert desktop.instance_state(port, timeout=0.3) == "busy"
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path / "c.json"), port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.02)
    try:
        assert desktop.instance_state(port) == "fillers"
    finally:
        server.should_exit = True
        t.join(5)


def test_closing_names_the_running_work():
    jobs, go = JobManager(), threading.Event()
    assert desktop.busy_jobs(jobs) == []
    for kind in ("transcribe", "export", "download:x"):
        jobs.start(kind, lambda job: go.wait(5))
    assert desktop.busy_jobs(jobs) == ["a transcription", "an export", "a model download"]
    go.set()


def test_splash_waits_for_the_clip_and_the_server():
    s = desktop.Splash(length=0.2)
    t0 = time.monotonic()
    s.wait()
    assert time.monotonic() - t0 >= 0.19
    s = desktop.Splash(length=5)
    s.skip()
    t0 = time.monotonic()
    s.wait()
    assert time.monotonic() - t0 < 0.5


def test_splash_page_has_the_animation_and_no_script_from_elsewhere():
    page = desktop.splash_html()
    assert "ff-intro" in page and "skip" in page
    assert 'src="http' not in page
