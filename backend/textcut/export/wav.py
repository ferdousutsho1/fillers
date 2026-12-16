"""Sample-accurate cut audio render."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

BLOCK = 1 << 20


def render_wav(src_wav: Path, ranges: list[tuple[int, int]], out: Path, fade_ms: float = 2.0) -> Path:
    """Concatenate kept ranges at the source's rate, channels and bit depth.

    Each join gets a short fade-out/fade-in *inside* the kept audio (no overlap),
    so the output length is exactly the sum of the range lengths and stays in sync
    with the SRT and the timeline.
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part" + out.suffix)
    with sf.SoundFile(str(src_wav)) as src:
        sr = src.samplerate
        fade_n = max(0, round(fade_ms * sr / 1000))
        with sf.SoundFile(str(tmp), "w", samplerate=sr, channels=src.channels,
                          subtype=src.subtype, format="WAV") as dst:
            last = len(ranges) - 1
            for i, (s, e) in enumerate(ranges):
                s, e = max(0, s), min(e, src.frames)
                if e <= s:
                    continue
                n = e - s
                f = min(fade_n, n // 2)
                fade_in = f if i > 0 else 0
                fade_out = f if i < last else 0
                src.seek(s)
                pos = 0
                while pos < n:
                    m = min(BLOCK, n - pos)
                    data = src.read(m, dtype="float64", always_2d=True)
                    if fade_in and pos < fade_in:
                        k = min(fade_in - pos, len(data))
                        ramp = (np.arange(pos, pos + k) + 1) / (fade_in + 1)
                        data[:k] *= ramp[:, None]
                    if fade_out and pos + len(data) > n - fade_out:
                        a = max(0, n - fade_out - pos)
                        idx = np.arange(pos + a, pos + len(data))
                        ramp = (n - idx) / (fade_out + 1)
                        data[a:] *= ramp[:, None]
                    dst.write(data)
                    pos += len(data)
    tmp.replace(out)
    return out


def _read(src: sf.SoundFile, start: int, n: int) -> np.ndarray:
    """n frames from `start`, zero-padded outside the file."""
    out = np.zeros((n, src.channels), dtype="float64")
    a, b = max(0, start), min(src.frames, start + n)
    if b > a:
        src.seek(a)
        out[a - start:b - start] = src.read(b - a, dtype="float64", always_2d=True)
    return out


def render_plan(src_wav: Path, plan: list, out: Path, fade_ms: float = 2.0) -> Path:
    """Render an output plan (edits.PlanSeg list): kept audio, muted parts as silence, crossfades.

    Plain joins get the same short inner fades as render_wav (an all-plain plan renders identically).
    A crossfade of N samples mixes the outgoing side (its last N - N//2 samples plus N//2 borrowed from
    the cut after it) with the incoming side (N - N//2 borrowed from the cut before it plus its first
    N//2), with equal-power curves, so the output length equals the plan's length.
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part" + out.suffix)
    segs = [s for s in plan if s.end > s.start]
    with sf.SoundFile(str(src_wav)) as src:
        sr, ch = src.samplerate, src.channels
        fade_n = max(0, round(fade_ms * sr / 1000))
        last = len(segs) - 1
        with sf.SoundFile(str(tmp), "w", samplerate=sr, channels=ch, subtype=src.subtype, format="WAV") as dst:
            for i, seg in enumerate(segs):
                n_seg = seg.end - seg.start
                if seg.muted:
                    left = n_seg
                    while left > 0:
                        m = min(BLOCK, left)
                        dst.write(np.zeros((m, ch)))
                        left -= m
                    continue
                # Parts of this segment produced inside crossfade blocks instead of its body.
                head = seg.fade_in // 2 if (seg.fade_in and i > 0) else 0
                tail = seg.fade_out - seg.fade_out // 2 if (seg.fade_out and i < last) else 0
                body_s, body_e = seg.start + head, seg.end - tail
                n = body_e - body_s
                f = min(fade_n, n_seg // 2)
                fade_in = f if (i > 0 and not seg.fade_in) else 0
                fade_out = f if (i < last and not seg.fade_out) else 0
                pos = 0
                while pos < n:
                    m = min(BLOCK, n - pos)
                    data = _read(src, body_s + pos, m)
                    if fade_in and pos < fade_in:
                        k = min(fade_in - pos, len(data))
                        data[:k] *= ((np.arange(pos, pos + k) + 1) / (fade_in + 1))[:, None]
                    if fade_out and pos + len(data) > n - fade_out:
                        a = max(0, n - fade_out - pos)
                        idx = np.arange(pos + a, pos + len(data))
                        data[a:] *= ((n - idx) / (fade_out + 1))[:, None]
                    dst.write(data)
                    pos += len(data)
                if seg.fade_out and i < last:
                    nxt = segs[i + 1]
                    N = seg.fade_out
                    h_out, h_in = N // 2, N - N // 2
                    t = (np.arange(N) + 0.5) / N
                    outgoing = _read(src, seg.end - h_in, N) * np.cos(t * np.pi / 2)[:, None]
                    incoming = _read(src, nxt.start - h_in, N) * np.sin(t * np.pi / 2)[:, None]
                    dst.write(outgoing + incoming)
    tmp.replace(out)
    return out
