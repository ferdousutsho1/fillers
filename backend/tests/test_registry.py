import pytest
from fastapi.testclient import TestClient

from textcut.api import create_app
from textcut.config import AppConfig, save_config
from textcut.transcribe import registry


def test_catalog_ids():
    ids = [m.id for m in registry.CATALOG]
    assert ids == ["crisperwhisper", "crisperwhisper-medium", "faster-whisper-large-v3"]
    cw = registry.spec("crisperwhisper")
    assert cw.keeps_fillers is True and cw.hf_repo == "nyralabs/CrisperWhisper2.0_large"
    assert cw.engine == "crisperwhisper"
    assert registry.spec("crisperwhisper-medium").hf_repo == "nyralabs/CrisperWhisper2.0_medium"
    assert registry.spec("faster-whisper-large-v3").engine == "faster-whisper"
    assert "non-commercial" in cw.notes.lower()


def test_runtime_checked_per_engine(monkeypatch):
    present = {"faster_whisper", "huggingface_hub"}
    monkeypatch.setattr(registry, "_has", lambda name: name in present)
    assert registry.runtime_available("faster-whisper") is True
    assert registry.runtime_available("crisperwhisper") is False
    present.add("crisperwhisper")
    assert registry.runtime_available("crisperwhisper") is False  # still needs torch
    present.add("torch")
    assert registry.runtime_available("crisperwhisper") is True


def test_installed_reflects_folders(tmp_path):
    assert registry.installed(tmp_path) == []
    d = registry.model_dir(tmp_path, "crisperwhisper")
    d.mkdir(parents=True)
    assert registry.installed(tmp_path) == []  # incomplete download doesn't count
    (d / registry.COMPLETE_MARKER).write_text("ok")
    assert registry.installed(tmp_path) == ["crisperwhisper"]


def test_delete_removes_folder(tmp_path):
    d = registry.model_dir(tmp_path, "crisperwhisper")
    d.mkdir(parents=True)
    (d / registry.COMPLETE_MARKER).write_text("ok")
    registry.delete(tmp_path, "crisperwhisper")
    assert not d.exists()


def test_download_marks_complete(tmp_path, monkeypatch):
    calls = {}

    def fake_snapshot(repo_id, local_dir, **kw):
        calls.setdefault("repos", []).append(repo_id)
        (tmp_path / "models" / "crisperwhisper" / "model.bin").write_text("x")
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: fake_snapshot)
    registry.download(tmp_path, "crisperwhisper", lambda f, m: None)
    assert calls["repos"][0] == "nyralabs/CrisperWhisper2.0_large"
    assert registry.installed(tmp_path) == ["crisperwhisper"]


def test_crisper_download_is_model_only(tmp_path, monkeypatch):
    got = []

    def fake_snapshot(repo_id, local_dir, **kw):
        got.append((repo_id, local_dir))
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: fake_snapshot)
    registry.download(tmp_path, "crisperwhisper-medium", lambda f, m: None)
    d = registry.model_dir(tmp_path, "crisperwhisper-medium")
    assert got == [("nyralabs/CrisperWhisper2.0_medium", str(d))]


def test_download_reports_growing_progress(tmp_path, monkeypatch):
    import time
    d = tmp_path / "models" / "crisperwhisper"

    def slow_snapshot(repo_id, local_dir, **kw):
        for i in range(3):
            (d / f"part{i}.bin").write_bytes(b"x" * 1_000_000)
            time.sleep(0.5)
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: slow_snapshot)
    monkeypatch.setattr(registry, "POLL_SECONDS", 0.2)
    seen = []
    registry.download(tmp_path, "crisperwhisper", lambda f, m: seen.append(f))
    mids = [f for f in seen if 0.05 < f < 1.0]
    assert len(mids) >= 2 and mids == sorted(mids)


def test_download_progress_comes_from_library_bytes(tmp_path, monkeypatch):
    """Xet writes the file out of order, so progress must come from huggingface_hub's own byte count."""
    import time

    def snapshot(repo_id, local_dir, tqdm_class=None, **kw):
        # Mirrors snapshot_download: a file-count bar plus a byte bar fed by every file.
        files = tqdm_class(total=2, desc="Fetching 2 files")
        bar = tqdm_class(total=0, initial=0, unit="B", unit_scale=True, desc="Reconstructing")
        bar.total = 3_000_000_000
        for _ in range(3):
            bar.update(1_000_000_000)
            time.sleep(0.4)
        files.close()
        bar.close()
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: snapshot)
    monkeypatch.setattr(registry, "POLL_SECONDS", 0.1)
    seen = []
    registry.download(tmp_path, "crisperwhisper", lambda f, m: seen.append((f, m)))
    msgs = [m for _, m in seen]
    assert any("1.0 of 3.0 GB" in m for m in msgs)
    assert any("2.0 of 3.0 GB" in m for m in msgs)
    mids = [f for f, _ in seen if 0.05 < f < 1.0]
    assert mids == sorted(mids) and mids[-1] > 0.6


