import io
from pathlib import Path

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from textcut.api import create_app
from textcut.config import AppConfig, save_config
from textcut.models import Transcript, Word


@pytest.fixture(autouse=True)
def flat_loudness(monkeypatch):
    """The tone fixture's two beating sines make its loudness swing every few ms; API tests check exact
    cut positions, so they get an evenly quiet recording (quiet edges are tested in test_edits)."""
    import numpy as np
    from textcut import quiet
    monkeypatch.setattr(quiet, "load_envelope", lambda wav, cache: np.full(4000, -80.0, dtype=np.float32))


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


def test_remove_fillers_keeps_pause_after(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    sr = app.state.textcut.store.load(pid).media.sample_rate
    v = client.post(f"/api/projects/{pid}/fillers/remove", json={"categories": ["um"]}).json()
    assert [(c["start"], c["end"]) for c in v["edits"]["cuts"]] == [(round(0.7 * sr), round(0.9 * sr))]


def test_single_filler_cut_keeps_pause_after(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    sr = app.state.textcut.store.load(pid).media.sample_rate
    v = client.post(f"/api/projects/{pid}/cut", json={"first_word": 3, "last_word": 3, "origin": "filler"}).json()
    assert [(c["start"], c["end"]) for c in v["edits"]["cuts"]] == [(round(1.9 * sr), round(2.1 * sr))]


def _sr(app, pid):
    return app.state.textcut.store.load(pid).media.sample_rate


def test_view_has_segments_and_unmuted_keep_ranges(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    sr = _sr(app, pid)
    v = client.post(f"/api/projects/{pid}/fillers/remove", json={"categories": ["um"], "style": "silence"}).json()
    a, b = round(0.7 * sr), round(0.9 * sr)
    assert [a, b, 1, 0, 0] in v["segments"]
    assert all(not (s < b and e > a) for s, e in v["keep_ranges"])
    assert sum(s[1] - s[0] for s in v["segments"]) == 3 * sr


def test_cut_style_sets_region_and_undoes(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    sr = _sr(app, pid)
    v = client.post(f"/api/projects/{pid}/cut", json={"first_word": 2, "last_word": 2}).json()
    c = v["edits"]["cuts"][0]
    v = client.post(f"/api/projects/{pid}/cut-style",
                    json={"start": c["start"], "end": c["end"], "style": "crossfade", "ms": 30}).json()
    assert v["edits"]["cuts"][0]["style"] == "crossfade" and v["edits"]["cuts"][0]["style_ms"] == 30
    assert [s[4] for s in v["segments"]][0] == round(0.03 * sr)
    v = client.post(f"/api/projects/{pid}/undo").json()
    assert v["edits"]["cuts"][0]["style"] == "plain"


def test_cut_style_uses_config_default_length(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    c = client.post(f"/api/projects/{pid}/cut", json={"first_word": 2, "last_word": 2}).json()["edits"]["cuts"][0]
    v = client.post(f"/api/projects/{pid}/cut-style",
                    json={"start": c["start"], "end": c["end"], "style": "gap"}).json()
    assert v["edits"]["cuts"][0]["style_ms"] == 250


def test_cut_style_without_cut_is_400(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.post(f"/api/projects/{pid}/cut-style", json={"start": 0, "end": 10, "style": "silence"})
    assert r.status_code == 400


def test_cut_range_cuts_exact_samples(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    sr = _sr(app, pid)
    a, b = round(0.65 * sr), round(1.0 * sr)  # covers "um" (0.7-0.9) fully, nothing else
    v = client.post(f"/api/projects/{pid}/cut-range", json={"start": a, "end": b}).json()
    c = v["edits"]["cuts"][0]
    assert (c["start"], c["end"], c["origin"], c["word_ids"]) == (a, b, "range", [1])
    assert client.post(f"/api/projects/{pid}/cut-range", json={"start": 5, "end": 5}).status_code == 400


def test_remove_fillers_with_style(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    v = client.post(f"/api/projects/{pid}/fillers/remove",
                    json={"categories": ["um", "uh"], "style": "crossfade", "ms": 15}).json()
    assert {(c["style"], c["style_ms"]) for c in v["edits"]["cuts"]} == {("crossfade", 15)}
    assert all(c["style_rev"] > 0 for c in v["edits"]["cuts"])


def test_peaks_edited_endpoint(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.get(f"/api/projects/{pid}/peaks-edited", params={"out_start": 0, "out_end": 48000, "buckets": 10})
    assert r.status_code == 200 and len(r.json()) == 10


def test_export_follows_plan_with_silence(env, tone_wav, tmp_path):
    client, app = env
    pid = make_project(client, app, tone_wav)
    client.post(f"/api/projects/{pid}/fillers/remove", json={"categories": ["um"], "style": "silence"})
    r = client.post(f"/api/projects/{pid}/export", json={"wav": True, "srt": True, "out_dir": str(tmp_path)}).json()
    assert abs(r["duration"] - 3.0) < 1e-6  # silence keeps the length
    srt_text = next(Path(f) for f in r["files"] if f.endswith(".srt")).read_text(encoding="utf-8")
    assert "um" not in srt_text.split() and "hello" in srt_text
    data, sr = sf.read(next(f for f in r["files"] if f.endswith(".wav")), always_2d=True)
    assert len(data) == 3 * sr
    assert abs(data[round(0.75 * sr):round(0.85 * sr)]).max() == 0


def _wait_job(client, jid, timeout=10):
    import time
    t = time.time()
    while time.time() - t < timeout:
        s = client.get(f"/api/jobs/{jid}").json()
        if s["state"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("job timed out")


def test_retime_sharpens_words_and_moves_word_cuts(env, tone_wav, monkeypatch):
    from types import SimpleNamespace as NS
    from textcut import align
    client, app = env
    pid = make_project(client, app, tone_wav)
    old = app.state.textcut.store.load(pid).transcript.words

    class Shift:
        def align(self, audio, text):
            return NS(words=[NS(word=align.token(w), start=w.start + 0.05, end=w.end + 0.05) for w in old],
                      skipped=[])

        def close(self):
            pass

    monkeypatch.setattr(align, "ready", lambda where: True)
    monkeypatch.setattr(align, "load_aligner", lambda data_dir, on_progress: Shift())
    r = client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1, "origin": "filler"})
    assert r.status_code == 200, r.text
    before = client.get(f"/api/projects/{pid}").json()
    assert before["project"]["transcript"]["timing"] == "model" and before["can_sharpen"] is True

    r = client.post(f"/api/projects/{pid}/retime")
    assert r.status_code == 200, r.text
    s = _wait_job(client, r.json()["job_id"])
    assert s["state"] == "done", s["message"]
    body = client.get(f"/api/projects/{pid}").json()
    t = body["project"]["transcript"]
    assert t["timing"] == "aligned"
    assert t["words"][2]["start"] == pytest.approx(1.25)
    cut = body["view"]["edits"]["cuts"][0]
    assert cut["start"] == round(0.75 * 48000) and cut["end"] == round(0.95 * 48000)
    assert body["view"]["can_undo"] is False
    assert body["can_sharpen"] is False


def test_filler_cut_short_of_its_word_end_still_counts_as_removed(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    view = client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1, "origin": "filler"}).json()
    c = view["edits"]["cuts"][0]
    # the cut ends 20 ms before the "um" is timed to end (as a quiet edge may)
    r = client.post(f"/api/projects/{pid}/trim", json={"cut_id": c["id"], "start": c["start"], "end": round(0.88 * 48000)})
    assert r.status_code == 200, r.text
    fl = client.get(f"/api/projects/{pid}/fillers").json()
    assert all(m["first"] != 1 for m in fl["um"]["matches"])
    r = client.post(f"/api/projects/{pid}/export", json={"wav": False, "fcpxml": False, "srt": False, "txt": True})
    assert r.status_code == 200, r.text
    txt = Path(r.json()["files"][0]).read_text(encoding="utf-8")
    assert "um" not in txt.split()


def test_expose_is_one_undo_step_and_stays_inside_the_recording(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    c = client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1}).json()["edits"]["cuts"][0]
    v = client.post(f"/api/projects/{pid}/expose", json={"start": c["start"], "end": c["start"] + 1000}).json()
    assert [(k["start"], k["end"]) for k in v["edits"]["cuts"]] == [(c["start"] + 1000, c["end"])]
    v = client.post(f"/api/projects/{pid}/undo").json()
    assert [(k["start"], k["end"]) for k in v["edits"]["cuts"]] == [(c["start"], c["end"])]
    v = client.post(f"/api/projects/{pid}/expose", json={"start": -50, "end": 10**12}).json()
    assert v["edits"]["cuts"] == []


def test_cutting_neighbouring_words_one_at_a_time_leaves_nothing_between(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    for i in (1, 2):
        v = client.post(f"/api/projects/{pid}/cut", json={"first_word": i, "last_word": i}).json()
    cuts = sorted((c["start"], c["end"]) for c in v["edits"]["cuts"])
    assert len(cuts) == 2 and cuts[0][1] >= cuts[1][0]
