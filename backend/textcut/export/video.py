"""Cut video render: the edit as one finished MP4.

The sound is the same sample-accurate render as the WAV export. The picture is re-encoded, showing for every
output frame the source frame that was filmed at the moment being heard, so picture and sound never drift,
however many cuts there are.
"""
from __future__ import annotations

import functools
import json
import math
import re
import subprocess
import threading
from fractions import Fraction
from pathlib import Path
from typing import Callable

from ..edits import as_plan, plan_length
from ..jobs import UserError
from ..media import _CREATE_NO_WINDOW, _run
from ..models import MediaInfo
from .wav import render_plan

Progress = Callable[[float, str], None]


def frame_rate(nominal: str, average: str) -> Fraction:
    """The constant rate to export at. Phones record at a slightly wobbling rate: use the nominal one."""
    def parse(s: str) -> Fraction:
        try:
            return Fraction(s)
        except (ValueError, ZeroDivisionError):
            return Fraction(0)
    r, avg = parse(nominal), parse(average)
    return r if 0 < r <= 61 else (avg or Fraction(25))


def picture_runs(plan, sr: int, fps: Fraction) -> list[tuple[int, int]]:
    """Source frames [a, b) to show, in order. Output frame k shows what was filmed at the moment heard in
    the middle of k. Source time never runs slower than output time, so no frame is ever needed twice."""
    segs = [s for s in as_plan(plan) if s.end > s.start]
    n = max(1, round(Fraction(plan_length(segs)) * fps / sr)) if segs else 0
    runs: list[list[int]] = []
    i, before = 0, 0  # current segment and the output samples before it
    for k in range(n):
        t = Fraction(2 * k + 1, 2) * sr / fps
        while i < len(segs) - 1 and t >= before + segs[i].length:
            before += segs[i].length
            i += 1
        f = math.floor((segs[i].start + t - before) * fps / sr)
        if runs and f == runs[-1][1]:
            runs[-1][1] += 1
        else:
            runs.append([f, f + 1])
    return [(a, b) for a, b in runs]


def _select_expr(runs: list[tuple[int, int]]) -> str:
    """1 for frames in a run. Halved at every step, so a thousand cuts cost about ten comparisons a frame."""
    if len(runs) == 1:
        a, b = runs[0]
        return f"gte(n,{a})*lt(n,{b})"
    m = len(runs) // 2
    return f"if(lt(n,{runs[m][0]}),{_select_expr(runs[:m])},{_select_expr(runs[m:])})"


@functools.lru_cache(maxsize=None)
def _works(encoder: str) -> bool:
    try:
        _run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=320x240:rate=25:duration=0.2",
              "-pix_fmt", "yuv420p", "-c:v", encoder, "-f", "null", "-"])
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


def _encoders(ten_bit: bool) -> list[list[str]]:
    """High quality, on the graphics card first when there is one (it can still refuse a clip, e.g. for its
    size, so the processor is always the fallback). 10-bit footage stays 10-bit (HEVC)."""
    gpu = "hevc_nvenc" if ten_bit else "h264_nvenc"
    out = []
    if _works(gpu):
        out.append(["-c:v", gpu, "-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0",
                    *(["-profile:v", "main10", "-pix_fmt", "p010le", "-tag:v", "hvc1"] if ten_bit
                      else ["-pix_fmt", "yuv420p"])])
    out.append(["-c:v", "libx265", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p10le",
                "-x265-params", "log-level=error", "-tag:v", "hvc1"] if ten_bit
               else ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"])
    return out


def _encode(args: list[str], frames: int, on_progress: Progress) -> str | None:
    """Run ffmpeg. Returns None when it worked, else what went wrong."""
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_CREATE_NO_WINDOW)
    errors: list[bytes] = []
    reader = threading.Thread(target=lambda: errors.append(proc.stderr.read()), daemon=True)
    reader.start()
    try:
        on_progress(0.03, "Rendering the video…")
        for line in proc.stdout:
            if line.startswith(b"frame="):
                n = min(frames, int(line[6:].strip() or 0))
                on_progress(0.03 + 0.96 * n / frames, "Rendering the video…")
        code = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        reader.join(timeout=5)
    if code == 0:
        return None
    lines = b"".join(errors).decode("utf-8", "replace").strip().splitlines()
    return lines[0] if lines else "unknown error"


def _streams(path: str) -> tuple[dict, float]:
    """(the video stream, how much later than the file's start its sound starts, in seconds)."""
    data = json.loads(_run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]).stdout)
    v = next(s for s in data["streams"] if s.get("codec_type") == "video"
             and not s.get("disposition", {}).get("attached_pic"))
    a = next(s for s in data["streams"] if s.get("codec_type") == "audio")
    return v, float(a.get("start_time") or 0) - float(data["format"].get("start_time") or 0)


def render_video(info: MediaInfo, working_wav: Path, plan, out: Path, tmp_dir: Path,
                 on_progress: Progress = lambda f, m: None) -> Path:
    """`on_progress` may raise to stop the render; nothing half-finished is left behind."""
    plan = as_plan(plan)
    out, tmp_dir = Path(out), Path(tmp_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    v, audio_start = _streams(info.path)
    fps = frame_rate(v.get("r_frame_rate", ""), v.get("avg_frame_rate", ""))
    runs = picture_runs(plan, info.sample_rate, fps)
    if not runs:
        raise UserError("Everything is cut, so there's no video to export.")
    frames = sum(b - a for a, b in runs)
    rate = f"{fps.numerator}/{fps.denominator}"
    pix = v.get("pix_fmt") or ""
    wav, graph = tmp_dir / f"{out.stem}.audio.wav", tmp_dir / f"{out.stem}.filter.txt"
    part = out.with_name(out.stem + ".part.mp4")
    try:
        on_progress(0.0, "Rendering the sound…")
        render_plan(working_wav, plan, wav)
        # Number the frames on the sound's clock at a constant rate, keep the wanted ones, close the gaps.
        graph.write_text(
            f"[0:{v['index']}]setpts=PTS-({audio_start:.6f})/TB,fps=fps={rate}:start_time=0,"
            f"select='{_select_expr(runs)}',setpts=N/({rate})/TB,"
            "crop=trunc(iw/2)*2:trunc(ih/2)*2[v]", encoding="utf-8")
        error = None
        for encoder in _encoders(bool(re.search(r"(10|12|16)[lb]e$", pix))):
            error = _encode(
                ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", info.path, "-i", str(wav),
                 "-/filter_complex", str(graph), "-map", "[v]", "-map", "1:a:0", "-r", rate,
                 "-frames:v", str(frames), *encoder, "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart",
                 "-progress", "pipe:1", "-stats_period", "0.25", str(part)], frames, on_progress)
            if error is None:
                break
        if error is not None:
            raise UserError(f"The video couldn't be rendered: {error}")
        part.replace(out)
    finally:
        for f in (wav, graph, part):
            f.unlink(missing_ok=True)
    return out
