import hashlib
import time

import pytest
from fastapi.testclient import TestClient

from textcut import __version__, desktop, fetch, updates
from textcut.api import create_app
from textcut.config import AppConfig, load_config, save_config
from textcut.jobs import Cancelled, Job, JobStatus, UserError
from test_offline import Web

DOWNLOADS = f"https://github.com/{updates.REPO}/releases/download"


def release(version, body="", size=10, digest="sha256:" + "a" * 64, **kw):
    return {"tag_name": f"v{version}", "body": body, "published_at": "2026-12-26T10:00:00Z", "draft": False,
            "prerelease": False, "html_url": "https://x", "assets": [{
                "name": f"FillersSetup-{version}.exe", "size": size, "digest": digest,
                "browser_download_url": f"{DOWNLOADS}/v{version}/FillersSetup-{version}.exe"}], **kw}


def test_versions_compare_as_numbers():
    assert updates.parse_version("v1.10.0") > updates.parse_version("1.9.3")
    assert updates.parse_version("1.2") == (1, 2, 0)
    assert updates.parse_version("1.2.0-beta") is None and updates.parse_version(None) is None


def test_notes_cover_every_version_in_between():
    got = updates.newer_release([release("1.10.0", "c"), release("1.9.0", "b"), release("1.8.0", "a")], "1.8.0")
    assert got["version"] == "1.10.0"
    assert [(n["version"], n["notes"]) for n in got["notes"]] == [("1.10.0", "c"), ("1.9.0", "b")]


def test_drafts_tests_and_older_versions_are_not_offered():
    assert updates.newer_release([release("9.0.0", draft=True), release("9.0.0", prerelease=True),
                                  release("1.0.0")], "1.0.0") is None


def test_a_release_without_a_safe_installer_is_not_offered():
    other = release("2.0.0")
    other["assets"][0]["browser_download_url"] = "https://github.com/someone/else/releases/download/x.exe"
    for bad in (release("2.0.0", digest=None), release("2.0.0", assets=[]), other):
        assert updates.newer_release([bad], "1.0.0") is None
    assert updates.newer_release([release("2.0.0", assets=[]), release("1.5.0")], "1.0.0")["version"] == "1.5.0"


def test_changelog_is_read_and_covers_this_version():
    text = "# Changelog\nintro\n\n## 1.1.0 - 2026-01-02\n\n### New\n- b\n\n## 1.0.0 - 2026-01-01\n- a\n"
    notes = updates.parse_changelog(text)
    assert notes[0] == {"version": "1.1.0", "date": "2026-01-02", "notes": "### New\n- b"}
    assert [n["version"] for n in updates.between(notes, "1.0.0", "1.1.0")] == ["1.1.0"]
    assert updates.between(notes, None, "1.1.0") == []  # a first install has nothing "new"
    assert updates.changelog()[0]["version"] == __version__


@pytest.fixture
def web(monkeypatch):
    w = Web()
    w.base = f"http://127.0.0.1:{w.server.server_port}"
    monkeypatch.setenv("FILLERS_RELEASES", f"{w.base}/releases")
    monkeypatch.setattr(fetch, "RETRY_SECONDS", 0.01)
    monkeypatch.setattr(fetch, "SPARE", 0)

    def publish(version, data=b"installer" * 1000, digest=None):
        import json
        r = release(version, "- new", len(data), "sha256:" + (digest or hashlib.sha256(data).hexdigest()))
        r["assets"][0]["browser_download_url"] = f"{w.base}/{version}.exe"
        w.files["/releases"], w.files[f"/{version}.exe"] = json.dumps([r]).encode(), data
    w.publish = publish
    yield w
    w.server.shutdown()


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    return calls


def up(tmp_path):
    return updates.Updates(lambda: tmp_path / "data", tmp_path / "My apps" / "Fillers", lambda: True)


def job():
    return Job(JobStatus(id="u", kind="update"))


def test_an_update_waits_for_other_work_then_hands_over(tmp_path, web, started):
    web.publish("9.0.0")
    u, busy, closed = up(tmp_path), [1, 1], []
    u.check()
    assert u.available["version"] == "9.0.0" and u.error is None

    def others():
        assert not started
        return busy.pop() if busy else []
    u.install(job(), others, lambda: closed.append(1))
    assert closed and "/UPDATE" in started[0] and f'/DIR="{tmp_path / "My apps" / "Fillers"}"' in started[0]


def test_a_damaged_update_never_runs(tmp_path, web, started):
    web.publish("9.0.0", digest="0" * 64)
    u, closed = up(tmp_path), []
    u.check()
    with pytest.raises(UserError, match="damaged"):
        u.install(job(), lambda: [], lambda: closed.append(1))
    web.publish("9.0.0")
    u.check()
    exe = u.folder / "FillersSetup-9.0.0.exe"
    exe.write_bytes(b"x" * u.available["size"])  # swapped since: same size, other contents
    with pytest.raises(UserError, match="damaged"):
        u.install(job(), lambda: [], lambda: closed.append(1))
    assert not started and not closed and not exe.exists()


def test_a_cancelled_update_changes_nothing(tmp_path, web, started):
    web.publish("9.0.0")
    u, j = up(tmp_path), job()
    u.check()
    j.cancel_event.set()
    with pytest.raises(Cancelled):
        u.install(j, lambda: [], lambda: None)
    assert not started


def test_no_internet_is_quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("FILLERS_RELEASES", "http://127.0.0.1:9/releases")
    u = up(tmp_path)
    u.check()
    assert u.available is None and "internet" in u.error


def test_used_installers_are_removed(tmp_path):
    u = up(tmp_path)
    u.folder.mkdir(parents=True)
    old, new = u.folder / f"FillersSetup-{__version__}.exe", u.folder / "FillersSetup-99.0.0.exe.part"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    u.tidy()
    assert not old.exists() and new.exists()


def test_whats_new_shows_once_after_an_update(tmp_path, monkeypatch):
    path = tmp_path / "c.json"
    save_config(AppConfig(data_dir=tmp_path, seen_version="0.0.1"), path)
    c = TestClient(create_app(config_path=path), base_url="http://127.0.0.1", headers={"X-TextCut": "1"})
    assert [n["version"] for n in c.get("/api/updates").json()["whats_new"]][0] == __version__
    c.post("/api/updates/seen")
    assert c.get("/api/updates").json()["whats_new"] == [] and load_config(path).seen_version == __version__
    assert c.post("/api/updates/install").status_code == 400  # running from source: nothing to replace


def test_closing_for_an_update_asks_nothing():
    w = desktop.AppWindow()
    w.view = type("V", (), {"destroy": lambda self: None})()
    w.close()
    assert w.closing_for_update
