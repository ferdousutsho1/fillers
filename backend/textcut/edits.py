"""The single edit model: cuts (in samples) -> kept ranges. Playback and every export read from here."""
from __future__ import annotations

import bisect
import math
import uuid
from dataclasses import dataclass

from .models import Cut, EditState, Word
from .quiet import quietest, sound_span

# How far a cut edge may move to find silence (seconds).
QUIET_BEFORE_S = 0.12   # before a deleted word's start: catches an onset the timing says is later
CONTIGUOUS_S = 0.03     # either side of a boundary between two words with no pause between them
END_LOOK_S = 0.08       # before the kept padding ahead of the next word
TAIL_S = 0.15           # after a removed filler: its tail rings on past its timed end
EARLY_END_S = 0.06      # before a removed filler's timed end: it may have stopped a little sooner
MIN_PIECE_S = 0.03      # the least of a repeated word either side of the dip between the two
SLIVER_S = 0.1          # a leftover this short between two cuts, with no kept word in it, is closed
CRUMB_S = 0.03          # what's left of a cut opened by hand is dropped below this
SQUEEZED_S = 0.08       # a word the aligner timed shorter than this, next to its own repeat, is misplaced

Range = tuple[int, int]


def new_cut_id() -> str:
    return uuid.uuid4().hex[:12]


def cut_for_words(words: list[Word], first: int, last: int, sr: int, total: int,
                  padding_ms: int, origin: str, env=None) -> Cut:
    """Cut removing words[first..last] and the gap after them, keeping `padding` before the next kept word.

    The cut starts at the first deleted word (never inside it, never before the previous word ends), so a
    filler that follows a word with no pause is removed completely. With `env` (quiet.envelope of the
    recording) each edge moves to the quietest moment nearby, so no word tail or onset is clipped.
    """
    if first > last:
        first, last = last, first
    pad = round(padding_ms * sr / 1000)
    start = _quiet_start(words, first, sr, env) if env is not None else _cut_start(words, first, sr)
    dip = None
    if last + 1 < len(words):
        end = round(words[last + 1].start * sr) - pad
        dip = (_repeat_dip(words, last, env) if env is not None and _same(words[last], words[last + 1])
               else None)
        if dip is not None and dip * sr > start:  # the first of a misplaced repeat: end at the dip
            end = round(dip * sr)
        elif env is not None:
            nxt, pad_s = words[last + 1].start, padding_ms / 1000
            target = nxt - pad_s
            lo = max(words[last].end, target - END_LOOK_S)
            hi = max(lo, nxt - min(pad_s, 0.01))
            end = round(quietest(env, lo, hi, target) * sr)
    else:
        end = total
    if dip is None:
        end = max(end, round(words[last].end * sr))  # never keep part of a deleted word
    start = max(0, start)
    end = min(end, total)
    if end < start:
        end = start
    return Cut(id=new_cut_id(), start=start, end=end, origin=origin,
               word_ids=[w.id for w in words[first:last + 1]])


def _prev_spoken(words: list[Word], first: int) -> Word | None:
    for i in range(first - 1, -1, -1):
        if words[i].kind == "word":
            return words[i]
    return None


def _cut_start(words: list[Word], first: int, sr: int) -> int:
    """A cut starts at its first word, but never before the previous *spoken* word ends. Audio events
    (music, laughter) may overlap speech, so they don't constrain where a word's cut begins."""
    start = round(words[first].start * sr)
    prev = _prev_spoken(words, first)
    if prev is not None:
        start = max(start, round(prev.end * sr))
    return start


def _same(a: Word, b: Word) -> bool:
    """Two words that sound the same ("I I", "the the"): a stutter or a repeat."""
    norm = lambda w: "".join(ch for ch in w.text.lower() if ch.isalnum() or ch == "'")
    return a.kind == "word" and b.kind == "word" and norm(a) == norm(b) != ""


