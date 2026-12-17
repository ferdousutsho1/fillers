"""Where the audio is quietest: so a cut lands in the silence between words, never on a word's tail.

Word timings, even from a forced aligner, put a word's edge at the end of its last phone; the
breath, the ring of an "s" or the room's echo can run on for tens of milliseconds after that. A cut
placed exactly on the edge clips them, which is the "harsh" sound of a careless edit. Each cut edge
is moved to the quietest moment in a small window around where it would have gone.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

FRAME_S = 0.005  # one loudness value per 5 ms
TIE_DB = 1.5     # frames this close to the quietest count as equally quiet; take the one nearest the target


def envelope(x: np.ndarray, sr: int) -> np.ndarray:
    """Loudness in dB of each 5 ms frame of a mono signal."""
    hop = max(1, int(round(sr * FRAME_S)))
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = np.asarray(x[: n * hop], dtype=np.float32).reshape(n, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return (20.0 * np.log10(rms + 1e-9)).astype(np.float32)


def quietest(env: np.ndarray, lo: float, hi: float, target: float) -> float:
    """The time in [lo, hi] (seconds) where the audio is quietest, nearest to `target` among ties.

    Returns `target` clamped to the window when the envelope doesn't cover it.
    """
    if hi < lo:
        lo, hi = hi, lo
    a, b = int(np.floor(lo / FRAME_S)), int(np.ceil(hi / FRAME_S))
    a, b = max(a, 0), min(b, len(env))
    if b <= a:
        return min(max(target, lo), hi)
    seg = env[a:b]
    floor = seg.min() + TIE_DB
    k = min(max(int(target / FRAME_S), a), b - 1)
    if lo <= target <= hi and env[k] <= floor:  # already quiet where it was going: don't move it
        return min(max(target, lo), hi)
    cand = np.nonzero(seg <= floor)[0]
    times = (a + cand + 0.5) * FRAME_S
    t = float(times[np.argmin(np.abs(times - target))])
    return min(max(t, lo), hi)


def sound_span(env: np.ndarray, lo: float, hi: float, drop_db: float = 20.0) -> tuple[float, float]:
    """Where the sound in [lo, hi] begins and ends: the first and last frames within `drop_db` of its
    loudest. (lo, hi) when there's nothing louder than the rest."""
    a, b = max(int(round(lo / FRAME_S)), 0), min(int(round(hi / FRAME_S)), len(env))
    if b <= a:
        return lo, hi
    seg = env[a:b]
    if float(seg.max() - seg.min()) < drop_db:
        return lo, hi
    loud = np.nonzero(seg >= seg.max() - drop_db)[0]
    return (a + loud[0]) * FRAME_S, (a + loud[-1] + 1) * FRAME_S


def load_envelope(wav16k: Path, cache: Path) -> np.ndarray:
    """The envelope of a 16 kHz mono WAV, cached next to it."""
    cache = Path(cache)
    if cache.exists() and cache.stat().st_mtime >= Path(wav16k).stat().st_mtime:
        return np.load(cache)
    import soundfile as sf
    x, sr = sf.read(str(wav16k), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    env = envelope(x, sr)
    tmp = cache.with_suffix(".tmp.npy")
    np.save(tmp, env)
    tmp.replace(cache)
    return env
