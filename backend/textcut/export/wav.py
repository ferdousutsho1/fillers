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
