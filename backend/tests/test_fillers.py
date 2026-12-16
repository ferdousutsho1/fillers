from textcut.config import default_filler_categories
from textcut.fillers import find_fillers
from textcut.models import Word


def ws(text: str, kinds=None):
    out = []
    for i, t in enumerate(text.split()):
        out.append(Word(id=i, text=t, start=i * 0.5, end=i * 0.5 + 0.4,
                        kind=(kinds or {}).get(i, "word")))
    return out


def cats_of(result):
    return {k: [(m.first, m.last) for m in v] for k, v in result.items() if v}


def test_stretched_spellings():
    r = find_fillers(ws("Um, umm Uhh, hmm. Mmm"), default_filler_categories())
    c = cats_of(r)
    assert c["um"] == [(0, 0), (1, 1)]
    assert c["uh"] == [(2, 2)]
    assert c["hm"] == [(3, 3)]
    assert c["mm"] == [(4, 4)]


def test_mm_hmm_not_mm():
    c = cats_of(find_fillers(ws("mm-hmm mhm"), default_filler_categories()))
    assert c == {"mm-hmm": [(0, 0), (1, 1)]}


def test_phrase_you_know():
    c = cats_of(find_fillers(ws("you know what, I mean it"), default_filler_categories()))
    assert c["you know"] == [(0, 1)]
    assert c["i mean"] == [(3, 4)]


def test_repeated_words():
    c = cats_of(find_fillers(ws("here, here was my"), default_filler_categories()))
    assert c["repeated"] == [(0, 0)]


def test_events_ignored():
    c = cats_of(find_fillers(ws("um um", kinds={1: "event"}), default_filler_categories()))
    assert c == {"um": [(0, 0)]}


def test_counts_on_sample_text():
    text = ("So um I was like going to say uh you know the thing um and "
            "uh I mean well right sort of kind of hmm mm the the end")
    r = find_fillers(ws(text), default_filler_categories())
    counts = {k: len(v) for k, v in r.items()}
    assert counts == {"um": 2, "uh": 2, "hm": 1, "mm": 1, "you know": 1, "so": 1, "like": 1,
                      "i mean": 1, "well": 1, "right": 1, "sort of": 1, "kind of": 1,
                      "mm-hmm": 0, "repeated": 1}