def _repeat_dip(words: list[Word], i: int, env) -> float | None:
    """Where words[i] ends and its repeat words[i + 1] begins, when the aligner visibly misplaced it.

    A repeat ("I I") is the aligner's blind spot: the same sounds twice, so it may squeeze one copy to
    a sliver. Then the dip in loudness between the two copies is the real boundary. Only searched
    between where the first copy's sound starts and the second's ends, never in silence around them.
    """
    a, b = words[i], words[i + 1]
    if min(a.end - a.start, b.end - b.start) >= SQUEEZED_S:
        return None  # both copies have a believable length: trust the aligner
    on, off = sound_span(env, a.start, b.end)
    lo, hi = on + MIN_PIECE_S, off - MIN_PIECE_S
    if hi <= lo:
        return None
    return quietest(env, lo, hi, a.end)


def _quiet_start(words: list[Word], first: int, sr: int, env) -> int:
    """Where a cut starts when the recording's loudness is known: the quietest moment just before the
    first deleted word, after the previous spoken word. Two words with no pause between them are split
    at the quietest moment right around their shared boundary.

    A repeat ("I I") is the aligner's blind spot: the same sounds twice, so it splits them almost
    anywhere. The dip in loudness between the two is where one ends and the other begins.
    """
    s = words[first].start
    prev = _prev_spoken(words, first)
    if prev is not None and first > 0 and words[first - 1] is prev and _same(prev, words[first]):
        dip = _repeat_dip(words, first - 1, env)
        if dip is not None:
            return round(dip * sr)
    lo = max(prev.end if prev else 0.0, s - QUIET_BEFORE_S)
    hi = s
    if lo >= hi - 1e-6:
        lo = max(prev.start if prev else 0.0, s - CONTIGUOUS_S)
        hi = min(words[first].end, s + CONTIGUOUS_S)
    return round(quietest(env, lo, hi, s) * sr)


def cut_for_filler(words: list[Word], first: int, last: int, sr: int, total: int, env=None) -> Cut:
    """Cut removing only the filler words[first..last]; the pause after them stays."""
    if first > last:
        first, last = last, first
    if env is None:
        start = max(0, _cut_start(words, first, sr))
        end_t = words[last].end
    else:
        start = max(0, _quiet_start(words, first, sr, env))
        e = words[last].end
        nxt = words[last + 1] if last + 1 < len(words) else None
        dip = _repeat_dip(words, last, env) if nxt is not None and _same(words[last], nxt) else None
        if dip is not None and dip * sr > start:  # the first of a misplaced repeat: end at the dip
            end_t = dip
        else:
            limit = nxt.start if nxt is not None else total / sr
            end_t = quietest(env, max(words[last].start, e - EARLY_END_S), max(e, min(limit, e + TAIL_S)), e)
        if end_t * sr <= start:  # never an empty cut: fall back to the word's own end
            end_t = max(e, start / sr)
    # At least one sample, so a filler the model gave no duration still counts as removed.
    end = min(total, max(start + 1, round(end_t * sr)))
    return Cut(id=new_cut_id(), start=start, end=end, origin="filler",
               word_ids=[w.id for w in words[first:last + 1]])


def removed_word_ids(edits: EditState, words: list[Word], sr: int) -> set[int]:
    """Words a cut was made for and still touches. Such a word is removed even if its timed span pokes a
    few ms past the cut: cut edges sit in the quietest spot, which may be just inside a word's timed edge.
    Other words count as removed only when no audio of theirs is kept."""
    span = {w.id: (round(w.start * sr), max(round(w.end * sr), round(w.start * sr) + 1)) for w in words}
    out: set[int] = set()
    for c in edits.cuts:
        for i in c.word_ids:
            s = span.get(i)
            if s is not None and c.start < s[1] and c.end > s[0]:
                out.add(i)
    return out


def merged_cuts(edits: EditState, total: int) -> list[Range]:
    spans = sorted((max(0, c.start), min(total, c.end)) for c in edits.cuts)
    out: list[list[int]] = []
    for s, e in spans:
        if e <= s:
            continue
        if out and s <= out[-1][1]:
            if e > out[-1][1]:
                out[-1][1] = e
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def keep_ranges(edits: EditState, total: int) -> list[Range]:
    """Complement of the merged cuts within [0, total), with no empty ranges."""
    ranges: list[Range] = []
    pos = 0
    for s, e in merged_cuts(edits, total):
        if s > pos:
            ranges.append((pos, s))
        pos = max(pos, e)
    if pos < total:
        ranges.append((pos, total))
    return ranges


