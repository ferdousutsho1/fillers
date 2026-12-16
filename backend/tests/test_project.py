import json
import shutil

import pytest

from textcut import corrections
from textcut.history import History, ProjectState
from textcut.models import Cut, EditState, Transcript, Word
from textcut.project_store import ProjectStore


def tr(text="Monika said hi to monika and Monika Smith left"):
    words = [Word(id=i, text=t, start=i, end=i + 0.5, speaker="s0") for i, t in enumerate(text.split())]
    return Transcript(engine="t", model="t", words=words, speakers={"s0": "Speaker 1"})


# ---------- corrections ----------

def test_correct_word_keeps_timing():
    t = corrections.correct_word(tr(), 0, "Monica")
    assert t.words[0].corrected == "Monica"
    assert (t.words[0].start, t.words[0].end) == (0, 0.5)
    assert t.words[0].text == "Monika"


def test_find_occurrences_case_insensitive_whole_word():
    assert corrections.find_occurrences(tr(), "monika") == [0, 4, 6]


def test_replace_all_counts_and_keeps_timing():
    t, n = corrections.replace_all(tr(), "Monika", "Monica")
    assert n == 3
    assert [t.words[i].display for i in (0, 4, 6)] == ["Monica"] * 3
    assert t.words[4].start == 4


def test_replace_phrase():
    t, n = corrections.replace_all(tr(), "Monika Smith", "Dr Monica Smith")
    assert n == 1
    assert t.words[6].display == "Dr Monica Smith"
    assert t.words[7].corrected == ""


def test_replace_keeps_surrounding_punctuation():
    t = tr("Hi Joe Green Wood, welcome. (Green Wood)")
    t, n = corrections.replace_all(t, "Green Wood", "Greenwood")
    assert n == 2
    assert [w.display for w in t.words] == ["Hi", "Joe", "Greenwood,", "", "welcome.", "(Greenwood)", ""]


def test_replace_matches_corrected_text():
    t = corrections.correct_word(tr(), 1, "told")
    t, n = corrections.replace_all(t, "told", "asked")
    assert n == 1 and t.words[1].display == "asked"


def test_rename_speaker():
    t = corrections.rename_speaker(tr(), "s0", "Joe")
    assert t.speakers["s0"] == "Joe"


# ---------- history ----------

def st(n):
    return ProjectState(edits=EditState(cuts=[Cut(id=str(n), start=n, end=n + 1, origin="text")]),
                        corrected={}, speakers={})


def test_undo_redo_roundtrip():
    h = History()
    h.push(st(0))
    h.push(st(1))
    assert h.undo(st(2)).edits.cuts[0].id == "1"
    assert h.undo(st(1)).edits.cuts[0].id == "0"
    assert h.undo(st(0)) is None
    assert h.redo(st(0)).edits.cuts[0].id == "1"


def test_push_clears_redo():
    h = History()
    h.push(st(0))
    h.undo(st(1))
    h.push(st(5))
    assert h.redo(st(6)) is None


def test_history_depth_capped():
    h = History(max_depth=3)
    for i in range(10):
        h.push(st(i))
    got = []
    cur = st(99)
    while (s := h.undo(cur)) is not None:
        got.append(s.edits.cuts[0].id)
        cur = s
    assert got == ["9", "8", "7"]


# ---------- store ----------

@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


def test_create_and_load(store, tone_wav):
    p = store.create(tone_wav)
    again = store.load(p.id)
    assert again.media.sample_rate == 48000
    assert again.name == "tone"
    assert (store.root / p.id / "cache").is_dir()


def test_save_is_atomic(store, tone_wav, monkeypatch):
    p = store.create(tone_wav)
    good = (store.root / p.id / "project.json").read_text()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr("textcut.project_store.os.replace", boom)
    with pytest.raises(OSError):
        store.save(p.model_copy(update={"name": "changed"}))
    assert (store.root / p.id / "project.json").read_text() == good
    json.loads(good)


def test_recents_newest_first(store, tone_wav, copy_to):
    a = store.create(tone_wav)
    b = store.create(copy_to(tone_wav, "second.wav"))
    ids = [r.id for r in store.recents()]
    assert ids[:2] == [b.id, a.id]


def test_open_project_with_missing_media_flags_relink(store, tone_wav, copy_to):
    src = copy_to(tone_wav, "moving file ü.wav")
    p = store.create(src)
    src.unlink()
    p = store.load(p.id)
    assert store.media_missing(p) is True
    assert [r for r in store.recents() if r.id == p.id][0].media_missing is True


def test_relink_rejects_different_file(store, tone_wav, video_mp4, copy_to):
    src = copy_to(tone_wav, "x.wav")
    p = store.create(src)
    with pytest.raises(ValueError):
        store.relink(p, video_mp4)
    moved = copy_to(tone_wav, "moved.wav")
    p2 = store.relink(p, moved)
    assert p2.media.path == str(moved)
