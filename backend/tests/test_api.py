import io
from pathlib import Path

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from textcut.api import create_app
from textcut.config import AppConfig, save_config
from textcut.models import Transcript, Word


@pytest.fixture
def env(tmp_path, tone_wav):
    cfg = AppConfig(data_dir=tmp_path / "data", elevenlabs_api_key="k-secret-123")
    cfg_path = tmp_path / "data" / "config.json"
    save_config(cfg, cfg_path)
    app = create_app(config_path=cfg_path)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"X-TextCut": "1"})
    return client, app


def make_project(client, app, path):
    r = client.post("/api/projects", json={"media_path": str(path)})
    assert r.status_code == 200, r.text
    pid = r.json()["project"]["id"]
    # Attach a transcript directly (transcription itself is tested elsewhere)
    store = app.state.textcut.store
    p = store.load(pid)
    words = [Word(id=0, text="So", start=0.1, end=0.4, speaker="s0"),
             Word(id=1, text="um", start=0.7, end=0.9, speaker="s0"),
             Word(id=2, text="hello", start=1.2, end=1.6, speaker="s0"),
             Word(id=3, text="uh", start=1.9, end=2.1, speaker="s0"),
             Word(id=4, text="Monika", start=2.3, end=2.8, speaker="s0")]
    store.save(p.model_copy(update={"transcript": Transcript(engine="t", model="t", words=words,
                                                             speakers={"s0": "Speaker 1"})}))
    return pid


def test_config_never_returns_key(env):
    client, _ = env
    body = client.get("/api/config").json()
    assert body["has_api_key"] is True
    assert "k-secret-123" not in client.get("/api/config").text
    assert body["precise_fcpxml_supported"] is False


def test_put_config_sets_key_and_padding(env):
    client, _ = env
    r = client.put("/api/config", json={"elevenlabs_api_key": "new", "padding_ms": 40})
    assert r.status_code == 200
    assert client.get("/api/config").json()["padding_ms"] == 40


def test_create_project_and_get(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    body = client.get(f"/api/projects/{pid}").json()
    assert body["project"]["media"]["sample_rate"] == 48000
    assert body["view"]["keep_ranges"] == [[0, 144000]]
    assert body["media_missing"] is False
    assert [r["id"] for r in client.get("/api/projects").json()] == [pid]


def test_create_project_bad_path(env, tmp_path):
    client, _ = env
    r = client.post("/api/projects", json={"media_path": str(tmp_path / "nope.wav")})
    assert r.status_code == 400
    assert "not found" in r.json()["detail"].lower()


def test_cut_then_undo_returns_ranges(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    v = client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1}).json()
    assert len(v["keep_ranges"]) == 2 and v["can_undo"] is True
    v = client.post(f"/api/projects/{pid}/undo").json()
    assert v["keep_ranges"] == [[0, 144000]] and v["can_redo"] is True
    v = client.post(f"/api/projects/{pid}/redo").json()
    assert len(v["keep_ranges"]) == 2


def test_restore_and_trim(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    v = client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1}).json()
    c = v["edits"]["cuts"][0]
    v = client.post(f"/api/projects/{pid}/trim", json={"cut_id": c["id"], "start": c["start"] - 10,
                                                       "end": c["end"] + 10}).json()
    assert v["edits"]["cuts"][0]["start"] == c["start"] - 10
    v = client.post(f"/api/projects/{pid}/restore", json={"start": c["start"], "end": c["start"] + 1}).json()
    assert v["edits"]["cuts"] == []