# ---------- output plan: what playback and every export actually produce ----------

MIN_XFADE_MS = 2
DEFAULT_GAP_MS = 250  # used only if a gap/crossfade cut somehow has no length stored
DEFAULT_XFADE_MS = 20


@dataclass(frozen=True)
class PlanSeg:
    """A source range in the output. `muted` parts keep their time but make no sound (silence and gap
    cuts). `fade_in`/`fade_out` are crossfade lengths N at a join: the outgoing side borrows N // 2 from
    inside the cut after it, the incoming side N - N // 2 from inside the cut before it, so the output
    length is the same as a plain cut's."""
    start: int
    end: int
    muted: bool = False
    fade_in: int = 0
    fade_out: int = 0

    @property
    def length(self) -> int:
        return self.end - self.start


def _regions(edits: EditState, total: int) -> list[tuple[int, int, Cut | None]]:
    """Merged cut regions with the cut whose style wins: non-plain beats plain, then the latest
    style_rev, then the later cut."""
    spans = sorted(((max(0, c.start), min(total, c.end), i, c) for i, c in enumerate(edits.cuts)),
                   key=lambda t: (t[0], t[1]))
    out: list[list] = []
    for s, e, i, c in spans:
        if e <= s:
            continue
        rank = (c.style != "plain", c.style_rev, i)
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
            if rank > out[-1][3]:
                out[-1][2], out[-1][3] = c, rank
        else:
            out.append([s, e, c, rank])
    return [(s, e, c) for s, e, c, _ in out]


def output_plan(edits: EditState, total: int, sr: int) -> list[PlanSeg]:
    segs: list[dict] = []
    joins: list[tuple[int, int, int]] = []  # (index of seg before the cut, requested N, cut length)
    pos = 0
    for a, b, c in _regions(edits, total):
        if a > pos:
            segs.append({"start": pos, "end": a, "muted": False})
        style = c.style if c else "plain"
        if style == "silence":
            segs.append({"start": a, "end": b, "muted": True})
        elif style == "gap":
            n = round((c.style_ms if c.style_ms is not None else DEFAULT_GAP_MS) * sr / 1000)
            n = min(max(0, n), b - a)
            if n > 0:
                segs.append({"start": a, "end": a + n, "muted": True})
        elif style == "crossfade" and segs and not segs[-1]["muted"] and segs[-1]["end"] == a:
            n = round((c.style_ms if c.style_ms is not None else DEFAULT_XFADE_MS) * sr / 1000)
            joins.append((len(segs) - 1, n, b - a))
        pos = b
    if pos < total:
        segs.append({"start": pos, "end": total, "muted": False})

    fades_in = [0] * len(segs)
    fades_out = [0] * len(segs)
    min_n = MIN_XFADE_MS * sr / 1000
    for k, n, cut_len in joins:
        if k + 1 >= len(segs) or segs[k + 1]["muted"]:
            continue  # nothing kept after the cut (end of file)
        prev_len = segs[k]["end"] - segs[k]["start"]
        next_len = segs[k + 1]["end"] - segs[k + 1]["start"]
        n = min(n, cut_len, prev_len, next_len)
        if n < min_n:
            continue
        fades_out[k] = n
        fades_in[k + 1] = n
    return [PlanSeg(s["start"], s["end"], s["muted"], fades_in[i], fades_out[i]) for i, s in enumerate(segs)]


def unmuted_ranges(plan: list[PlanSeg]) -> list[Range]:
    """What is heard: the plan's unmuted source ranges (equals keep_ranges when every cut is plain)."""
    return [(s.start, s.end) for s in plan if not s.muted]


def plan_length(plan: list[PlanSeg]) -> int:
    return sum(s.length for s in plan)


def apply_cut(edits: EditState, cut: Cut) -> EditState:
    return EditState(cuts=[*edits.cuts, cut])


