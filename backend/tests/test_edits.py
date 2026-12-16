import random
import time

from textcut import edits
from textcut.models import Cut, EditState, Word

SR = 48000


def words3():
    return [
        Word(id=0, text="A", start=0.0, end=0.5),
        Word(id=1, text="um", start=0.8, end=1.1),
        Word(id=2, text="B", start=1.6, end=2.0),
    ]


def cut(s, e, i="x"):
    return Cut(id=i, start=s, end=e, origin="text")


def test_cut_for_middle_word_keeps_padding():
    c = edits.cut_for_words(words3(), 1, 1, SR, total=2 * SR, padding_ms=30, origin="filler")
    assert c.start == round(0.8 * SR)
    assert c.end == round((1.6 - 0.03) * SR)
    assert c.word_ids == [1]
    assert c.origin == "filler"


def test_cut_never_keeps_start_of_deleted_word():
    ws = words3()
    ws[1] = ws[1].model_copy(update={"start": 0.51})  # filler starts 10 ms after A ends (< padding)
    c = edits.cut_for_words(ws, 1, 1, SR, total=2 * SR, padding_ms=30, origin="text")
    assert c.start == round(0.51 * SR)  # whole filler removed; padding can't come out of the filler


def test_cut_never_starts_before_previous_word_ends():
    ws = words3()
    ws[1] = ws[1].model_copy(update={"start": 0.45})  # overlapping timestamps
    c = edits.cut_for_words(ws, 1, 1, SR, total=2 * SR, padding_ms=30, origin="text")
    assert c.start == round(0.5 * SR)


def test_cut_ignores_overlapping_event_before_word():
    ws = [Word(id=0, text="(music)", start=0.0, end=30.0, kind="event"),
          Word(id=1, text="hello", start=1.0, end=1.4), Word(id=2, text="there", start=1.5, end=1.9)]
    c = edits.cut_for_words(ws, 1, 1, SR, total=40 * SR, padding_ms=30, origin="text")
    assert c.start == round(1.0 * SR)
    assert c.end == round((1.5 - 0.03) * SR)


def test_cut_last_word_runs_to_end():
    c = edits.cut_for_words(words3(), 2, 2, SR, total=3 * SR, padding_ms=30, origin="text")
    assert c.end == 3 * SR


def test_cut_never_keeps_part_of_deleted_word():
    ws = words3()
    ws[2] = ws[2].model_copy(update={"start": 1.11})  # next word right after um
    c = edits.cut_for_words(ws, 1, 1, SR, total=3 * SR, padding_ms=30, origin="text")
    assert c.end >= round(1.1 * SR)


def test_keep_ranges_merges_overlaps_and_edges():
    st = EditState(cuts=[cut(0, 100, "a"), cut(50, 200, "b"), cut(900, 1000, "c")])
    assert edits.keep_ranges(st, 1000) == [(200, 900)]


def test_keep_ranges_no_cuts():
    assert edits.keep_ranges(EditState(), 500) == [(0, 500)]


def test_keep_ranges_clamps_out_of_bounds_cut():
    st = EditState(cuts=[cut(-50, 10), cut(990, 1200, "y")])
    assert edits.keep_ranges(st, 1000) == [(10, 990)]


def test_restore_inside_larger_cut():
    st = EditState(cuts=[cut(50, 200, "b"), cut(500, 600, "c")])
    st2 = edits.restore(st, 120, 130)
    assert [c.id for c in st2.cuts] == ["c"]


def test_apply_and_trim():
    st = edits.apply_cut(EditState(), cut(100, 200, "k"))
    st = edits.trim_cut(st, "k", 90, 210)
    assert (st.cuts[0].start, st.cuts[0].end) == (90, 210)
    assert st.cuts[0].origin == "trim"


def test_map_time():
    r = [(0, 100), (200, 300)]
    assert edits.map_time(50, r) == 50
    assert edits.map_time(250, r) == 150
    assert edits.map_time(150, r) is None
    assert edits.output_length(r) == 200


def test_snap_ranges_rounds_outward():
    assert edits.snap_ranges([(1000, 5000)], SR, 25.0) == [(0, 5760)]


def test_snap_ranges_merges_and_clamps():
    out = edits.snap_ranges([(1000, 1900), (1950, 3000), (140000, 143999)], SR, 25.0, total=144000)
    assert out == [(0, 3840), (138240, 144000)]


def test_frame_segments_no_drift():
    rng = random.Random(1)
    ranges, pos = [], 0
    for _ in range(200):
        pos += rng.randint(100, 20000)
        length = rng.randint(500, 200000)
        ranges.append((pos, pos + length))
        pos += length
    spf = SR / 25.0
    audio_out = 0
    for seg, (s, e) in zip(edits.frame_segments(ranges, SR, 25.0), ranges):
        assert (seg.src_start, seg.src_end) == (s, e)
        assert abs(seg.out_start_frame * spf - audio_out) <= spf / 2
        audio_out += e - s


def test_keep_ranges_10k_cuts_fast():
    rng = random.Random(2)
    total = 90 * 60 * SR
    cs = []
    for i in range(10_000):
        s = rng.randrange(total)
        cs.append(cut(s, s + rng.randint(1, 20000), str(i)))
    st = EditState(cuts=cs)
    t = time.perf_counter()
    edits.keep_ranges(st, total)
    assert time.perf_counter() - t < 0.05


def test_old_cut_json_loads_as_plain():
    c = Cut.model_validate({"id": "a", "start": 0, "end": 10, "origin": "text"})
    assert c.style == "plain" and c.style_ms is None and c.style_rev == 0


def test_range_origin_allowed():
    assert Cut(id="a", start=0, end=1, origin="range").origin == "range"


def _fw():
    return [Word(id=0, text="So", start=0.1, end=0.4), Word(id=1, text="um", start=0.7, end=0.9),
            Word(id=2, text="hello", start=2.5, end=2.9)]


def test_filler_cut_ends_at_filler_end():
    c = edits.cut_for_filler(_fw(), 1, 1, 1000, 4000)
    assert (c.start, c.end) == (700, 900)
    assert c.origin == "filler" and c.word_ids == [1] and c.style == "plain"


def test_filler_glued_to_previous_word_starts_at_its_end():
    ws = _fw()
    ws[0] = Word(id=0, text="So", start=0.1, end=0.75)
    c = edits.cut_for_filler(ws, 1, 1, 1000, 4000)
    assert (c.start, c.end) == (750, 900)


def test_text_cut_still_removes_following_gap():
    c = edits.cut_for_words(_fw(), 1, 1, 1000, 4000, padding_ms=30, origin="text")
    assert c.end == 2500 - 30


def test_zero_length_filler_is_still_cut():
    # Models sometimes give a filler no duration ("uh" 0.9-0.9). It must still count as removed.
    ws = [Word(id=0, text="So", start=0.1, end=0.4), Word(id=1, text="uh", start=0.9, end=0.9),
          Word(id=2, text="hello", start=0.9, end=1.3)]
    c = edits.cut_for_filler(ws, 1, 1, 1000, 4000)
    assert (c.start, c.end) == (900, 901)
    st = EditState(cuts=[c])
    assert edits.TimeMapper(edits.keep_ranges(st, 4000)).clip(900, 901) is None
