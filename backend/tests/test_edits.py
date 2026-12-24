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


# ---- cut edges land in the quietest spot, not at the word edge ----
def quiet_env(loud: list[tuple[float, float]], seconds=3.0):
    """A 5 ms loudness envelope: -80 dB everywhere except the loud spans (-20 dB)."""
    from textcut.quiet import FRAME_S
    import numpy as np
    env = np.full(int(seconds / FRAME_S), -80.0, dtype=np.float32)
    for s, e in loud:
        env[round(s / FRAME_S):round(e / FRAME_S)] = -20.0
    return env


def test_cut_start_moves_before_an_early_onset():
    # "um" really starts at 0.74 though the aligner says 0.80; A ends at 0.5
    env = quiet_env([(0.0, 0.5), (0.74, 1.1), (1.6, 2.0)])
    c = edits.cut_for_words(words3(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text", env=env)
    assert 0.68 * SR <= c.start <= 0.745 * SR


def test_cut_start_never_clips_the_previous_word_tail():
    # A's tail rings on until 0.70 though the aligner ends it at 0.5
    env = quiet_env([(0.0, 0.70), (0.8, 1.1), (1.6, 2.0)])
    c = edits.cut_for_words(words3(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text", env=env)
    assert 0.70 * SR <= c.start <= 0.8 * SR


def test_cut_end_lands_before_an_early_next_word():
    # B really starts at 1.52 though the aligner says 1.60
    env = quiet_env([(0.0, 0.5), (0.8, 1.1), (1.52, 2.0)])
    c = edits.cut_for_words(words3(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text", env=env)
    assert c.end <= 1.52 * SR
    assert c.end >= 1.45 * SR


def test_filler_cut_takes_the_whole_tail_and_keeps_the_pause():
    # the "um" rings on until 1.16 though the aligner ends it at 1.10; B starts at 1.6
    env = quiet_env([(0.0, 0.5), (0.8, 1.16), (1.6, 2.0)])
    c = edits.cut_for_filler(words3(), 1, 1, SR, total=3 * SR, env=env)
    assert 1.16 * SR <= c.end <= 1.19 * SR
    assert c.start >= 0.5 * SR


def test_quiet_edges_without_env_are_unchanged():
    a = edits.cut_for_words(words3(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text")
    b = edits.cut_for_words(words3(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text", env=None)
    assert (a.start, a.end) == (b.start, b.end)


def stutter_words():
    # "And I I was": the aligner squeezed the first "I" into 30 ms
    return [Word(id=0, text="And", start=0.0, end=0.5), Word(id=1, text="I", start=0.5, end=0.53),
            Word(id=2, text="I", start=0.53, end=0.8), Word(id=3, text="was", start=0.8, end=1.1)]


STUTTER_ENV = [(0.0, 0.48), (0.5, 0.62), (0.66, 0.8), (0.8, 1.1)]  # the real first "I" is 0.50-0.62


def test_removing_the_first_of_a_repeat_cuts_at_the_dip_between_them():
    c = edits.cut_for_filler(stutter_words(), 1, 1, SR, total=3 * SR, env=quiet_env(STUTTER_ENV))
    assert 0.48 * SR <= c.start <= 0.5 * SR
    assert 0.62 * SR <= c.end <= 0.66 * SR


def test_removing_the_second_of_a_repeat_starts_at_the_dip():
    c = edits.cut_for_words(stutter_words(), 2, 2, SR, total=3 * SR, padding_ms=30, origin="text",
                            env=quiet_env(STUTTER_ENV))
    assert 0.62 * SR <= c.start <= 0.66 * SR


def test_a_cut_is_never_empty():
    # with no quiet spot anywhere, the cut still spans the word
    env = quiet_env([(0.0, 3.0)])
    c = edits.cut_for_filler(stutter_words(), 1, 1, SR, total=3 * SR, env=env)
    assert c.end - c.start >= round(0.03 * SR) - 1


def test_deleting_the_first_of_a_repeat_by_hand_ends_at_the_dip():
    c = edits.cut_for_words(stutter_words(), 1, 1, SR, total=3 * SR, padding_ms=30, origin="text",
                            env=quiet_env(STUTTER_ENV))
    assert 0.62 * SR <= c.end <= 0.66 * SR


def test_a_well_timed_repeat_ignores_the_silence_before_it():
    # "And but but I": the aligner timed both copies well; the first starts in silence a bit early
    words = [Word(id=0, text="And", start=0.0, end=0.4), Word(id=1, text="but", start=0.5, end=0.75),
             Word(id=2, text="but", start=0.78, end=1.0), Word(id=3, text="I", start=1.0, end=1.2)]
    env = quiet_env([(0.0, 0.4), (0.57, 0.75), (0.78, 1.2)])
    env[150:156] = -60.0  # the gap between the two is breathier than the silence before them
    c = edits.cut_for_filler(words, 1, 1, SR, total=3 * SR, env=env)
    assert 0.75 * SR <= c.end <= 0.78 * SR
    c2 = edits.cut_for_words(words, 2, 2, SR, total=3 * SR, padding_ms=30, origin="text", env=env)
    assert 0.75 * SR <= c2.start <= 0.78 * SR


def test_a_word_cut_for_counts_as_removed_even_if_an_edge_sliver_stays():
    ws = words3()
    c = Cut(id="c", start=round(0.8 * SR), end=round(1.07 * SR), origin="filler", word_ids=[1])  # 30 ms short
    st = EditState(cuts=[c])
    assert edits.removed_word_ids(st, ws, SR) == {1}
    # a cut dragged off its word entirely no longer removes it
    off = Cut(id="c", start=round(1.2 * SR), end=round(1.4 * SR), origin="trim", word_ids=[1])
    assert edits.removed_word_ids(EditState(cuts=[off]), ws, SR) == set()


def ids_cut(s, e, words, i="x"):
    return Cut(id=i, start=s, end=e, origin="text", word_ids=words, style="gap", style_ms=100)


def test_expose_brings_back_only_that_part():
    st = EditState(cuts=[ids_cut(100, 500, [1])])
    left = edits.expose(st, 100, 220)
    assert [(c.start, c.end, c.style) for c in left.cuts] == [(220, 500, "gap")]
    assert [(c.start, c.end) for c in edits.expose(st, 400, 500).cuts] == [(100, 400)]
    assert edits.expose(st, 100, 500).cuts == []


def test_expose_goes_through_every_overlapping_cut():
    st = EditState(cuts=[cut(100, 300, "a"), cut(250, 500, "b"), cut(900, 950, "c")])
    out = edits.expose(st, 100, 280)
    assert edits.keep_ranges(out, 1000) == [(0, 280), (500, 900), (950, 1000)]
    mid = edits.expose(EditState(cuts=[cut(100, 500, "a")]), 200, 300)
    assert edits.keep_ranges(mid, 1000) == [(0, 100), (200, 300), (500, 1000)]
    assert len({c.id for c in mid.cuts}) == 2


def test_expose_gives_back_words_heard_past_their_middle():
    ws = words3()  # "um" is 0.8-1.1 s
    st = EditState(cuts=[ids_cut(round(0.7 * SR), round(1.5 * SR), [1])])
    most = edits.expose(st, round(0.7 * SR), round(1.05 * SR), ws, SR)
    assert edits.removed_word_ids(most, ws, SR) == set()
    sliver = edits.expose(st, round(0.7 * SR), round(0.85 * SR), ws, SR)
    assert edits.removed_word_ids(sliver, ws, SR) == {1}


def word_run():
    # So | I | I think: "So" and the first "I" touch, as in a stutter
    return [Word(id=0, text="So", start=4.22, end=4.5), Word(id=1, text="I", start=4.5, end=4.68),
            Word(id=2, text="I", start=4.83, end=4.93), Word(id=3, text="think", start=4.93, end=5.18)]


def wcut(s, e, ids, i="x", **kw):
    return Cut(id=i, start=round(s * SR), end=round(e * SR), origin="text", word_ids=ids, **kw)


def test_close_slivers_between_two_cuts_with_no_kept_word():
    st = EditState(cuts=[wcut(4.1625, 4.5, [0], "a"), wcut(4.5342, 4.8175, [1], "b")])
    out = edits.close_slivers(st, word_run(), SR, 10 * SR)
    assert edits.merged_cuts(out, 10 * SR) == [(round(4.1625 * SR), round(4.8175 * SR))]
    # each cut still covers only its own word, so restoring one leaves the other cut
    back = edits.restore(out, round(4.5 * SR), round(4.68 * SR))
    assert edits.removed_word_ids(back, word_run(), SR) == {0}


def test_close_slivers_leaves_kept_words_real_pauses_and_single_cuts_alone():
    ws = word_run()
    kept_word = EditState(cuts=[wcut(4.5, 4.85, [1], "a"), wcut(4.9, 5.18, [3], "b")])  # part of the 2nd "I"
    assert edits.close_slivers(kept_word, ws, SR, 10 * SR) == kept_word
    pause = EditState(cuts=[wcut(4.22, 4.5, [0], "a"), wcut(4.68, 4.8, [1], "b")])
    assert edits.close_slivers(pause, ws, SR, 10 * SR) == pause
    one = EditState(cuts=[wcut(0.03, 1, [], "a")])  # nothing before it but the start of the file
    assert edits.close_slivers(one, ws, SR, 10 * SR) == one


def test_close_slivers_with_overlapping_and_nested_cuts():
    st = EditState(cuts=[wcut(4.1625, 4.2467, [], "t"), wcut(4.1625, 4.5, [0], "a"), wcut(4.5342, 4.8175, [1], "b")])
    out = edits.close_slivers(st, word_run(), SR, 10 * SR)
    assert len(edits.merged_cuts(out, 10 * SR)) == 1


def test_expose_leaves_no_crumb_of_a_cut():
    st = EditState(cuts=[wcut(4.5, 4.8, [1])])
    out = edits.expose(st, round(4.5 * SR), round(4.79 * SR), word_run(), SR)
    assert out.cuts == []
