import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from test_api import env, flat_loudness, make_project  # noqa: F401  (fixtures)
from test_transcribe import wait
from textcut import media
from textcut.edits import PlanSeg
from textcut.export import video
from textcut.jobs import Cancelled, Job, JobStatus

SR = 48000


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


@pytest.fixture(scope="module")
def counted(tmp_path_factory) -> Path:
    """6 s at 25 fps where frame n is a flat grey of level 40 + n, so a decoded frame says which one it is."""
    out = tmp_path_factory.mktemp("v") / "counted.mp4"
    _ff("-f", "lavfi", "-i", "color=black:size=128x96:rate=25:duration=6,format=yuv420p,geq=lum='40+N':cb=128:cr=128",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
        "-c:v", "libx264", "-qp", "4", "-c:a", "aac", out)
    return out


def frame_numbers(path: Path, w=128, h=96) -> list[int]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"],
                         capture_output=True, check=True).stdout
    size = w * h * 3 // 2
    frames = np.frombuffer(raw, np.uint8).reshape(-1, size)[:, :w * h]
    return [round(float(f.mean())) - 40 for f in frames]


def test_picture_runs_whole_video_is_one_run():
    assert video.picture_runs([PlanSeg(0, 6 * SR)], SR, Fraction(25)) == [(0, 150)]


def test_picture_runs_never_repeat_and_never_drift():
    # 300 cuts at awkward, sub-frame positions, at an NTSC rate.
    rng = np.random.default_rng(1)
    plan, pos = [], 0
    for _ in range(300):
        n = int(rng.integers(300, 40000))
        plan.append(PlanSeg(pos, pos + n))
        pos += n + int(rng.integers(1, 20000))
    fps = Fraction(30000, 1001)
    runs = video.picture_runs(plan, SR, fps)
    src = [f for a, b in runs for f in range(a, b)]
    assert all(b > a for a, b in zip(src, src[1:]))
    total = sum(s.length for s in plan)
    assert abs(len(src) - total * fps / SR) <= 1
    starts = np.cumsum([0] + [s.length for s in plan])
    for k in range(0, len(src), 97):  # what is seen was filmed while what is heard was recorded
        mid = (k + 0.5) * SR / float(fps)
        i = int(np.searchsorted(starts, mid, side="right") - 1)
        if i >= len(plan):
            continue
        heard = plan[i].start + mid - starts[i]
        assert abs(heard - (src[k] + 0.5) * SR / float(fps)) <= SR / float(fps) / 2 + 1


def test_render_video_shows_exactly_the_kept_frames(counted, tmp_path):
    info = media.probe(counted)
    wav = media.ensure_working_wav(tmp_path, info)
    f = SR // 25
    plan = [PlanSeg(0, 20 * f), PlanSeg(50 * f, 60 * f, True), PlanSeg(60 * f, 75 * f), PlanSeg(101 * f, 120 * f)]
    seen = []
    out = video.render_video(info, wav, plan, tmp_path / "out.mp4", tmp_path / "tmp", lambda p, m: seen.append(p))
    want = [*range(0, 20), *range(50, 75), *range(101, 120)]
    got = frame_numbers(out)
    assert len(got) == len(want)
    assert all(abs(a - b) <= 1 for a, b in zip(got, want)), got
    done = media.probe(out)
    assert done.video_codec == "h264" and done.audio_codec == "aac" and done.fps == 25
    assert done.duration == pytest.approx(64 / 25, abs=0.03)
    assert seen and seen == sorted(seen)
    assert list(tmp_path.glob("*.part*")) == [] and list((tmp_path / "tmp").glob("*")) == []


