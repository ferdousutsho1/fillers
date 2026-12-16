import pytest
from fastapi.testclient import TestClient

from textcut.api import create_app
from textcut.config import AppConfig, save_config
from textcut.transcribe import registry


def test_catalog_ids():
    ids = [m.id for m in registry.CATALOG]
    assert ids == ["crisperwhisper", "faster-whisper-large-v3"]
    cw = registry.spec("crisperwhisper")
    assert cw.keeps_fillers is True and cw.hf_repo == "nyrahealth/faster_CrisperWhisper"
    assert "non-commercial" in cw.notes.lower()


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
        calls["repo"] = repo_id
        (tmp_path / "models" / "crisperwhisper" / "model.bin").write_text("x")
        return str(local_dir)

    monkeypatch.setattr(registry, "_snapshot_download", lambda: fake_snapshot)
    registry.download(tmp_path, "crisperwhisper", lambda f, m: None)
    assert calls["repo"] == "nyrahealth/faster_CrisperWhisper"
    assert registry.installed(tmp_path) == ["crisperwhisper"]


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


def test_unknown_model_rejected(tmp_path):
    with pytest.raises(ValueError):
        registry.make_transcriber("faster-whisper", "nope", tmp_path)


def test_not_installed_model_rejected(tmp_path):
    with pytest.raises(ValueError, match="not downloaded"):
        registry.make_transcriber("faster-whisper", "crisperwhisper", tmp_path)


def test_local_engines_hidden_when_runtime_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "runtime_available", lambda: False)
    cfg = AppConfig(data_dir=tmp_path)
    save_config(cfg, tmp_path / "c.json")
    client = TestClient(create_app(config_path=tmp_path / "c.json"))
    models = client.get("/api/models").json()
    assert {m["id"] for m in models} == {"crisperwhisper", "faster-whisper-large-v3"}
    assert all(m["available"] is False for m in models)
    assert client.post("/api/models/crisperwhisper/download").status_code == 400