def test_download_progress_follows_received_bytes(tmp_path, monkeypatch):
    """Xet flushes to disk in big late bursts; bytes received show the real progress meanwhile."""
    import time

    def snapshot(repo_id, local_dir, tqdm_class=None, **kw):
        transfer = tqdm_class(total=0, initial=0, unit="B", unit_scale=True, desc="Downloading bytes")
        written = tqdm_class(total=0, initial=0, unit="B", unit_scale=True, desc="Reconstructing (incomplete total...)")
        written.total = 1_500_000_000
        for _ in range(2):
            transfer.total = transfer.n + 600_000_000
            transfer.update(500_000_000)  # arrives over the network, nothing written yet
            time.sleep(0.4)
        written.update(1_500_000_000)
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: snapshot)
    monkeypatch.setattr(registry, "POLL_SECONDS", 0.1)
    seen = []
    registry.download(tmp_path, "crisperwhisper-medium", lambda f, m: seen.append(m))
    assert any("0.5 of 1.5 GB" in m for m in seen)
    assert any("1.0 of 1.5 GB" in m for m in seen)


def test_running_download_is_listed_and_reused(tmp_path, monkeypatch):
    import threading
    release = threading.Event()

    def snapshot(repo_id, local_dir, **kw):
        release.wait(5)
        return str(local_dir)

    monkeypatch.setattr(registry, "runtime_available", lambda engine: True)
    monkeypatch.setattr(registry, "_snapshot_download", lambda: snapshot)
    cfg = AppConfig(data_dir=tmp_path)
    save_config(cfg, tmp_path / "c.json")
    client = TestClient(create_app(config_path=tmp_path / "c.json"), base_url="http://127.0.0.1",
                        headers={"X-TextCut": "1"})
    first = client.post("/api/models/crisperwhisper/download").json()["job_id"]
    listed = {m["id"]: m.get("job_id") for m in client.get("/api/models").json()}
    assert listed["crisperwhisper"] == first and listed["crisperwhisper-medium"] is None
    # A page opened later gets the same download instead of an error or a second copy.
    assert client.post("/api/models/crisperwhisper/download").json()["job_id"] == first
    release.set()


def test_unknown_model_rejected(tmp_path):
    with pytest.raises(ValueError):
        registry.make_transcriber("faster-whisper", "nope", tmp_path)


def test_not_installed_model_rejected(tmp_path):
    with pytest.raises(ValueError, match="not downloaded"):
        registry.make_transcriber("crisperwhisper", "crisperwhisper", tmp_path)


def test_crisper_words_mapped(tmp_path):
    from types import SimpleNamespace as NS
    from textcut.transcribe.local_crisper import words_from_result
    res = NS(words=[NS(word="[um]", start=0.1, end=0.4, kind="filler"),
                    NS(word="so", start=0.5, end=0.7, kind="word"),
                    NS(word="[laughter]", start=0.8, end=1.5, kind="sound"),
                    NS(word="th-", start=1.6, end=1.7, kind="cutoff"),
                    NS(word=" ", start=1.7, end=1.8, kind="word")])
    ws = words_from_result(res)
    assert [w.text for w in ws] == ["um", "so", "(laughter)", "th-"]
    assert [w.kind for w in ws] == ["word", "word", "event", "word"]


def test_crisper_fillers_lowercased_and_split():
    from types import SimpleNamespace as NS
    from textcut.transcribe.local_crisper import words_from_result
    res = NS(words=[NS(word="[UM]", start=0.1, end=0.4, kind=None),
                    NS(word="[UH]", start=0.5, end=0.7, kind=None),
                    NS(word="[breath]", start=0.8, end=1.0, kind=None)])
    ws = words_from_result(res)
    assert [(w.text, w.kind) for w in ws] == [("um", "word"), ("uh", "word"), ("(breath)", "event")]


def test_crisper_tags_with_punctuation():
    from types import SimpleNamespace as NS
    from textcut.transcribe.local_crisper import words_from_result
    res = NS(words=[NS(word="[laughter].", start=0.1, end=0.4, kind=None),
                    NS(word="[UM],", start=0.5, end=0.7, kind=None)])
    ws = words_from_result(res)
    assert [(w.text, w.kind) for w in ws] == [("(laughter)", "event"), ("um,", "word")]


def test_local_engines_hidden_when_runtime_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "runtime_available", lambda engine: False)
    cfg = AppConfig(data_dir=tmp_path)
    save_config(cfg, tmp_path / "c.json")
    client = TestClient(create_app(config_path=tmp_path / "c.json"), base_url="http://127.0.0.1",
                        headers={"X-TextCut": "1"})
    models = client.get("/api/models").json()
    assert {m["id"] for m in models} == {"crisperwhisper", "crisperwhisper-medium", "faster-whisper-large-v3"}
    assert all(m["available"] is False for m in models)
    assert client.post("/api/models/crisperwhisper/download").status_code == 400
