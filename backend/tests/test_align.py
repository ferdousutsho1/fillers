"""Word re-timing with a forced aligner, tested with a fake aligner (the real model is 1.2 GB)."""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from textcut import align, edits
from textcut.models import Cut, EditState, Word

SR16 = 16000


def ramp(seconds: float) -> np.ndarray:
    """Audio whose every sample holds its own time, so a fake aligner can tell where its slice starts."""
    return (np.arange(int(seconds * SR16)) / SR16).astype(np.float64)


class FakeAligner:
    """Returns `truth` times (absolute seconds, by token) relative to the slice it is given."""

    def __init__(self, truth: dict[str, tuple[float, float]], fail_on: str | None = None, drop: str | None = None):
        self.truth, self.fail_on, self.drop, self.calls = truth, fail_on, drop, []

    def align(self, audio, text):
        self.calls.append(text)
        if self.fail_on and self.fail_on in text.split():
            raise RuntimeError("no path")
        t0 = float(audio[0])
        out = [NS(word=tok, start=self.truth[tok][0] - t0, end=self.truth[tok][1] - t0)
               for tok in text.split() if tok != self.drop]
        return NS(words=out, skipped=[])


def w(i, text, s, e, kind="word"):
    return Word(id=i, text=text, start=s, end=e, kind=kind)


def test_tokens_bracket_fillers_and_events():
    assert align.token(w(0, "um,", 0, 1)) == "[um]"
    assert align.token(w(0, "Uh.", 0, 1)) == "[uh]"
    assert align.token(w(0, "(laughter)", 0, 1, kind="event")) == "[laughter]"
    assert align.token(w(0, "Hello,", 0, 1)) == "Hello,"
    assert align.token(w(0, "New York", 0, 1)) == "NewYork"


def test_supports_english_only():
    assert align.supports("en") and align.supports("en-US")
    assert not align.supports("de")


def test_chunks_cover_audio_and_split_at_the_biggest_pause():
    # a word every second, with long pauses after words 30 and 75
    words, t = [], 0.0
    for i in range(110):
        words.append(w(i, f"w{i}", t, t + 0.6))
        t += 3.0 if i in (30, 75) else 1.0
    total = t + 1.0
    spans = align.chunk_spans(words, total)
    assert spans[0][2] == 0.0 and spans[-1][3] == total
    for (a, b, s0, s1), (c, d, t0, t1) in zip(spans, spans[1:]):
        assert c == b + 1 and s1 == t0  # contiguous words and audio
    assert [i for s in spans for i in range(s[0], s[1] + 1)] == list(range(110))
    # the first split is in the middle of the long pause after word 30
    first_end = spans[0][3]
    assert words[30].end < first_end < words[31].start
    assert abs(first_end - (words[30].end + words[31].start) / 2) < 1e-9
    assert all(s1 - s0 <= align.MAX_CHUNK_S for _, _, s0, s1 in spans)


def test_align_words_takes_aligner_times():
    words = [w(0, "Get", 0.30, 0.40), w(1, "started", 1.0, 1.36), w(2, "um", 2.9, 3.2), w(3, "Well,", 3.9, 4.1)]
    truth = {"Get": (0.05, 0.53), "started": (0.53, 1.41), "[um]": (2.88, 3.45), "Well,": (3.88, 4.03)}
    out, ok = align.align_words(words, ramp(5.0), FakeAligner(truth))
    assert ok == 1
    assert [(x.id, x.text, x.kind) for x in out] == [(x.id, x.text, x.kind) for x in words]
    got = [(round(x.start, 3), round(x.end, 3)) for x in out]
    assert got == [(0.05, 0.53), (0.53, 1.41), (2.88, 3.45), (3.88, 4.03)]


def test_align_words_long_audio_uses_chunks_with_offsets():
    words, truth, t = [], {}, 0.0
    for i in range(80):
        words.append(w(i, f"w{i}", t, t + 0.5))
        truth[f"w{i}"] = (t + 0.07, t + 0.55)
        t += 4.0 if i % 20 == 19 else 1.0
    fake = FakeAligner(truth)
    out, ok = align.align_words(words, ramp(t + 1), fake)
    assert len(fake.calls) > 1 and ok == len(fake.calls)
    for x in out:
        assert (x.start, x.end) == pytest.approx(truth[x.text], abs=2e-4)


def test_failed_chunk_keeps_the_old_times():
    words, truth, t = [], {}, 0.0
    for i in range(80):
        words.append(w(i, f"w{i}", t, t + 0.5))
        truth[f"w{i}"] = (t + 0.07, t + 0.55)
        t += 4.0 if i % 20 == 19 else 1.0
    out, ok = align.align_words(words, ramp(t + 1), FakeAligner(truth, fail_on="w5"))
    assert (out[5].start, out[5].end) == (words[5].start, words[5].end)
    assert out[70].start == pytest.approx(truth["w70"][0], abs=2e-4)
    assert ok >= 1


def test_word_the_aligner_skipped_keeps_its_time_inside_its_neighbours():
    words = [w(0, "a", 0.0, 0.4), w(1, "b", 0.5, 0.9), w(2, "c", 1.0, 1.4)]
    truth = {"a": (0.0, 0.6), "b": (0, 0), "c": (0.8, 1.4)}
    out, _ = align.align_words(words, ramp(2.0), FakeAligner(truth, drop="b"))
    assert out[0].end == pytest.approx(0.6, abs=2e-4)
    assert 0.6 - 1e-6 <= out[1].start <= out[1].end <= 0.8 + 1e-6


def test_retime_cuts_moves_word_cuts_to_the_new_times():
    sr, total = 48000, 48000 * 10
    old = [w(0, "A", 0.0, 0.5), w(1, "um", 0.8, 1.1), w(2, "B", 1.6, 2.0), w(3, "uh", 2.5, 2.7), w(4, "C", 3.0, 3.5)]
    new = [w(0, "A", 0.0, 0.62), w(1, "um", 0.75, 1.15), w(2, "B", 1.55, 2.0), w(3, "uh", 2.45, 2.8),
           w(4, "C", 2.95, 3.5)]
    c1 = edits.cut_for_words(old, 1, 1, sr, total, 30, "text").model_copy(update={"style": "crossfade",
                                                                                  "style_ms": 20})
    c2 = edits.cut_for_filler(old, 3, 3, sr, total)
    rng = Cut(id="r", start=int(4.0 * sr), end=int(4.5 * sr), origin="range")
    st = EditState(cuts=[c1, c2, rng])
    out = align.retime_cuts(st, new, sr, total, 30)
    by = {c.id: c for c in out.cuts}
    assert by[c1.id] == c1.model_copy(update={"start": round(0.75 * sr), "end": round((1.55 - 0.03) * sr)})
    assert (by[c2.id].start, by[c2.id].end) == (round(2.45 * sr), round(2.8 * sr))
    assert by["r"] == rng
