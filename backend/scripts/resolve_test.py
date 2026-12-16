"""Resolve FCPXML precision test (plan Task 5).

  python resolve_test.py make <sample.wav> <out_dir>
      writes precise.fcpxml, snapped.fcpxml, expected_precise.wav, expected_snapped.wav, ranges.json
  python resolve_test.py compare <expected.wav> <resolve_render.wav> <ranges.json> [snapped]
      prints the offset (in samples) of every kept segment in Resolve's render
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

from textcut import media
from textcut.edits import snap_ranges
from textcut.export.fcpxml import write_fcpxml
from textcut.export.wav import render_wav
from textcut.models import Project

FPS = 25.0


def make_ranges(sr: int, total: int) -> list[tuple[int, int]]:
    """20 kept ranges whose edges fall between frames (7, 13, 19 ms past a frame boundary)."""
    spf = sr / FPS
    offs_ms = [7, 13, 19]
    ranges = []
    seg = total // 21
    for i in range(20):
        a = int((i * seg + seg // 4) // spf * spf) + round(offs_ms[i % 3] * sr / 1000)
        b = int((i * seg + seg * 3 // 4) // spf * spf) + round(offs_ms[(i + 1) % 3] * sr / 1000)
        ranges.append((a, b))
    return ranges


def make(sample: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    info = media.probe(sample)
    now = datetime.now()
    proj = Project(id="resolve-test", name="TextCut precision test", media=info, created=now, modified=now)
    ranges = make_ranges(info.sample_rate, info.total_samples)
    snapped = snap_ranges(ranges, info.sample_rate, FPS, total=info.total_samples)
    write_fcpxml(proj.model_copy(update={"name": "TextCut precise"}), ranges, "precise", FPS, out_dir / "precise.fcpxml")
    write_fcpxml(proj.model_copy(update={"name": "TextCut snapped"}), ranges, "snapped", FPS, out_dir / "snapped.fcpxml")
    render_wav(sample, ranges, out_dir / "expected_precise.wav", fade_ms=0)
    render_wav(sample, snapped, out_dir / "expected_snapped.wav", fade_ms=0)
    (out_dir / "ranges.json").write_text(json.dumps({"precise": ranges, "snapped": snapped}))
    print(f"wrote test files to {out_dir}")


def compare(expected: Path, render: Path, ranges_json: Path, key: str) -> None:
    exp, sr = sf.read(str(expected), always_2d=True)
    got, sr2 = sf.read(str(render), always_2d=True)
    assert sr == sr2, f"sample rates differ: {sr} vs {sr2}"
    exp, got = exp.mean(axis=1), got.mean(axis=1)
    ranges = [tuple(r) for r in json.loads(ranges_json.read_text())[key]]
    print(f"expected length {len(exp)}  render length {len(got)}  diff {len(got) - len(exp)} samples")
    out = 0
    search = sr // 10  # ±100 ms
    win = sr // 4      # 250 ms probe
    worst = 0
    for i, (s, e) in enumerate(ranges):
        n = e - s
        for label, pos in (("start", out + min(sr // 50, n // 4)), ("end", out + n - min(sr // 50, n // 4) - win)):
            ref = exp[pos:pos + win]
            lo, hi = max(0, pos - search), min(len(got), pos + win + search)
            hay = got[lo:hi]
            if len(ref) < win or len(hay) < win:
                continue
            corr = np.correlate(hay, ref, mode="valid")
            best = int(np.argmax(corr)) + lo - pos
            worst = max(worst, abs(best))
            print(f"segment {i:2d} {label:5s}: offset {best:+6d} samples ({best / sr * 1000:+.2f} ms)")
        out += n
    print(f"WORST offset: {worst} samples ({worst / sr * 1000:.2f} ms)")


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        compare(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]),
                "snapped" if len(sys.argv) > 5 else "precise")
