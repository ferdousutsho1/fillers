from textcut.models import Word
from textcut.words import normalize_words


def w(i, text, s, e, kind="word"):
    return Word(id=i, text=text, start=s, end=e, kind=kind)


def test_normalize_words_fixes_bad_timestamps():
    words = [
        w(0, "B", 1.0, 2.0),
        w(1, "A", 0.0, 1.2),      # overlaps B, and out of order
        w(2, "C", 5.0, 4.0),      # end < start
        w(3, "D", 9.0, 12.0),     # runs past duration
        w(4, "(laughs)", 6.0, 6.5, kind="event"),
    ]
    out = normalize_words(words, duration=10.0)
    assert [x.text for x in out] == ["A", "B", "C", "(laughs)", "D"]
    assert [x.id for x in out] == list(range(5))
    for a in out:
        assert a.end >= a.start
    for a, b in zip(out, out[1:]):
        assert a.end <= b.start
    assert out[-1].end <= 10.0
    assert out[3].kind == "event"


def test_events_overlapping_speech_dont_move_words():
    words = [w(0, "(music)", 0.0, 30.0, kind="event"), w(1, "hello", 1.0, 1.4), w(2, "there", 1.5, 1.9)]
    out = normalize_words(words, duration=40.0)
    spoken = [x for x in out if x.kind == "word"]
    assert [(x.text, x.start, x.end) for x in spoken] == [("hello", 1.0, 1.4), ("there", 1.5, 1.9)]
    assert [x.text for x in out] == ["(music)", "hello", "there"]


def test_word_overlap_clips_earlier_word_end():
    out = normalize_words([w(0, "A", 0.0, 1.2), w(1, "B", 1.0, 2.0)], duration=10.0)
    assert [(x.start, x.end) for x in out] == [(0.0, 1.0), (1.0, 2.0)]


def test_normalize_empty():
    assert normalize_words([], 5.0) == []
