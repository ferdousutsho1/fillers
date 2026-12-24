from datetime import datetime

import pytest

from test_api import env, flat_loudness, make_project  # noqa: F401  (fixtures)
from textcut.jobs import JobManager
from textcut.models import Transcript, Word
from textcut.transcription import run_transcription

from test_transcribe import FixedTranscriber, wait


def names(v):
    return [x["name"] for x in v["versions"]]


def test_save_edit_and_go_back(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    url = f"/api/projects/{pid}"
    v = client.post(f"{url}/versions", json={"name": "Clean start"}).json()
    first = v["versions"][0]
    assert v["current"] == v["base"] == first["id"]
    assert first["words"] == 5 and first["fillers"] == 2 and first["cuts"] == 0 and first["duration"] == 3.0

    client.post(f"{url}/cut", json={"first_word": 2, "last_word": 2})
    v = client.get(f"{url}/versions").json()
    assert v["current"] is None and v["base"] == first["id"]  # unsaved changes since "Clean start"

    r = client.post(f"{url}/versions/{first['id']}/restore").json()
    assert r["view"]["keep_ranges"] == [[0, 144000]] and r["view"]["can_undo"] is False
    assert "Clean start" in r["kept"]
    v = client.get(f"{url}/versions").json()
    assert v["current"] == first["id"] and len(v["versions"]) == 2

    # The work we left was kept: going back to it brings the cut back, and makes no further copy.
    auto = next(x for x in v["versions"] if x["kind"] == "auto")
    r = client.post(f"{url}/versions/{auto['id']}/restore").json()
    assert len(r["view"]["keep_ranges"]) == 2 and r["kept"] is None
    assert len(client.get(f"{url}/versions").json()["versions"]) == 2


def test_corrections_and_speakers_come_back(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    url = f"/api/projects/{pid}"
    client.post(f"{url}/correct", json={"word_id": 4, "text": "Monica"})
    client.post(f"{url}/speakers", json={"id": "s0", "name": "Joe"})
    vid = client.post(f"{url}/versions", json={}).json()["current"]
    client.post(f"{url}/correct", json={"word_id": 4, "text": "Wrong"})
    r = client.post(f"{url}/versions/{vid}/restore").json()
    assert r["view"]["corrected"] == {"4": "Monica"} and r["view"]["speakers"] == {"s0": "Joe"}


def test_default_names_rename_delete(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    url = f"/api/projects/{pid}/versions"
    client.post(url, json={})
    v = client.post(url, json={"name": "  "}).json()
    assert sorted(names(v)) == ["Version 1", "Version 2"]
    vid = v["current"]
    assert "Final" in names(client.patch(f"{url}/{vid}", json={"name": "Final"}).json())
    assert client.patch(f"{url}/{vid}", json={"name": " "}).status_code == 400
    v = client.delete(f"{url}/{vid}").json()
    assert names(v) == ["Version 1"]
    assert v["current"] is not None and v["base"] is None  # the project itself is untouched


@pytest.mark.parametrize("vid", ["000000000000", "..", "nope", "..%5Cproject"])
def test_unknown_version_is_404(env, tone_wav, vid):
    client, app = env
    pid = make_project(client, app, tone_wav)
    assert client.post(f"/api/projects/{pid}/versions/{vid}/restore").status_code in (404, 405, 422)
    assert client.get(f"/api/projects/{pid}").status_code == 200


def test_cannot_save_before_transcribing(env, tone_wav):
    client, _ = env
    pid = client.post("/api/projects", json={"media_path": str(tone_wav)}).json()["project"]["id"]
    assert client.post(f"/api/projects/{pid}/versions", json={}).status_code == 400
    assert client.get(f"/api/projects/{pid}/versions").json() == {"versions": [], "current": None, "base": None}


def test_a_damaged_version_does_not_hide_the_rest(env, tone_wav):
    client, app = env
    pid = make_project(client, app, tone_wav)
    client.post(f"/api/projects/{pid}/versions", json={"name": "Good"})
    (app.state.textcut.store.dir(pid) / "versions" / "abcdefabcdef.json").write_text("{", encoding="utf-8")
    assert names(client.get(f"/api/projects/{pid}/versions").json()) == ["Good"]


def test_transcribing_again_keeps_both_transcripts(env, tone_wav):
    client, app = env
    S = app.state.textcut
    pid = make_project(client, app, tone_wav)
    client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1})
    words = [Word(id=0, text="Other", start=0.1, end=0.5)]
    jm = JobManager()
    done = []
    s = wait(jm, jm.start("transcribe", run_transcription(
        S.store, pid, FixedTranscriber(words), lock=S.lock(pid), versions=S.versions,
        after_save=lambda: done.append(1))))
    assert s.state == "done", s.message
    assert done == [1]
    v = client.get(f"/api/projects/{pid}/versions").json()
    assert len(v["versions"]) == 2 and v["current"] == v["versions"][0]["id"]
    assert v["versions"][0]["name"].endswith("transcript") and v["versions"][0]["words"] == 1
    old = v["versions"][1]
    assert old["words"] == 5 and old["cuts"] == 1
    r = client.post(f"/api/projects/{pid}/versions/{old['id']}/restore").json()
    assert len(r["project"]["transcript"]["words"]) == 5 and len(r["view"]["keep_ranges"]) == 2
    assert r["kept"] is None  # the new transcript was already saved