def test_sound_lines_up_with_the_picture(tmp_path):
    """A beep that starts with a white flash still starts with it after cuts before it."""
    src = tmp_path / "flash.mp4"
    _ff("-f", "lavfi", "-i", "color=black:size=128x96:rate=25:duration=6,format=yuv420p,geq=lum='if(gte(N,100),235,16)':cb=128:cr=128",
        "-f", "lavfi", "-i", "aevalsrc='if(gte(t,4),0.5*sin(2*PI*1000*t),0)':s=48000:d=6",
        "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k", src)
    info = media.probe(src)
    plan = [PlanSeg(0, 31111), PlanSeg(61234, 99999), PlanSeg(120001, info.total_samples)]
    out = video.render_video(info, media.ensure_working_wav(tmp_path, info), plan, tmp_path / "o.mp4", tmp_path / "t")
    flash = next(i for i, v in enumerate(frame_numbers(out)) if v > 80) / 25
    _ff("-i", out, "-vn", tmp_path / "o.wav")
    y, sr = sf.read(tmp_path / "o.wav")
    y = y if y.ndim == 1 else y[:, 0]
    beep = int(np.argmax(np.abs(y) > 0.2)) / sr
    assert abs(flash - beep) <= 0.045


def test_sound_that_starts_later_than_the_picture(counted, tmp_path):
    late = tmp_path / "late.mkv"  # frame n is heard at (n - 10) / 25 on the sound's own clock
    _ff("-i", counted, "-itsoffset", "0.4", "-i", counted, "-map", "0:v", "-map", "1:a", "-c", "copy", late)
    info = media.probe(late)
    out = video.render_video(info, media.ensure_working_wav(tmp_path, info), [PlanSeg(SR, 2 * SR)],
                             tmp_path / "o.mp4", tmp_path / "t")
    got = frame_numbers(out)
    assert len(got) == 25 and abs(got[0] - 35) <= 1 and abs(got[-1] - 59) <= 1


def test_hundreds_of_cuts(counted, tmp_path):
    info = media.probe(counted)
    plan = [PlanSeg(i * 480, i * 480 + 300) for i in range(600)]
    out = video.render_video(info, media.ensure_working_wav(tmp_path, info), plan, tmp_path / "o.mp4", tmp_path / "t")
    assert media.probe(out).duration == pytest.approx(600 * 300 / SR, abs=0.05)


def test_cancel_leaves_nothing_behind(counted, tmp_path):
    info = media.probe(counted)
    job = Job(JobStatus(id="x", kind="export"))
    job.cancel_event.set()
    with pytest.raises(Cancelled):
        video.render_video(info, media.ensure_working_wav(tmp_path, info), [PlanSeg(0, SR)],
                           tmp_path / "o.mp4", tmp_path / "t", job.progress)
    assert not list(tmp_path.glob("o*")) and not list((tmp_path / "t").glob("*"))


def test_frame_rate_prefers_the_nominal_rate():
    assert video.frame_rate("30/1", "2987/100") == 30  # phone video with a wobbling rate
    assert video.frame_rate("90000/1", "25/1") == 25
    assert video.frame_rate("120/1", "120/1") == 120
    assert video.frame_rate("0/0", "24000/1001") == Fraction(24000, 1001)


def test_export_api_makes_the_video_as_a_job(env, video_mp4, tmp_path):
    client, app = env
    pid = make_project(client, app, video_mp4)
    client.post(f"/api/projects/{pid}/cut", json={"first_word": 1, "last_word": 1})
    out = tmp_path / "out"
    r = client.post(f"/api/projects/{pid}/export", json={"video": True, "srt": True, "out_dir": str(out)}).json()
    s = wait(app.state.textcut.jobs, r["job_id"], timeout=60)
    assert s.state == "done", s.message
    names = sorted(Path(f).suffix for f in s.result["files"])
    assert names == [".mp4", ".srt"]
    mp4 = next(f for f in s.result["files"] if f.endswith(".mp4"))
    assert media.probe(Path(mp4)).duration == pytest.approx(s.result["duration"], abs=0.05)


def test_export_api_refuses_video_for_audio(env, tone_wav, tmp_path):
    client, app = env
    pid = make_project(client, app, tone_wav)
    r = client.post(f"/api/projects/{pid}/export", json={"video": True, "out_dir": str(tmp_path)})
    assert r.status_code == 400 and "picture" in r.json()["detail"]
