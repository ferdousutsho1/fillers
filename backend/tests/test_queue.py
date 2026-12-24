"""Several projects transcribing at once: local work waits its turn, uploads run together."""
import threading
import time

import pytest

from test_api import env, make_project  # noqa: F401  (fixture)
from test_transcribe import FixedTranscriber, ShiftAligner, _fake_words, wait
from textcut.jobs import JobManager, Line
from textcut.project_store import ProjectStore
from textcut.transcription import run_transcription


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


class Slow(FixedTranscriber):
    """Records who runs when."""

    def __init__(self, name, log, cloud=False, seconds=0.15):
        super().__init__(_fake_words())
        self.label, self.log, self.wants_upload_audio, self.seconds = name, log, cloud, seconds

    def transcribe(self, audio, language, on_progress, cancel):
        self.log.append(("start", self.label))
        time.sleep(self.seconds)
        self.log.append(("end", self.label))
        return super().transcribe(audio, language, on_progress, cancel)


def most_at_once(log):
    now = top = 0
    for what, _ in log:
        now += 1 if what == "start" else -1
        top = max(top, now)
    return top


def test_local_transcriptions_run_one_by_one_in_order(store, tone_wav):
    jm, gpu, up, log = JobManager(), Line(1), Line(4), []
    ids = []
    for n in "abc":
        p = store.create(tone_wav)
        ids.append(jm.start("transcribe", run_transcription(store, p.id, Slow(n, log), gpu=gpu, uploads=up)))
        time.sleep(0.02)
    assert [wait(jm, j).state for j in ids] == ["done"] * 3
    assert most_at_once(log) == 1
    assert [n for what, n in log if what == "start"] == ["a", "b", "c"]


def test_uploads_run_together_up_to_the_limit(store, tone_wav):
    jm, gpu, up, log = JobManager(), Line(1), Line(2), []
    ids = [jm.start("transcribe", run_transcription(store, store.create(tone_wav).id,
                                                    Slow(n, log, cloud=True, seconds=0.5), gpu=gpu, uploads=up))
           for n in "abc"]
    assert [wait(jm, j).state for j in ids] == ["done"] * 3
    assert most_at_once(log) == 2


def test_a_waiting_job_says_so_and_can_be_cancelled(store, tone_wav):
    jm, gpu, log = JobManager(), Line(1), []
    a = jm.start("transcribe", run_transcription(store, store.create(tone_wav).id, Slow("a", log, seconds=0.8), gpu=gpu))
    time.sleep(0.1)
    p = store.create(tone_wav)
    b = jm.start("transcribe", run_transcription(store, p.id, Slow("b", log), gpu=gpu))
    time.sleep(0.15)
    assert "waiting" in jm.get(b).message.lower()
    jm.cancel(b)
    assert wait(jm, b).state == "cancelled"
    assert wait(jm, a).state == "done"
    assert [n for _, n in log] == ["a", "a"]
    with gpu.turn(None):  # the line is free again
        pass


def test_cancelling_after_a_paid_transcript_arrived_keeps_it(store, tone_wav, monkeypatch):
    from textcut import align
    monkeypatch.setattr(align, "ready", lambda where: True)
    monkeypatch.setattr(align, "load_aligner", lambda d, p: ShiftAligner(_fake_words()))
    jm, gpu, log = JobManager(), Line(1), []
    p = store.create(tone_wav)
    release = threading.Event()

    def hold():
        with gpu.turn(None):
            release.wait(5)
    t = threading.Thread(target=hold)
    t.start()
    j = jm.start("transcribe", run_transcription(store, p.id, Slow("a", log, cloud=True, seconds=0.01),
                                                 where=store.root, gpu=gpu))
    end = time.time() + 5
    while "waiting" not in jm.get(j).message.lower() and time.time() < end:
        time.sleep(0.02)
    jm.cancel(j)
    s = wait(jm, j)
    release.set()
    t.join()
    assert s.state == "done"
    assert store.load(p.id).transcript.timing == "model"


def test_running_jobs_are_listed_with_their_project_and_never_doubled(env, tone_wav, monkeypatch):  # noqa: F811
    client, app = env
    pid = make_project(client, app, tone_wav)
    log = []
    from textcut import align
    from textcut.transcribe import registry
    monkeypatch.setattr(align, "ready", lambda where: False)  # never fetch the real word-timing model
    monkeypatch.setattr(registry, "make_transcriber", lambda e, m, d: Slow("a", log, seconds=0.6))
    r = client.post(f"/api/projects/{pid}/transcribe", json={"engine": "crisperwhisper", "model": "x"})
    assert [(j["id"], j["project"], j["kind"]) for j in client.get("/api/jobs").json()] == \
        [(r.json()["job_id"], pid, "transcribe")]
    again = client.post(f"/api/projects/{pid}/transcribe", json={"engine": "crisperwhisper", "model": "x"})
    assert again.status_code == 409
    wait(app.state.textcut.jobs, r.json()["job_id"])
    assert client.get("/api/jobs").json() == []


def test_pick_files_returns_every_chosen_file(env, monkeypatch):  # noqa: F811
    import textcut.api as api_mod
    client, _ = env
    monkeypatch.setattr(api_mod, "_native_dialog", lambda kind: ("C:/a.wav", "C:/b.mp4") if kind == "files" else None)
    assert client.post("/api/pick-files").json() == {"paths": ["C:/a.wav", "C:/b.mp4"]}
    monkeypatch.setattr(api_mod, "_native_dialog", lambda kind: None)
    assert client.post("/api/pick-files").json() == {"paths": []}
