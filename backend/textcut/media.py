"""Media access via FFmpeg/ffprobe and soundfile. Never writes to the source file."""
from __future__ import annotations

import io
import json
import os
import subprocess
import threading
from fractions import Fraction
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from .models import MediaInfo

BROWSER_VIDEO_CODECS = {"h264", "vp9", "av1"}
_PCM_PREFIX = "pcm_"
_CREATE_NO_WINDOW = 0x08000000 if hasattr(subprocess, "STARTUPINFO") else 0


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, check=True, creationflags=_CREATE_NO_WINDOW)


def probe(path: Path) -> MediaInfo:
    path = Path(path)
    out = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    data = json.loads(out.stdout.decode("utf-8"))
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if audio is None:
        raise ValueError(f"No audio stream in {path.name}")
    sr = int(audio["sample_rate"])
    duration = float(audio.get("duration") or data["format"]["duration"])
    total = int(audio["duration_ts"]) if audio.get("duration_ts") and audio.get("time_base") == f"1/{sr}" \
        else round(duration * sr)
    fps = None
    if video is not None:
        fr = Fraction(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1")
        fps = round(float(fr), 3) if fr else None
    return MediaInfo(
        path=str(path),
        duration=duration,
        sample_rate=sr,
        channels=int(audio["channels"]),
        has_video=video is not None,
        fps=fps,
        video_codec=video["codec_name"] if video is not None else None,
        width=int(video["width"]) if video is not None and video.get("width") else None,
        height=int(video["height"]) if video is not None and video.get("height") else None,
        audio_codec=audio["codec_name"],
        total_samples=total,
    )


_build_locks: dict[str, threading.Lock] = {}
_build_locks_guard = threading.Lock()


def _build_lock(path: Path) -> threading.Lock:
    with _build_locks_guard:
        # abspath/normcase, not resolve(): on Windows resolve() can add a "\\?\" prefix for paths that
        # don't exist yet, giving two threads different keys for the same file.
        return _build_locks.setdefault(os.path.normcase(os.path.abspath(path)), threading.Lock())


def _build_once(out: Path, make: Callable[[Path], None]) -> Path:
    """Build a cache file exactly once even when several requests ask for it at the same time."""
    if out.exists():
        return out
    with _build_lock(out):
        if out.exists():  # another request finished it while we waited
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.stem + ".part" + out.suffix)
        tmp.unlink(missing_ok=True)
        make(tmp)
        tmp.replace(out)
    return out


def ensure_working_wav(project_dir: Path, info: MediaInfo) -> Path:
    """A PCM WAV of the audio at source rate/channels. Reuses a PCM WAV source directly."""
    src = Path(info.path)
    if not info.has_video and info.audio_codec.startswith(_PCM_PREFIX) and src.suffix.lower() == ".wav":
        return src
    return _build_once(Path(project_dir) / "cache" / "working.wav", lambda tmp: _run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0", "-vn",
         "-c:a", "pcm_s24le", "-ar", str(info.sample_rate), "-ac", str(info.channels), str(tmp)]))


def ensure_speech16k(project_dir: Path, info: MediaInfo) -> Path:
    """Mono 16 kHz PCM of the audio: what the word aligner reads, and where cut edges look for silence."""
    return _build_once(Path(project_dir) / "cache" / "speech16k.wav", lambda tmp: _run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(info.path), "-map", "0:a:0", "-vn",
         "-c:a", "pcm_s16le", "-ar", "16000", "-ac", "1", str(tmp)]))


def make_upload_audio(src: Path, out: Path) -> Path:
    """Mono 16 kHz Opus for API upload (small, plenty for speech recognition)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0", "-vn",
          "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "48k", str(out)])
    return out


def ensure_preview(project_dir: Path, info: MediaInfo) -> Path | None:
    """Browser-playable video-only copy, only when the source codec can't play in the browser."""
    if not info.has_video or info.video_codec in BROWSER_VIDEO_CODECS:
        return None
    return _build_once(Path(project_dir) / "cache" / "preview.mp4", lambda tmp: _run(
        ["ffmpeg", "-v", "error", "-y", "-i", info.path, "-an", "-vf", "scale=-2:720",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(tmp)]))