def test_fillers_list_and_remove_one_history_step(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    f = client.get(f"/api/projects/{pid}/fillers").json()
    assert len(f["um"]["matches"]) == 1 and f["um"]["default_on"] is True
    assert len(f["so"]["matches"]) == 1 and f["so"]["default_on"] is False
    v = client.post(f"/api/projects/{pid}/fillers/remove", json={"categories": ["um", "uh"]}).json()
    assert len(v["edits"]["cuts"]) == 2
    f = client.get(f"/api/projects/{pid}/fillers").json()
    assert f["um"]["matches"] == [] and f["uh"]["matches"] == []
    v = client.post(f"/api/projects/{pid}/undo").json()
    assert v["edits"]["cuts"] == []


def test_correct_and_replace_all(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.post(f"/api/projects/{pid}/correct", json={"word_id": 4, "text": "Monica"}).json()
    assert r["corrected"] == {"4": "Monica"}
    assert r["other_occurrences"] == 0
    r = client.post(f"/api/projects/{pid}/replace-all", json={"find": "hello", "replace": "hi"}).json()
    assert r["count"] == 1 and r["view"]["corrected"]["2"] == "hi"
    v = client.post(f"/api/projects/{pid}/speakers", json={"id": "s0", "name": "Joe"}).json()
    assert v["speakers"] == {"s0": "Joe"}


def test_case_only_correction_offers_replace_all(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    p = app.state.textcut.store.load(pid)
    words = list(p.transcript.words)
    words[2] = words[2].model_copy(update={"text": "monika"})
    words[0] = words[0].model_copy(update={"text": "monika"})
    app.state.textcut.store.save(p.model_copy(update={"transcript": p.transcript.model_copy(update={"words": words})}))
    r = client.post(f"/api/projects/{pid}/correct", json={"word_id": 0, "text": "Monika"}).json()
    assert r["other_occurrences"] == 1  # word 2 ("monika"); word 4 already reads "Monika"


def test_audio_chunk_and_cap(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.get(f"/api/projects/{pid}/audio", params={"start": 0, "end": 48000})
    assert r.headers["content-type"] == "audio/wav"
    data, sr = sf.read(io.BytesIO(r.content))
    assert len(data) == 48000
    r = client.get(f"/api/projects/{pid}/audio", params={"start": 0, "end": 48000 * 31})
    assert r.status_code == 400


def test_peaks(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    p = client.get(f"/api/projects/{pid}/peaks", params={"start": 0, "end": 144000, "buckets": 50}).json()
    assert len(p) == 50


def test_export_all(env, tone_wav, tmp_path):
    client, app = env
    pid = make_project(client, app, tone_wav)
    client.post(f"/api/projects/{pid}/fillers/remove", json={"categories": ["um", "uh"]})
    out = tmp_path / "exports"
    r = client.post(f"/api/projects/{pid}/export", json={"wav": True, "fcpxml": True, "srt": True, "txt": True,
                                                         "out_dir": str(out)})
    assert r.status_code == 200, r.text
    files = [Path(f) for f in r.json()["files"]]
    assert {f.suffix for f in files} == {".wav", ".fcpxml", ".srt", ".txt"}
    assert all(f.exists() for f in files)
    assert tone_wav.exists() and sf.info(str(tone_wav)).frames == 144000  # source untouched


def test_export_precise_rejected_when_unsupported(env, tone_wav, tmp_path):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.post(f"/api/projects/{pid}/export", json={"fcpxml": True, "fcpxml_mode": "precise",
                                                         "out_dir": str(tmp_path)})
    assert r.status_code == 400


def test_rejects_foreign_host(env):
    _, app = env
    evil = TestClient(app, base_url="http://attacker.example")
    assert evil.get("/api/config").status_code == 400


def test_changes_require_textcut_header(env):
    _, app = env
    bare = TestClient(app, base_url="http://127.0.0.1")
    r = bare.put("/api/config", json={"padding_ms": 50})
    assert r.status_code == 403
    assert bare.get("/api/config").json()["padding_ms"] == 30  # unchanged; reads still work
    ok = bare.put("/api/config", json={"padding_ms": 50}, headers={"X-TextCut": "1"})
    assert ok.status_code == 200


def test_binds_localhost_only():
    from textcut import main
    assert main.HOST == "127.0.0.1"


def test_locate_finds_dropped_file_near_recent_projects(env, tmp_path, tone_wav, monkeypatch):
    import shutil
    from textcut import locate
    monkeypatch.setattr(locate, "local_drives", lambda: [])
    client, app = env
    folder = tmp_path / "shoot"
    folder.mkdir()
    first = shutil.copy(tone_wav, folder / "first.wav")
    make_project(client, app, first)
    dropped = Path(shutil.copy(tone_wav, folder / "second take.wav"))
    st = dropped.stat()
    r = client.post("/api/locate", json={"name": "second take.wav", "size": st.st_size,
                                         "modified_ms": st.st_mtime * 1000})
    assert r.status_code == 200 and Path(r.json()["path"]) == dropped
    r = client.post("/api/locate", json={"name": "second take.wav", "size": 1, "modified_ms": 0})
    assert r.json()["path"] is None


def test_import_copies_dropped_file_and_opens_it(env, tone_wav):
    client, app = env
    data = tone_wav.read_bytes()
    r = client.post("/api/import", params={"name": r"..\evil/Take 1.wav"}, content=data)
    assert r.status_code == 200, r.text
    p = r.json()["project"]
    saved = Path(p["media"]["path"])
    assert saved.name == "Take 1.wav" and saved.read_bytes() == data
    assert saved.parent == app.state.textcut.cfg.data_dir / "imported"
    # A second import of the same name doesn't overwrite the first copy.
    r2 = client.post("/api/import", params={"name": "Take 1.wav"}, content=data)
    assert Path(r2.json()["project"]["media"]["path"]) != saved


def test_import_rejects_non_media(env):
    client, _ = env
    r = client.post("/api/import", params={"name": "notes.wav"}, content=b"not audio")
    assert r.status_code == 400
    assert not list((client.app.state.textcut.cfg.data_dir / "imported").glob("notes*"))
