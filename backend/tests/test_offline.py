"""The offline folder: downloads, libraries, finding and moving models, and paid work."""
import hashlib
import io
import re
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from textcut import align, fetch, local_files, packs
from textcut.api import create_app
from textcut.config import AppConfig, load_config, save_config
from textcut.jobs import Cancelled, Job, JobStatus, UserError
from textcut.local_files import MARKER, Places
from textcut.transcribe import registry

WHISPER, CRISPER, TIMING = "faster-whisper-large-v3", "crisperwhisper", "nyra-aligner-en"


class Web:
    """A small file server that can break off mid-file, like a real connection."""

    def __init__(self):
        self.files, self.asked, self.break_after, self.ranges = {}, [], None, True
        web = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = web.files.get(self.path)
                rng = self.headers.get("Range")
                web.asked.append((self.path, rng))
                if data is None:
                    self.send_error(404)
                    return
                start = int(re.match(r"bytes=(\d+)", rng)[1]) if rng and web.ranges else 0
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                body = data[start:]
                if web.break_after and len(body) > web.break_after:
                    body, web.break_after = body[:web.break_after], None
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, path: str, data: bytes) -> dict:
        self.files["/" + path] = data
        return {"path": path.split("/")[-1], "url": f"http://127.0.0.1:{self.server.server_port}/{path}",
                "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def wheel(**files) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name.replace("__", "/"), text)
    return b.getvalue()


@pytest.fixture
def web(monkeypatch):
    """Small stand-ins for the real models and libraries."""
    w = Web()
    big = {WHISPER: b"w" * 1_200_000, CRISPER: b"c" * 1_300_000, "crisperwhisper-medium": b"m" * 1_100_000,
           TIMING: b"t" * 1_050_000}
    models = {m: {"repo": m, "files": [w.add(f"{m}/config.json", b"{}"), w.add(f"{m}/model.bin", data),
                                       w.add(f"{m}/README.md", b"hi")]} for m, data in big.items()}
    zips = {"whisper": {"fw_probe__init__.py": "", "torch__include__x.h": "no", "fw_probe__big.lib": "no",
                        "a-1.data__purelib__fw_extra.py": "x = 1", "a-1.data__scripts__run.py": "no"},
            "verbatim": {"cw_probe__init__.py": ""}}
    pk = {n: {"version": "v1", "unpacked": 1000, "longest_path": 50,
              "files": [w.add(f"{n}/{n}-1-py3-none-any.whl", wheel(**z))]} for n, z in zips.items()}
    fake = {"python": "3.12", "packs": pk, "models": models}
    for mod in (local_files, packs, registry):
        monkeypatch.setattr(mod, "manifest", lambda: fake)
    monkeypatch.setattr(packs, "supported", lambda: True)
    monkeypatch.setattr(local_files, "nvidia_card", lambda: None)
    monkeypatch.setattr(registry, "ENGINE_MODULES", {"faster-whisper": ("fw_probe",), "crisperwhisper": ("cw_probe",)})
    monkeypatch.setattr(fetch, "RETRY_SECONDS", 0.01)
    monkeypatch.setattr(fetch, "SPARE", 0)
    monkeypatch.setattr(local_files, "MAX_ROOT", 250)  # the test folder's own path is long
    w.manifest, path = fake, list(sys.path)
    yield w
    sys.path[:] = path
    w.server.shutdown()


def job() -> Job:
    return Job(JobStatus(id="x", kind="download"))


def put_model(where: Path, mid: str, m: dict, complete=False) -> Path:
    where.mkdir(parents=True, exist_ok=True)
    for f, data in zip(m["models"][mid]["files"], (b"{}", None, b"hi")):
        size = f["size"]
        (where / f["path"]).write_bytes(data if data is not None else b"z" * size)
    if complete:
        (where / MARKER).write_text("ok")
    return where


@pytest.fixture
def app(tmp_path, web):
    def make(**cfg):
        path = tmp_path / "data" / "config.json"
        save_config(AppConfig(data_dir=tmp_path / "data", **cfg), path)
        a = create_app(config_path=path)
        c = TestClient(a, base_url="http://127.0.0.1", headers={"X-TextCut": "1"})
        c.cfg = lambda: load_config(path)
        c.state = a.state.textcut
        return c
    return make


def finish(client, r) -> dict:
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    for _ in range(400):
        s = client.get(f"/api/jobs/{jid}").json()
        if s["state"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("job never ended")


# ---------- downloads ----------

def test_a_broken_connection_carries_on_from_where_it_stopped(tmp_path, web):
    web.break_after = 1_100_000
    j = job()
    registry.download(tmp_path, WHISPER, j)
    assert registry.installed(tmp_path) == [WHISPER]
    assert (tmp_path / "models" / WHISPER / "model.bin").read_bytes() == b"w" * 1_200_000
    assert any(r and r != "bytes=0-" for _, r in web.asked)


def test_a_cancelled_download_resumes_later(tmp_path, web):
    f = web.manifest["models"][WHISPER]["files"][1]
    part = tmp_path / "models" / WHISPER / "model.bin.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"w" * 500_000)
    before = registry.download_size(tmp_path, WHISPER)
    assert before == sum(x["size"] for x in web.manifest["models"][WHISPER]["files"]) - 500_000 \
        + web.manifest["packs"]["whisper"]["files"][0]["size"]
    j = job()
    j.cancel_event.set()
    with pytest.raises(Cancelled):
        registry.download(tmp_path, WHISPER, j)
    assert part.exists() and registry.installed(tmp_path) == []
    registry.download(tmp_path, WHISPER, job())
    assert ("/" + f["url"].split("/", 3)[3], "bytes=500000-") in web.asked


def test_a_server_that_cannot_resume_starts_over(tmp_path, web):
    web.ranges, web.break_after = False, None
    part = tmp_path / "models" / WHISPER / "model.bin.part"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"w" * 500_000)
    registry.download(tmp_path, WHISPER, job())
    assert (part.parent / "model.bin").stat().st_size == 1_200_000


def test_a_damaged_file_is_thrown_away(tmp_path, web):
    web.files[f"/{WHISPER}/model.bin"] = b"x" * 1_200_000
    with pytest.raises(UserError, match="damaged"):
        registry.download(tmp_path, WHISPER, job())
    assert registry.installed(tmp_path) == [] and not list((tmp_path / "models" / WHISPER).glob("model.bin*"))


def test_a_full_drive_is_noticed_before_downloading(tmp_path, web, monkeypatch):
    monkeypatch.setattr(fetch, "free_space", lambda d: 1000)
    with pytest.raises(UserError, match="Not enough room"):
        registry.download(tmp_path, WHISPER, job())
    assert web.asked == []


def test_libraries_work_at_once_without_a_restart(tmp_path, web):
    assert not registry.runtime_available("faster-whisper")
    registry.download(tmp_path, WHISPER, job())
    assert registry.runtime_available("faster-whisper")
    d = packs.pack_dir(Places.of(tmp_path), "whisper")
    assert (d / "fw_extra.py").exists()  # wheels keep some code in a .data folder
    assert not (d / "torch").exists() and not list(d.rglob("*.lib")) and not list(d.rglob("run.py"))
    assert sys.path[-1] == str(d)  # the app's own libraries come first


def test_crisperwhisper_brings_word_timing(tmp_path, web):
    registry.download(tmp_path, CRISPER, job())
    assert local_files.model_ready(Places.of(tmp_path), TIMING)
    assert registry.download_size(tmp_path, CRISPER) == 0


def test_an_older_version_of_the_libraries_is_replaced(tmp_path, web):
    old = tmp_path / "libraries" / "whisper-old"
    old.mkdir(parents=True)
    (old / MARKER).write_text("ok")
    registry.download(tmp_path, WHISPER, job())
    assert not old.exists() and packs.pack_ready(Places.of(tmp_path), "whisper")


def test_a_running_download_is_listed_and_not_started_twice(app, web, monkeypatch):
    c, release = app(), threading.Event()
    monkeypatch.setattr(registry, "download", lambda *a: release.wait(5))
    first = c.post(f"/api/models/{WHISPER}/download").json()["job_id"]
    listed = {m["id"]: m["job_id"] for m in c.get("/api/local").json()["models"]}
    assert listed[WHISPER] == first and listed[CRISPER] is None
    assert c.post(f"/api/models/{WHISPER}/download").json()["job_id"] == first
    assert c.delete(f"/api/models/{WHISPER}").status_code == 409  # not while it's arriving
    release.set()


# ---------- the licence ----------

def test_noncommercial_models_must_be_accepted_first(app):
    c = app()
    r = c.post(f"/api/models/{CRISPER}/download")
    assert r.status_code == 400 and "non-commercial" in r.json()["detail"]
    assert finish(c, c.post(f"/api/models/{CRISPER}/download?accept=true"))["state"] == "done"
    assert c.cfg().noncommercial_accepted
    assert finish(app().post(f"/api/models/{WHISPER}/download") and c, c.post(f"/api/models/{WHISPER}/download"))


def test_paid_work_never_uses_noncommercial_models(app, tmp_path, web, monkeypatch):
    c = app(noncommercial_accepted=True)
    for mid in (CRISPER, TIMING, WHISPER):
        put_model(tmp_path / "data" / "models" / mid, mid, web.manifest, complete=True)
    monkeypatch.setattr(align, "available", lambda: True)
    assert align.ready(c.state.places)
    assert c.put("/api/config", json={"paid_work": True}).json()["paid_work"] is True
    assert not align.ready(c.state.places)
    with pytest.raises(UserError, match="paid work"):  # the only way to load it
        align.load_aligner(c.state.places, lambda f, m: None)
    assert [m["id"] for m in c.get("/api/models").json()] == [WHISPER]
    with pytest.raises(ValueError, match="paid work"):
        registry.make_transcriber("crisperwhisper", CRISPER, c.state.places)
    assert c.post(f"/api/models/{CRISPER}/download?accept=true").status_code == 400
    assert {m["id"]: m["allowed"] for m in c.get("/api/local").json()["models"]}[CRISPER] is False


# ---------- models someone already has ----------

def test_finds_models_by_content_whatever_the_folders_are_called(app, tmp_path, web):
    c = app()
    hub = tmp_path / "hub" / "models--Systran--faster-whisper-large-v3" / "snapshots" / "abc"
    put_model(hub, WHISPER, web.manifest)
    half = put_model(tmp_path / "hub" / "half", CRISPER, web.manifest)
    (half / "model.bin").write_bytes(b"too short")
    got = c.post("/api/local/find", json={"path": str(tmp_path / "hub")}).json()
    assert [(g["id"], g["path"]) for g in got] == [(WHISPER, str(hub))]
    assert c.post("/api/local/use", json={"models": {WHISPER: str(hub)}}).status_code == 200
    row = next(m for m in c.get("/api/local").json()["models"] if m["id"] == WHISPER)
    assert row["installed"] and row["linked"] == str(hub) and not row["lost"]
    # Only the libraries are left to download, and deleting never touches their copy.
    assert row["download_gb"] * 1e9 == web.manifest["packs"]["whisper"]["files"][0]["size"]
    assert c.delete(f"/api/models/{WHISPER}").status_code == 200
    assert (hub / "model.bin").exists() and registry.installed(c.state.places) == []


def test_a_found_model_that_disappears_is_reported(app, tmp_path, web):
    c = app()
    d = put_model(tmp_path / "usb" / "whisper", WHISPER, web.manifest)
    c.post("/api/local/use", json={"models": {WHISPER: str(d)}})
    (d / "model.bin").unlink()
    row = next(m for m in c.get("/api/local").json()["models"] if m["id"] == WHISPER)
    assert row["lost"] and not row["installed"]
    s = finish(c, c.post(f"/api/models/{WHISPER}/download"))
    assert s["state"] == "failed" and "any more" in s["message"] and not (d / "model.bin").exists()


def test_using_a_found_noncommercial_model_needs_acceptance(app, tmp_path, web):
    c = app()
    d = put_model(tmp_path / "x", CRISPER, web.manifest)
    assert c.post("/api/local/use", json={"models": {CRISPER: str(d)}}).status_code == 400
    assert c.post("/api/local/use", json={"models": {CRISPER: str(d)}, "accept": True}).status_code == 200
    assert c.post("/api/local/use", json={"models": {WHISPER: str(d)}}).status_code == 400  # not what it claims


# ---------- the folder ----------

def test_moving_the_folder_takes_models_and_libraries_along(app, tmp_path, web):
    c = app()
    finish(c, c.post(f"/api/models/{WHISPER}/download"))
    new = tmp_path / "ssd"
    assert finish(c, c.post("/api/local/folder", json={"path": str(new)}))["state"] == "done"
    assert registry.installed(c.state.places) == [WHISPER] and registry.runtime_available("faster-whisper")
    assert (new / "models" / WHISPER / "model.bin").exists()
    assert local_files.ours(tmp_path / "data") == [] and c.cfg().local_dir == new
    assert (tmp_path / "data" / "projects").exists() or (tmp_path / "data" / "config.json").exists()


def test_moving_to_another_drive_copies_then_deletes(app, tmp_path, web, monkeypatch):
    c = app()
    finish(c, c.post(f"/api/models/{WHISPER}/download"))
    monkeypatch.setattr(Path, "rename", lambda *a: (_ for _ in ()).throw(OSError("other drive")))
    assert finish(c, c.post("/api/local/folder", json={"path": str(tmp_path / "ssd")}))["state"] == "done"
    assert registry.installed(c.state.places) == [WHISPER] and local_files.ours(tmp_path / "data") == []


def test_a_move_that_fails_leaves_everything_in_place(app, tmp_path, web, monkeypatch):
    c = app()
    finish(c, c.post(f"/api/models/{WHISPER}/download"))
    monkeypatch.setattr(Path, "rename", lambda *a: (_ for _ in ()).throw(OSError("other drive")))
    monkeypatch.setattr(fetch, "free_space", lambda d: 10)
    s = finish(c, c.post("/api/local/folder", json={"path": str(tmp_path / "ssd")}))
    assert s["state"] == "failed" and "Not enough room" in s["message"]
    assert registry.installed(c.state.places) == [WHISPER] and c.cfg().local_dir is None


def test_leaving_files_behind_keeps_using_them(app, tmp_path, web):
    c = app()
    finish(c, c.post(f"/api/models/{WHISPER}/download"))
    r = c.post("/api/local/folder", json={"path": str(tmp_path / "ssd"), "move": False})
    assert r.json()["job_id"] is None
    assert registry.installed(c.state.places) == [WHISPER] and registry.runtime_available("faster-whisper")
    assert (tmp_path / "data" / "models" / WHISPER / "model.bin").exists()


def test_a_folder_with_other_things_in_it_gets_a_subfolder(tmp_path, monkeypatch, web):
    (tmp_path / "Videos").mkdir()
    (tmp_path / "Videos" / "a.mp4").write_text("x")
    assert local_files.choose_root(str(tmp_path / "Videos")) == tmp_path / "Videos" / "Fillers"
    assert local_files.choose_root(str(tmp_path / "empty")) == tmp_path / "empty"
    monkeypatch.setenv("FILLERS_ROOT", str(tmp_path / "app"))
    with pytest.raises(UserError, match="install folder"):
        local_files.choose_root(str(tmp_path / "app" / "models"))


def test_files_in_use_are_removed_at_the_next_start(app, tmp_path, web):
    c = app()
    finish(c, c.post(f"/api/models/{WHISPER}/download"))
    held = (tmp_path / "data" / "models" / WHISPER / "model.bin").open("rb")
    c.delete(f"/api/models/{WHISPER}")
    assert registry.installed(c.state.places) == [] and c.get("/api/local").json()["restart"]
    held.close()
    again = create_app(config_path=tmp_path / "data" / "config.json")
    assert again.state.textcut.cfg.leftovers == [] and not (tmp_path / "data" / "models" / WHISPER).exists()


def test_deleting_the_last_model_takes_its_libraries(app, tmp_path, web):
    c = app()
    finish(c, c.post(f"/api/models/{CRISPER}/download?accept=true"))
    c.delete(f"/api/models/{CRISPER}")
    assert packs.pack_ready(c.state.places, "verbatim")  # word timing still needs them
    c.delete(f"/api/models/{TIMING}")
    assert not packs.pack_ready(c.state.places, "verbatim") and local_files.ours(tmp_path / "data") == []


def test_uninstalling_deletes_only_what_fillers_made(tmp_path, web):
    mine = put_model(tmp_path / "models" / WHISPER, WHISPER, web.manifest, complete=True)
    (tmp_path / "models" / "someone-elses").mkdir()
    (tmp_path / "projects").mkdir()
    local_files.delete_all(tmp_path)
    assert not mine.exists() and (tmp_path / "models" / "someone-elses").exists() and (tmp_path / "projects").exists()


def test_the_real_list_is_complete():
    import json
    m = json.loads((Path(local_files.__file__).parent / "assets" / "offline.json").read_text(encoding="utf-8"))
    assert set(m["models"]) == {s.id for s in [*registry.CATALOG, registry.TIMING]}
    for kind in (*m["packs"].values(), *m["models"].values()):
        for f in kind["files"]:
            assert f["url"].startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["size"] >= 0
    for p in m["packs"].values():  # Windows allows 260 characters in a path
        assert local_files.MAX_ROOT + len("/libraries/verbatim-12345678/") + p["longest_path"] < 260
