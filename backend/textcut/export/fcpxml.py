"""DaVinci Resolve timeline export (FCPXML 1.10) referencing the original media."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Literal

from ..edits import as_plan, frame_segments, samples_per_frame, snap_plan, unmuted_ranges
from ..models import Project

# Set by the Resolve precision test (Task 5). When False the UI hides "Precise".
PRECISE_FCPXML_SUPPORTED = False

Mode = Literal["precise", "snapped"]


class FrameDuration:
    """Frame duration kept in the conventional FCPXML spelling: 100/2500s, 1001/30000s, ..."""

    def __init__(self, fps: float):
        ntsc = round(fps * 1.001)
        if abs(fps - round(fps)) > 0.005 and abs(fps - ntsc / 1.001) < 0.005:
            self.num, self.den = 1001, ntsc * 1000
        else:
            self.num, self.den = 100, round(fps * 100)
        self.value = Fraction(self.num, self.den)

    def __str__(self) -> str:
        return f"{self.num}/{self.den}s"


def frame_duration(fps: float) -> str:
    return str(FrameDuration(fps))


def _samples(n: int, sr: int) -> str:
    return f"{n}/{sr}s" if n else "0s"


def _frames(n: int, fd: FrameDuration) -> str:
    return f"{n * fd.num}/{fd.den}s" if n else "0s"


def _frac(t: Fraction) -> str:
    return f"{t.numerator}/{t.denominator}s" if t else "0s"


MUTED_VOLUME = "-96dB"  # Resolve 21.1 imports this as the clip's volume (tested)


def write_fcpxml(project: Project, plan, mode: Mode, fps: float, out: Path) -> Path:
    """`plan` is an output plan or plain kept ranges. The frame-snapped timeline keeps muted parts as
    clips with their volume at -96 dB and writes crossfades as plain cuts; the precise modes write only
    what is heard."""
    plan = as_plan(plan)
    ranges = unmuted_ranges(plan)
    info = project.media
    sr = info.sample_rate
    fd = FrameDuration(fps)
    spf = samples_per_frame(sr, fps)
    total_frames = int(info.total_samples / spf + 0.999999)
    width = info.width or 1920
    height = info.height or 1080

    root = ET.Element("fcpxml", version="1.10")
    res = ET.SubElement(root, "resources")
    ET.SubElement(res, "format", id="r1", name=f"Fillers {width}x{height} {fps:g}",
                  frameDuration=str(fd), width=str(width), height=str(height))
    asset = ET.SubElement(
        res, "asset", id="r2", name=Path(info.path).stem, start="0s",
        duration=_samples(info.total_samples, sr) if not info.has_video else _frames(total_frames, fd),
        hasAudio="1", hasVideo="1" if info.has_video else "0", format="r1",
        audioSources="1", audioChannels=str(info.channels), audioRate=str(sr))
    ET.SubElement(asset, "media-rep", kind="original-media", src=Path(info.path).resolve().as_uri())

    lib = ET.SubElement(root, "library")
    event = ET.SubElement(lib, "event", name="Fillers")
    proj = ET.SubElement(event, "project", name=project.name)
    seq = ET.SubElement(proj, "sequence", format="r1", tcStart="0s", tcFormat="NDF",
                        audioLayout="stereo" if info.channels >= 2 else "mono", audioRate=f"{sr // 1000}k")
    spine = ET.SubElement(seq, "spine")
    name = Path(info.path).stem

    if mode == "snapped":
        out_f = 0
        for seg in snap_plan(plan, sr, fps, total=info.total_samples):
            s, e = seg.start, seg.end
            fs, fe = round(s / spf), round(e / spf)
            if e >= info.total_samples:
                fe = max(fe, fs + 1)
            n = fe - fs
            if n <= 0:
                continue
            clip = ET.SubElement(spine, "asset-clip", ref="r2", name=name, offset=_frames(out_f, fd),
                                 start=_frames(fs, fd), duration=_frames(n, fd), tcFormat="NDF")
            if seg.muted:
                ET.SubElement(clip, "adjust-volume", amount=MUTED_VOLUME)
            out_f += n
        seq.set("duration", _frames(out_f, fd))
    elif not info.has_video:
        out_s = 0
        for s, e in ranges:
            ET.SubElement(spine, "asset-clip", ref="r2", name=name, offset=_samples(out_s, sr),
                          start=_samples(s, sr), duration=_samples(e - s, sr))
            out_s += e - s
        seq.set("duration", _samples(out_s, sr))
    else:
        _write_video_precise(spine, ranges, sr, fps, fd, name)
        segs = frame_segments(ranges, sr, fps)
        last = segs[-1] if segs else None
        seq.set("duration", _frames(last.out_start_frame + last.frames, fd) if last else "0s")

    tree = ET.ElementTree(root)
    ET.indent(tree)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n')
        tree.write(f, encoding="utf-8", xml_declaration=False)
    return out


def _write_video_precise(spine, ranges, sr, fps, fd, name) -> None:
    """Picture cut on whole frames (video-only clips in the spine); audio exact as connected clips."""
    segs = frame_segments(ranges, sr, fps)
    parents: dict[int, ET.Element] = {}
    for i, seg in enumerate(segs):
        if seg.frames > 0:
            parents[i] = ET.SubElement(
                spine, "asset-clip", ref="r2", name=name, srcEnable="video",
                offset=_frames(seg.out_start_frame, fd), start=_frames(seg.picture_start_frame, fd),
                duration=_frames(seg.frames, fd), tcFormat="NDF")
    if not parents:
        return
    keys = sorted(parents)
    audio_out = 0
    for i, seg in enumerate(segs):
        # Attach to this segment's picture, else the previous one, else the next one.
        pk = i if i in parents else max((k for k in keys if k < i), default=keys[0])
        parent_seg = segs[pk]
        # Child offset is in the parent's source time: parent.start + (child timeline pos - parent timeline pos)
        child_tl = Fraction(audio_out, sr)
        parent_tl = parent_seg.out_start_frame * fd.value
        parent_start = parent_seg.picture_start_frame * fd.value
        off = parent_start + (child_tl - parent_tl)
        ET.SubElement(parents[pk], "asset-clip", ref="r2", name=name, lane="-1", srcEnable="audio",
                      offset=_frac(off),
                      start=_samples(seg.src_start, sr), duration=_samples(seg.src_end - seg.src_start, sr))
        audio_out += seg.src_end - seg.src_start