def _accumulate(data: np.ndarray, pos: int, edges: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> None:
    """Fold a block of mono samples at positions [pos, pos + len) into per-bucket min/max.

    Splits the block at bucket edges and reduces each piece with reduceat (one pass, no per-sample
    Python or ufunc.at work), which is what keeps a whole 90-minute waveform fast."""
    n = len(data)
    if n == 0:
        return
    buckets = len(lo)
    inner = edges[(edges > pos) & (edges < pos + n)] - pos
    starts = np.concatenate(([0], inner)).astype(np.int64)
    first = int(np.searchsorted(edges, pos, side="right") - 1)
    ids = np.clip(first + np.arange(len(starts)), 0, buckets - 1)
    np.minimum.at(lo, ids, np.minimum.reduceat(data, starts))
    np.maximum.at(hi, ids, np.maximum.reduceat(data, starts))


def edited_peaks(wav: Path, plan, out_start: int, out_end: int, buckets: int) -> list[tuple[float, float]]:
    """Min/max per bucket over output time [out_start, out_end) of an output plan (edits.PlanSeg list).
    Cut audio is skipped; muted parts stay (0, 0)."""
    buckets = max(1, int(buckets))
    out_end = max(out_start, out_end)
    edges = np.linspace(out_start, out_end, buckets + 1).astype(np.int64)
    lo = np.full(buckets, np.inf)
    hi = np.full(buckets, -np.inf)
    block = 1 << 20
    with sf.SoundFile(str(wav)) as f:
        out_pos = 0
        for seg in plan:
            seg_out_start, seg_out_end = out_pos, out_pos + (seg.end - seg.start)
            out_pos = seg_out_end
            if seg.muted or seg_out_end <= out_start or seg_out_start >= out_end:
                continue
            a = max(out_start, seg_out_start)
            b = min(out_end, seg_out_end, seg_out_start + max(0, f.frames - seg.start))
            if b <= a:
                continue
            src = seg.start + (a - seg_out_start)
            f.seek(src)
            pos = a
            while pos < b:
                m = min(block, b - pos)
                data = f.read(m, dtype="float32", always_2d=True).mean(axis=1)
                if len(data) == 0:
                    break
                _accumulate(data, pos, edges, lo, hi)
                pos += len(data)
    lo[np.isinf(lo)] = 0.0
    hi[np.isinf(hi)] = 0.0
    return [(float(x), float(y)) for x, y in zip(lo, hi)]


def peaks(wav: Path, start: int, end: int, buckets: int) -> list[tuple[float, float]]:
    """Min/max of the mono mix per bucket over [start, end)."""
    buckets = max(1, int(buckets))
    with sf.SoundFile(str(wav)) as f:
        start = max(0, min(start, f.frames))
        end = max(start, min(end, f.frames))
        n = end - start
        result: list[tuple[float, float]] = []
        if n == 0:
            return [(0.0, 0.0)] * buckets
        edges = np.linspace(start, end, buckets + 1).astype(np.int64)
        # Read in blocks to keep memory bounded on long ranges.
        block = 1 << 20
        f.seek(start)
        pos = start
        lo = np.full(buckets, np.inf)
        hi = np.full(buckets, -np.inf)
        while pos < end:
            m = min(block, end - pos)
            data = f.read(m, dtype="float32", always_2d=True).mean(axis=1)
            if len(data) == 0:
                break
            _accumulate(data, pos, edges, lo, hi)
            pos += len(data)
        lo[np.isinf(lo)] = 0.0
        hi[np.isinf(hi)] = 0.0
        result = [(float(a), float(b)) for a, b in zip(lo, hi)]
        return result


def pcm_chunk(wav: Path, start: int, end: int) -> bytes:
    """16-bit WAV bytes of samples [start, end) for the browser."""
    with sf.SoundFile(str(wav)) as f:
        start = max(0, min(start, f.frames))
        end = max(start, min(end, f.frames))
        f.seek(start)
        data = f.read(end - start, dtype="int16", always_2d=True)
        buf = io.BytesIO()
        sf.write(buf, data, f.samplerate, subtype="PCM_16", format="WAV")
        return buf.getvalue()
