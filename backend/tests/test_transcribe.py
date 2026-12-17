import threading
import time

import httpx
import pytest

from textcut.jobs import JobManager
from textcut.project_store import ProjectStore
from textcut.transcribe.elevenlabs import ElevenLabsTranscriber
from textcut.transcription import run_transcription

CANNED = {
    "language_code": "eng",
    "text": "Hi um there",
    "words": [
        {"text": "Hi", "start": 0.1, "end": 0.4, "type": "word", "speaker_id": "speaker_0"},
        {"text": " ", "start": 0.4, "end": 0.5, "type": "spacing", "speaker_id": "speaker_0"},
        {"text": "(laughs)", "start": 0.5, "end": 0.9, "type": "audio_event", "speaker_id": "speaker_0"},
        {"text": "um", "start": 1.0, "end": 1.2, "type": "word", "speaker_id": "speaker_1"},
        {"text": "there", "start": 1.3, "end": 1.6, "type": "word", "speaker_id": "speaker_1"},
    ],
}


def client_returning(status=200, body=None, exc=None, delay=0.0, seen=None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request)
        if delay:
            time.sleep(delay)
        if exc:
            raise exc
        return httpx.Response(status, json=body if body is not None else CANNED)
    return httpx.Client(transport=httpx.MockTransport(handler))


def wait(jm, jid, timeout=5):
    t = time.time()
    while time.time() - t < timeout:
        s = jm.get(jid)
        if s.state != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_maps_words_events_speakers(tone_wav):
    seen = []
    tx = ElevenLabsTranscriber("k-secret", client=client_returning(seen=seen))
    t = tx.transcribe(tone_wav, "en", lambda p, m: None, threading.Event())
    assert [w.text for w in t.words] == ["Hi", "(laughs)", "um", "there"]
    assert [w.kind for w in t.words] == ["word", "event", "word", "word"]
    assert t.speakers == {"speaker_0": "Speaker 1", "speaker_1": "Speaker 2"}
    assert t.words[2].speaker == "speaker_1"
    req = seen[0]
    assert str(req.url) == "https://api.elevenlabs.io/v1/speech-to-text"
    assert req.headers["xi-api-key"] == "k-secret"
    body = req.read().decode("latin-1")
    for field in ('name="model_id"', "scribe_v3", 'name="diarize"', 'name="tag_audio_events"',
                  'name="language_code"'):
        assert field in body


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "p")


def test_transcription_job_saves_transcript(store, tone_wav):
    p = store.create(tone_wav)
    jm = JobManager()
    tx = ElevenLabsTranscriber("k", client=client_returning())
    jid = jm.start("transcribe", run_transcription(store, p.id, tx))
    s = wait(jm, jid)
    assert s.state == "done", s.message
    p2 = store.load(p.id)
    assert p2.transcript is not None and len(p2.transcript.words) == 4
    assert p2.transcript.engine == "elevenlabs"


def test_transcribe_bad_key_fails_cleanly(store, tone_wav):
    p = store.create(tone_wav)
    jm = JobManager()
    tx = ElevenLabsTranscriber("k-very-secret", client=client_returning(
        status=401, body={"detail": {"status": "invalid_api_key", "message": "Invalid API key: k-very-secret"}}))
    s = wait(jm, jm.start("transcribe", run_transcription(store, p.id, tx)))
    assert s.state == "failed"
    assert "API key" in s.message
    assert "k-very-secret" not in s.message
    assert store.load(p.id).transcript is None


def test_network_error_fails_cleanly(store, tone_wav):
    p = store.create(tone_wav)
    jm = JobManager()
    tx = ElevenLabsTranscriber("k", client=client_returning(exc=httpx.ConnectError("no route")))
    s = wait(jm, jm.start("transcribe", run_transcription(store, p.id, tx)))
    assert s.state == "failed"
    assert "connect" in s.message.lower() or "network" in s.message.lower()


def test_missing_key_fails_cleanly(store, tone_wav):
    p = store.create(tone_wav)
    jm = JobManager()
    s = wait(jm, jm.start("transcribe", run_transcription(store, p.id, ElevenLabsTranscriber(""))))
    assert s.state == "failed" and "API key" in s.message


def test_cancel(store, tone_wav):
    p = store.create(tone_wav)
    jm = JobManager()
    tx = ElevenLabsTranscriber("k", client=client_returning(delay=0.5))
    jid = jm.start("transcribe", run_transcription(store, p.id, tx))
    time.sleep(0.1)
    jm.cancel(jid)
    s = wait(jm, jid)
    assert s.state == "cancelled"
    assert store.load(p.id).transcript is None


# ---- word timings are sharpened by the forced aligner after transcription ----
class ShiftAligner:
    """Places every word 50 ms later than given (a stand-in for the real forced aligner)."""

    def __init__(self, words):
        self.words = words

    def align(self, audio, text):
        from types import SimpleNamespace as NS
        from textcut.align import token
        toks = text.split()
        ws = [w for w in self.words if token(w) in toks]
        return NS(words=[NS(word=token(w), start=w.start + 0.05, end=w.end + 0.05) for w in ws], skipped=[])

    def close(self):
        pass


class FixedTranscriber:
    name = "fake"
    wants_upload_audio = False

    def __init__(self, words):
        self.words = words

    def transcribe(self, audio, language, on_progress, cancel):
        from textcut.models import Transcript
        return Transcript(language="en", engine="fake", model="fake", words=self.words)


def _fake_words():
    from textcut.models import Word
    return [Word(id=0, text="Hi", start=0.1, end=0.4), Word(id=1, text="um", start=1.0, end=1.2),
            Word(id=2, text="there", start=1.3, end=1.6)]


def test_transcription_sharpens_word_timings(store, tone_wav, monkeypatch):
    from textcut import align
    words = _fake_words()
    monkeypatch.setattr(align, "available", lambda: True)
    monkeypatch.setattr(align, "load_aligner", lambda data_dir, on_progress: ShiftAligner(words))
    p = store.create(tone_wav)
    jm = JobManager()
    jid = jm.start("transcribe", run_transcription(store, p.id, FixedTranscriber(words), data_dir=store.root))
    s = wait(jm, jid)
    assert s.state == "done", s.message
    t = store.load(p.id).transcript
    assert t.timing == "aligned"
    assert [(w.start, w.end) for w in t.words] == [(0.15, 0.45), (1.05, 1.25), (1.35, 1.65)]


def test_transcription_still_saves_when_alignment_fails(store, tone_wav, monkeypatch):
    from textcut import align

    def broken(data_dir, on_progress):
        raise RuntimeError("no GPU memory")

    monkeypatch.setattr(align, "available", lambda: True)
    monkeypatch.setattr(align, "load_aligner", broken)
    p = store.create(tone_wav)
    jm = JobManager()
    jid = jm.start("transcribe", run_transcription(store, p.id, FixedTranscriber(_fake_words()),
                                                   data_dir=store.root))
    s = wait(jm, jid)
    assert s.state == "done", s.message
    t = store.load(p.id).transcript
    assert t.timing == "model" and t.words[0].start == 0.1
