from textcut import edits as E
from textcut.models import Cut, EditState

SR = 1000
TOTAL = 10000


def cut(s, e, style="plain", ms=None, rev=0, i=None):
    return Cut(id=i or f"c{s}-{e}", start=s, end=e, origin="text", style=style, style_ms=ms, style_rev=rev)


def plan(*cuts):
    return E.output_plan(EditState(cuts=list(cuts)), TOTAL, SR)


def tuples(p):
    return [(s.start, s.end, s.muted, s.fade_in, s.fade_out) for s in p]


def test_no_cuts_is_one_segment():
    assert tuples(plan()) == [(0, TOTAL, False, 0, 0)]


def test_plain_plan_equals_keep_ranges():
    st = EditState(cuts=[cut(2000, 3000), cut(5000, 5500)])
    p = E.output_plan(st, TOTAL, SR)
    assert tuples(p) == [(0, 2000, False, 0, 0), (3000, 5000, False, 0, 0), (5500, TOTAL, False, 0, 0)]
    assert E.unmuted_ranges(p) == E.keep_ranges(st, TOTAL)


def test_silence_mutes_whole_cut():
    p = plan(cut(2000, 3000, "silence"))
    assert tuples(p) == [(0, 2000, False, 0, 0), (2000, 3000, True, 0, 0), (3000, TOTAL, False, 0, 0)]
    assert E.plan_length(p) == TOTAL
    assert E.unmuted_ranges(p) == [(0, 2000), (3000, TOTAL)]


def test_gap_mutes_first_n_ms():
    p = plan(cut(2000, 3000, "gap", 250))
    assert tuples(p) == [(0, 2000, False, 0, 0), (2000, 2250, True, 0, 0), (3000, TOTAL, False, 0, 0)]
    assert E.plan_length(p) == 9250


def test_gap_never_longer_than_cut():
    p = plan(cut(2000, 3000, "gap", 5000))
    assert (2000, 3000, True, 0, 0) in tuples(p)


def test_crossfade_sets_fades_and_keeps_length():
    p = plan(cut(2000, 3000, "crossfade", 20))
    assert tuples(p) == [(0, 2000, False, 0, 20), (3000, TOTAL, False, 20, 0)]
    assert E.plan_length(p) == 9000


def test_crossfade_shrinks_to_cut_length():
    p = plan(cut(2000, 2010, "crossfade", 20))
    assert tuples(p)[0][4] == 10 and tuples(p)[1][3] == 10


def test_crossfade_shrinks_to_short_neighbour():
    # kept piece [3000, 3004) between two crossfaded cuts: each side may borrow at most 2 * its length
    p = plan(cut(2000, 3000, "crossfade", 20), cut(3004, 4000, "crossfade", 20))
    t = tuples(p)
    assert t[1][:2] == (3000, 3004)
    assert t[1][3] <= 8 and t[1][4] <= 8
    assert t[0][4] == t[1][3] and t[1][4] == t[2][3]


def test_crossfade_below_minimum_is_plain():
    p = plan(cut(2000, 2001, "crossfade", 20))
    assert all(fi == 0 and fo == 0 for *_, fi, fo in tuples(p))


def test_crossfade_at_file_start_is_plain():
    p = plan(cut(0, 1000, "crossfade", 20))
    assert tuples(p) == [(1000, TOTAL, False, 0, 0)]


def test_crossfade_at_file_end_is_plain():
    p = plan(cut(9000, TOTAL, "crossfade", 20))
    assert tuples(p) == [(0, 9000, False, 0, 0)]


def test_nonplain_beats_plain_in_merge():
    p = plan(cut(2000, 3000, "crossfade", 20, rev=1), cut(2500, 4000))
    assert tuples(p) == [(0, 2000, False, 0, 20), (4000, TOTAL, False, 20, 0)]


def test_latest_style_rev_wins():
    p = plan(cut(2000, 3000, "silence", rev=2), cut(2500, 3500, "crossfade", 20, rev=1))
    assert (2000, 3500, True, 0, 0) in tuples(p)


def test_out_of_bounds_cuts_are_clamped():
    p = plan(cut(-50, 100, "silence"), cut(9900, 20000))
    assert tuples(p) == [(0, 100, True, 0, 0), (100, 9900, False, 0, 0)]