def close_slivers(edits: EditState, words: list[Word], sr: int, total: int, within_s: float = SLIVER_S) -> EditState:
    """Close tiny leftovers between two cuts when no kept word is in them.

    Cutting neighbouring words one at a time leaves the padding between them (or a bit of a removed word)
    as a blip nobody can click on. The two cuts grow to meet at the later cut's first word, so each still
    covers only its own words and can be restored on its own. Longer pauses stay.
    """
    merged = merged_cuts(edits, total)
    gaps = [(a[1], b[0]) for a, b in zip(merged, merged[1:]) if b[0] - a[1] <= within_s * sr]
    if not gaps:
        return edits
    removed = removed_word_ids(edits, words, sr)
    starts = {w.id: round(w.start * sr) for w in words}
    kept = [(round(w.start * sr), round(w.end * sr)) for w in words if w.kind == "word" and w.id not in removed]
    cuts = list(edits.cuts)
    for a, b in gaps:
        if any(s < b and e > a for s, e in kept):
            continue
        own = [starts[i] for c in cuts if c.start == b for i in c.word_ids if i in starts]
        meet = min(max(min(own, default=b), a), b)
        cuts = [c.model_copy(update={"end": meet}) if c.end == a and meet > a
                else c.model_copy(update={"start": meet}) if c.start == b and meet < b else c for c in cuts]
    return EditState(cuts=cuts)


def restore(edits: EditState, start: int, end: int) -> EditState:
    """Remove every cut overlapping [start, end) (a point restore uses end = start + 1)."""
    if end <= start:
        end = start + 1
    return EditState(cuts=[c for c in edits.cuts if not (c.start < end and c.end > start)])


def expose(edits: EditState, start: int, end: int, words: list[Word] = (), sr: int = 1) -> EditState:
    """Bring back exactly [start, end) from whatever cuts cover it, leaving the rest of them cut.
    A word whose middle is brought back no longer counts as removed."""
    back = {w.id for w in words if start <= (w.start + w.end) / 2 * sr < end}
    cuts: list[Cut] = []
    for c in edits.cuts:
        if c.end <= start or c.start >= end:
            cuts.append(c)
            continue
        ids = [i for i in c.word_ids if i not in back]
        for k, (s, e) in enumerate(((c.start, min(c.end, start)), (max(c.start, end), c.end))):
            if e > s and (ids or e - s >= CRUMB_S * sr):
                new_id = c.id if k == 0 or c.start >= start else new_cut_id()
                cuts.append(c.model_copy(update={"id": new_id, "start": s, "end": e, "origin": "trim", "word_ids": ids}))
    return EditState(cuts=cuts)


def trim_cut(edits: EditState, cut_id: str, start: int, end: int) -> EditState:
    if end < start:
        start, end = end, start
    cuts = [c.model_copy(update={"start": start, "end": end, "origin": "trim"}) if c.id == cut_id else c
            for c in edits.cuts]
    return EditState(cuts=cuts)


def output_length(ranges: list[Range]) -> int:
    return sum(e - s for s, e in ranges)


def map_time(sample: int, ranges: list[Range]) -> int | None:
    """Source sample -> output sample; None if the sample falls inside a cut."""
    starts = [s for s, _ in ranges]
    i = bisect.bisect_right(starts, sample) - 1
    if i < 0 or sample >= ranges[i][1]:
        return None
    before = sum(e - s for s, e in ranges[:i])
    return before + (sample - ranges[i][0])


class TimeMapper:
    """Fast repeated map_time over the same ranges (used by SRT export)."""

    def __init__(self, ranges: list[Range]):
        self.ranges = ranges
        self.starts = [s for s, _ in ranges]
        self.offsets = []
        acc = 0
        for s, e in ranges:
            self.offsets.append(acc)
            acc += e - s

    def map(self, sample: int) -> int | None:
        i = bisect.bisect_right(self.starts, sample) - 1
        if i < 0 or sample >= self.ranges[i][1]:
            return None
        return self.offsets[i] + sample - self.ranges[i][0]

    def clip(self, start: int, end: int) -> tuple[int, int] | None:
        """Map [start, end) to output time, keeping only the kept portion. None if fully cut."""
        out_s = out_e = None
        i = max(0, bisect.bisect_right(self.starts, start) - 1)
        while i < len(self.ranges) and self.ranges[i][0] < end:
            rs, re = self.ranges[i]
            s, e = max(start, rs), min(end, re)
            if e > s:
                if out_s is None:
                    out_s = self.offsets[i] + s - rs
                out_e = self.offsets[i] + e - rs
            i += 1
        return None if out_s is None else (out_s, out_e)


