"""The single edit model: cuts (in samples) -> kept ranges. Playback and every export read from here."""
from __future__ import annotations

import bisect
import math
import uuid
from dataclasses import dataclass

from .models import Cut, EditState, Word

Range = tuple[int, int]


def new_cut_id() -> str:
    return uuid.uuid4().hex[:12]


def cut_for_words(words: list[Word], first: int, last: int, sr: int, total: int,
                  padding_ms: int, origin: str) -> Cut:
    """Cut removing words[first..last] and the gap after them, keeping `padding` before the next kept word.

    The cut starts at the first deleted word (never inside it, never before the previous word ends), so a
    filler that follows a word with no pause is removed completely.
    """
    if first > last:
        first, last = last, first
    pad = round(padding_ms * sr / 1000)
    start = _cut_start(words, first, sr)
    if last + 1 < len(words):
        end = round(words[last + 1].start * sr) - pad
    else:
        end = total
    end = max(end, round(words[last].end * sr))  # never keep part of a deleted word
    start = max(0, start)
    end = min(end, total)
    if end < start:
        end = start
    return Cut(id=new_cut_id(), start=start, end=end, origin=origin,
               word_ids=[w.id for w in words[first:last + 1]])


def _cut_start(words: list[Word], first: int, sr: int) -> int:
    """A cut starts at its first word, but never before the previous *spoken* word ends. Audio events
    (music, laughter) may overlap speech, so they don't constrain where a word's cut begins."""
    start = round(words[first].start * sr)
    for i in range(first - 1, -1, -1):
        if words[i].kind == "word":
            start = max(start, round(words[i].end * sr))
            break
    return start


def cut_for_filler(words: list[Word], first: int, last: int, sr: int, total: int) -> Cut:
    """Cut removing only the filler words[first..last]; the pause after them stays."""
    if first > last:
        first, last = last, first
    start = max(0, _cut_start(words, first, sr))
    end = min(total, max(start, round(words[last].end * sr)))
    return Cut(id=new_cut_id(), start=start, end=end, origin="filler",
               word_ids=[w.id for w in words[first:last + 1]])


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


def apply_cut(edits: EditState, cut: Cut) -> EditState:
    return EditState(cuts=[*edits.cuts, cut])


def restore(edits: EditState, start: int, end: int) -> EditState:
    """Remove every cut overlapping [start, end) (a point restore uses end = start + 1)."""
    if end <= start:
        end = start + 1
    return EditState(cuts=[c for c in edits.cuts if not (c.start < end and c.end > start)])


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
