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
    assert {m.id for m in [*registry.CATALOG, registry.TIMING] if m.commercial} == {"faster-whisper-large-v3"}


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