def samples_per_frame(sr: int, fps: float) -> float:
    return sr / fps


def snap_ranges(ranges: list[Range], sr: int, fps: float, total: int | None = None) -> list[Range]:
    """Round each kept range outward to frame boundaries (never clips a word), then merge."""
    spf = samples_per_frame(sr, fps)
    out: list[list[int]] = []
    for s, e in ranges:
        fs = math.floor(s / spf + 1e-9)
        fe = math.ceil(e / spf - 1e-9)
        ss, ee = round(fs * spf), round(fe * spf)
        if total is not None:
            ee = min(ee, total)
        if out and ss <= out[-1][1]:
            out[-1][1] = max(out[-1][1], ee)
        else:
            out.append([ss, ee])
    return [(s, e) for s, e in out if e > s]


@dataclass(frozen=True)
class Segment:
    src_start: int          # exact audio, samples
    src_end: int
    frames: int             # picture length in output frames (may be 0 for a sliver)
    picture_start_frame: int  # source frame the picture starts on
    out_start_frame: int    # output timeline frame where this segment's picture starts


def frame_segments(ranges: list[Range], sr: int, fps: float) -> list[Segment]:
    """Video: whole-frame picture per kept range, audio exact; boundaries from cumulative audio time,
    so picture/audio offset stays within half a frame and never accumulates."""
    spf = samples_per_frame(sr, fps)
    segs: list[Segment] = []
    audio_out = 0
    for s, e in ranges:
        out_start = round(audio_out / spf)
        audio_out += e - s
        out_end = round(audio_out / spf)
        segs.append(Segment(src_start=s, src_end=e, frames=out_end - out_start,
                            picture_start_frame=round(s / spf), out_start_frame=out_start))
    return segs


def as_plan(plan_or_ranges) -> list[PlanSeg]:
    """Accept an output plan or plain kept ranges (treated as an all-plain plan)."""
    return [x if isinstance(x, PlanSeg) else PlanSeg(int(x[0]), int(x[1])) for x in plan_or_ranges]


def snap_plan(plan: list[PlanSeg], sr: int, fps: float, total: int) -> list[PlanSeg]:
    """Frame-snap an output plan for the Resolve timeline (fades dropped; the timeline cuts plainly).

    Source-contiguous segments (a muted part touching kept audio) form a run: the run's outer edges round
    outward like snap_ranges (never clipping a word), its inner boundaries round to the nearest frame so
    the pieces stay contiguous. An all-plain plan snaps exactly like snap_ranges."""
    spf = samples_per_frame(sr, fps)
    runs: list[list[PlanSeg]] = []
    for seg in plan:
        if seg.end <= seg.start:
            continue
        if runs and runs[-1][-1].end == seg.start:
            runs[-1].append(seg)
        else:
            runs.append([seg])
    out: list[list] = []  # [start, end, muted]
    for run in runs:
        bounds = [run[0].start] + [s.end for s in run]
        snapped = ([round(math.floor(bounds[0] / spf + 1e-9) * spf)]
                   + [round(round(b / spf) * spf) for b in bounds[1:-1]]
                   + [min(total, round(math.ceil(bounds[-1] / spf - 1e-9) * spf))])
        for seg, s, e in zip(run, snapped, snapped[1:]):
            if out and s <= out[-1][1]:
                if out[-1][2] and not seg.muted:
                    # Kept audio wins over a muted piece before it: trim the muted end, never mute speech.
                    out[-1][1] = max(out[-1][0], s)
                    if out[-1][1] <= out[-1][0]:
                        out.pop()
                else:
                    s = out[-1][1]
                    if seg.muted == out[-1][2]:
                        out[-1][1] = max(out[-1][1], e)
                        continue
            if e > s:
                out.append([s, e, seg.muted])
    return [PlanSeg(s, e, m) for s, e, m in out if e > s]
