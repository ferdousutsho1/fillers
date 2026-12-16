import re
import xml.etree.ElementTree as ET
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
import soundfile as sf

from textcut import media
from textcut.edits import frame_segments
from textcut.export import fcpxml, srt, txt, wav
from textcut.models import EditState, Project, Transcript, Word

SR = 48000


def project_for(path: Path) -> Project:
    info = media.probe(path)
    now = datetime.now()
    return Project(id="p1", name="Test", media=info, created=now, modified=now)


def tr(words):
    return Transcript(engine="test", model="t", words=words, speakers={"s0": "Joe", "s1": "Monica"})


def words3(speaker="s0"):
    return [
        Word(id=0, text="A", start=0.0, end=0.5, speaker=speaker),
        Word(id=1, text="um", start=0.8, end=1.1, speaker=speaker),
        Word(id=2, text="B", start=1.6, end=2.0, speaker=speaker),
    ]


# ---------- WAV ----------

def test_render_wav_exact_length(tone_wav, tmp_path):
    out = wav.render_wav(tone_wav, [(0, 48000), (96000, 120000)], tmp_path / "o.wav")
    i_src, i_out = sf.info(str(tone_wav)), sf.info(str(out))
    assert i_out.frames == 72000
    assert (i_out.samplerate, i_out.channels, i_out.subtype) == (i_src.samplerate, i_src.channels, i_src.subtype)


def test_render_wav_no_click(tone_wav, tmp_path):
    out = wav.render_wav(tone_wav, [(0, 48000), (96123, 120000)], tmp_path / "o.wav")
    data, _ = sf.read(str(out))
    join = 48000
    assert np.abs(data[join - 1:join + 1]).max() < 0.01


def test_render_wav_untouched_inside_ranges(tone_wav, tmp_path):
    out = wav.render_wav(tone_wav, [(0, 48000), (96000, 120000)], tmp_path / "o.wav")
    src, _ = sf.read(str(tone_wav))
    data, _ = sf.read(str(out))
    assert np.array_equal(data[1000:40000], src[1000:40000])


# ---------- FCPXML ----------

def _clips(root):
    return root.findall(".//spine/asset-clip")


def test_fcpxml_precise_uses_sample_rationals(tone_wav, tmp_path):
    p = project_for(tone_wav)
    out = fcpxml.write_fcpxml(p, [(48000, 96000), (100000, 120000)], "precise", 25.0, tmp_path / "t.fcpxml")
    root = ET.parse(out).getroot()
    assert root.tag == "fcpxml"
    clips = _clips(root)
    assert clips[0].get("start") == "48000/48000s"
    assert clips[0].get("duration") == "48000/48000s"
    assert clips[1].get("offset") == "48000/48000s"
    assert clips[1].get("duration") == "20000/48000s"


def test_fcpxml_snapped_frames(tone_wav, tmp_path):
    p = project_for(tone_wav)
    out = fcpxml.write_fcpxml(p, [(1000, 47000), (50000, 120000)], "snapped", 25.0, tmp_path / "t.fcpxml")
    root = ET.parse(out).getroot()
    frame = Fraction(100, 2500)
    for c in _clips(root):
        for attr in ("offset", "start", "duration"):
            v = Fraction(c.get(attr).rstrip("s"))
            assert (v / frame).denominator == 1, (attr, c.get(attr))


def test_fcpxml_path_with_spaces_unicode(tone_wav, copy_to, tmp_path):
    src = copy_to(tone_wav, "a b ü.wav")
    p = project_for(src)
    out = fcpxml.write_fcpxml(p, [(0, 48000)], "precise", 25.0, tmp_path / "t.fcpxml")
    rep = ET.parse(out).getroot().find(".//media-rep")
    url = rep.get("src")
    assert url.startswith("file:///")
    assert " " not in url
    assert Path(unquote(urlparse(url).path).lstrip("/")) == src


def test_fcpxml_frame_duration_ntsc(tone_wav, tmp_path):
    p = project_for(tone_wav)
    out = fcpxml.write_fcpxml(p, [(0, 48000)], "snapped", 29.97, tmp_path / "t.fcpxml")
    fmt = ET.parse(out).getroot().find(".//format")
    assert fmt.get("frameDuration") == "1001/30000s"


def test_fcpxml_video_precise_has_connected_audio(video_mp4, tmp_path):
    p = project_for(video_mp4)
    ranges = [(0, 30000), (40000, 90000), (100000, 140000)]
    out = fcpxml.write_fcpxml(p, ranges, "precise", 25.0, tmp_path / "v.fcpxml")
    root = ET.parse(out).getroot()
    vids = _clips(root)
    segs = [s for s in frame_segments(ranges, SR, 25.0) if s.frames > 0]
    assert len(vids) == len(segs)
    assert all(v.get("srcEnable") == "video" for v in vids)
    audios = root.findall(".//spine/asset-clip/asset-clip")
    assert len(audios) == len(ranges)
    assert all(a.get("lane") == "-1" and a.get("srcEnable") == "audio" for a in audios)
    assert audios[1].get("duration") == "50000/48000s"


# ---------- SRT ----------

def _srt_blocks(path):
    return [b for b in Path(path).read_text(encoding="utf-8").strip().split("\n\n") if b]


def test_srt_maps_through_cuts(tmp_path):
    cut_start, cut_end = round(0.8 * SR), round(1.57 * SR)
    ranges = [(0, cut_start), (cut_end, 2 * SR)]
    out = srt.write_srt(tr(words3()), ranges, SR, tmp_path / "s.srt",
                        words_per_caption=1, max_chars=42, speaker_names=False)
    blocks = _srt_blocks(out)
    assert len(blocks) == 2
    assert "um" not in out.read_text(encoding="utf-8")
    expected = 1.6 - (cut_end - cut_start) / SR
    m = re.search(r"(\d\d):(\d\d):(\d\d),(\d\d\d) -->", blocks[1])
    secs = int(m[3]) + int(m[4]) / 1000
    assert abs(secs - expected) < 0.0015


def test_srt_one_word_per_caption(tmp_path):
    out = srt.write_srt(tr(words3()), [(0, 2 * SR)], SR, tmp_path / "s.srt",
                        words_per_caption=1, max_chars=42, speaker_names=False)
    assert len(_srt_blocks(out)) == 3


def test_srt_groups_words(tmp_path):
    out = srt.write_srt(tr(words3()), [(0, 2 * SR)], SR, tmp_path / "s.srt",
                        words_per_caption=6, max_chars=42, speaker_names=False)
    blocks = _srt_blocks(out)
    assert len(blocks) == 1
    assert blocks[0].splitlines()[2] == "A um B"


def test_srt_uses_corrections(tmp_path):
    ws = words3()
    ws[2] = ws[2].model_copy(update={"corrected": "Monica"})
    out = srt.write_srt(tr(ws), [(0, 2 * SR)], SR, tmp_path / "s.srt",
                        words_per_caption=6, max_chars=42, speaker_names=False)
    assert "Monica" in out.read_text(encoding="utf-8")
    assert " B" not in out.read_text(encoding="utf-8")


def test_srt_breaks_on_speaker_and_names(tmp_path):
    ws = words3()
    ws[2] = ws[2].model_copy(update={"speaker": "s1"})
    out = srt.write_srt(tr(ws), [(0, 2 * SR)], SR, tmp_path / "s.srt",
                        words_per_caption=6, max_chars=42, speaker_names=True)
    blocks = _srt_blocks(out)
    assert len(blocks) == 2
    assert blocks[0].splitlines()[2].startswith("Joe: ")
    assert blocks[1].splitlines()[2].startswith("Monica: ")


def test_srt_wraps_long_lines(tmp_path):
    ws = [Word(id=i, text="word%02d" % i, start=i * 0.3, end=i * 0.3 + 0.25, speaker="s0") for i in range(12)]
    out = srt.write_srt(tr(ws), [(0, 5 * SR)], SR, tmp_path / "s.srt",
                        words_per_caption=12, max_chars=20, speaker_names=False)
    for b in _srt_blocks(out):
        lines = b.splitlines()[2:]
        assert len(lines) <= 2
        assert all(len(l) <= 20 for l in lines)


# ---------- TXT ----------

def test_txt_paragraphs_without_deleted(tmp_path):
    ws = words3()
    ws[2] = ws[2].model_copy(update={"speaker": "s1"})
    ranges = [(0, round(0.8 * SR)), (round(1.57 * SR), 2 * SR)]
    out = txt.write_txt(tr(ws), ranges, SR, tmp_path / "t.txt")
    assert out.read_text(encoding="utf-8").strip() == "Joe: A\n\nMonica: B"


# ---------- render_plan (cut styles) ----------
from textcut.edits import PlanSeg  # noqa: E402


def _dc(path, n=48000, value=0.5):
    sf.write(str(path), np.full((n, 1), value, dtype="float32"), 48000, subtype="FLOAT")
    return path


def test_plain_plan_renders_identically(tone_wav, tmp_path):
    ranges = [(0, 48000), (96123, 120000), (130000, 140000)]
    a = wav.render_wav(tone_wav, ranges, tmp_path / "a.wav")
    b = wav.render_plan(tone_wav, [PlanSeg(s, e) for s, e in ranges], tmp_path / "b.wav")
    assert a.read_bytes() == b.read_bytes()


def test_silence_segment_is_zero_and_length_kept(tone_wav, tmp_path):
    plan = [PlanSeg(0, 24000), PlanSeg(24000, 36000, muted=True), PlanSeg(36000, 72000)]
    out = wav.render_plan(tone_wav, plan, tmp_path / "s.wav")
    data, sr = sf.read(str(out), always_2d=True)
    assert len(data) == 72000
    assert np.all(data[24000:36000] == 0)
    assert np.abs(data[20000:23800]).max() > 0.1


def test_crossfade_keeps_length_and_is_continuous(tmp_path):
    src = _dc(tmp_path / "dc.wav")
    n = 960  # 20 ms
    plan = [PlanSeg(0, 20000, fade_out=n), PlanSeg(30000, 48000, fade_in=n)]
    out = wav.render_plan(src, plan, tmp_path / "x.wav")
    data, _ = sf.read(str(out), always_2d=True)
    assert len(data) == 38000
    join = data[20000 - 2000:20000 + 2000, 0]
    assert join.min() >= 0.49  # no dip or gap at the join
    assert join.max() <= 0.5 * np.sqrt(2) + 1e-3  # equal-power on identical signals peaks at sqrt(2)


def test_crossfade_handles_clamped_at_file_edges(tmp_path):
    src = _dc(tmp_path / "dc.wav", n=10000)
    plan = [PlanSeg(0, 9990, fade_out=10), PlanSeg(9995, 10000, fade_in=10)]
    out = wav.render_plan(src, plan, tmp_path / "e.wav")
    data, _ = sf.read(str(out), always_2d=True)
    assert len(data) == 9995 and np.isfinite(data).all()


def test_srt_with_silence_keeps_later_timing(tmp_path):
    # words3: A 0-0.5, um 0.8-1.1, B 1.6-2.0. Silence over "um": B keeps its source time, um disappears.
    plan = [PlanSeg(0, round(0.8 * SR)), PlanSeg(round(0.8 * SR), round(1.1 * SR), muted=True),
            PlanSeg(round(1.1 * SR), 2 * SR)]
    out = srt.write_srt(tr(words3()), plan, SR, tmp_path / "s.srt",
                        words_per_caption=1, max_chars=42, speaker_names=False)
    text = out.read_text(encoding="utf-8")
    assert "um" not in text
    assert "00:00:01,600 --> 00:00:02,000\nB" in text


def test_srt_all_plain_plan_matches_ranges(tmp_path):
    ranges = [(0, round(0.8 * SR)), (round(1.6 * SR), 2 * SR)]
    a = srt.write_srt(tr(words3()), ranges, SR, tmp_path / "a.srt", words_per_caption=2, max_chars=42,
                      speaker_names=False).read_text(encoding="utf-8")
    b = srt.write_srt(tr(words3()), [PlanSeg(s, e) for s, e in ranges], SR, tmp_path / "b.srt",
                      words_per_caption=2, max_chars=42, speaker_names=False).read_text(encoding="utf-8")
    assert a == b


def test_snap_plan_plain_equals_snap_ranges():
    from textcut.edits import snap_plan, snap_ranges
    ranges = [(1000, 47000), (47500, 90000), (100123, 140000)]
    got = [(s.start, s.end) for s in snap_plan([PlanSeg(s, e) for s, e in ranges], SR, 25.0, 144000)]
    assert got == snap_ranges(ranges, SR, 25.0, total=144000)


def test_snap_plan_shared_boundaries():
    from textcut.edits import snap_plan
    spf = SR // 25  # 1920
    plan = [PlanSeg(1000, 50000), PlanSeg(50000, 60500, muted=True), PlanSeg(60500, 100000)]
    snapped = snap_plan(plan, SR, 25.0, 144000)
    assert [s.muted for s in snapped] == [False, True, False]
    for a, b in zip(snapped, snapped[1:]):
        assert a.end == b.start  # still contiguous
    assert all(s.start % spf == 0 for s in snapped)
    assert snapped[0].start == 0 and snapped[-1].end == 53 * spf  # outer edges round outward


# ---------- FCPXML from the output plan ----------

def _mono_tone(tmp_path):
    import subprocess
    p = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                    "-c:a", "pcm_s16le", str(p)], check=True)
    return p


def _golden_project(path):
    return Project(id="x", name="golden", media=media.probe(path), created=datetime(2026, 1, 1),
                   modified=datetime(2026, 1, 1))


def test_fcpxml_plain_plan_unchanged(tmp_path):
    p = _golden_project(_mono_tone(tmp_path))
    plan = [PlanSeg(1000, 47000), PlanSeg(50000, 120000), PlanSeg(121000, 144000)]
    out = fcpxml.write_fcpxml(p, plan, "snapped", 25.0, tmp_path / "g.fcpxml")
    got = re.sub(r'src="[^"]*"', 'src="MEDIA"', out.read_text(encoding="utf-8"))
    golden = (Path(__file__).parent / "data" / "fcpxml_plain_snapped_golden.fcpxml").read_text(encoding="utf-8")
    assert got == golden


def test_fcpxml_silence_clip_has_adjust_volume(tone_wav, tmp_path):
    from textcut.edits import plan_length, snap_plan
    p = project_for(tone_wav)
    plan = [PlanSeg(0, 48000), PlanSeg(48000, 72000, muted=True), PlanSeg(72000, 144000)]
    out = fcpxml.write_fcpxml(p, plan, "snapped", 25.0, tmp_path / "s.fcpxml")
    clips = _clips(ET.parse(out).getroot())
    vols = [c.find("adjust-volume") for c in clips]
    assert [v is not None for v in vols] == [False, True, False]
    assert vols[1].get("amount") == "-96dB"
    frames = sum(Fraction(c.get("duration").rstrip("s")) for c in clips) / Fraction(100, 2500)
    assert frames == plan_length(snap_plan(plan, 48000, 25.0, 144000)) / 1920


def test_fcpxml_crossfade_written_plain(tone_wav, tmp_path):
    p = project_for(tone_wav)
    plan = [PlanSeg(0, 48000, fade_out=960), PlanSeg(72000, 144000, fade_in=960)]
    out = fcpxml.write_fcpxml(p, plan, "snapped", 25.0, tmp_path / "x.fcpxml")
    root = ET.parse(out).getroot()
    assert len(_clips(root)) == 2
    assert root.find(".//transition") is None and root.find(".//adjust-volume") is None


def test_snap_plan_gap_never_mutes_kept_audio():
    # A 55 ms gap over a 3000-sample cut: the kept audio from 51000 must start on or before 51000,
    # with the muted clip trimmed to meet it (the review's case: it used to start at 51840).
    from textcut.edits import snap_plan
    plan = [PlanSeg(0, 48000), PlanSeg(48000, 50640, muted=True), PlanSeg(51000, 100000)]
    snapped = snap_plan(plan, SR, 25.0, 144000)
    kept_after = [s for s in snapped if not s.muted and s.end > 51000][0]
    assert kept_after.start <= 51000
    muted = [s for s in snapped if s.muted]
    assert muted and muted[0].end == kept_after.start


def test_snap_plan_tiny_gap_between_kept_pieces_merges_cleanly():
    from textcut.edits import snap_plan
    # a 1-sample muted gap swallowed by snapping: the two kept pieces must not overlap
    plan = [PlanSeg(0, 48000), PlanSeg(48000, 48001, muted=True), PlanSeg(48500, 100000)]
    snapped = snap_plan(plan, SR, 25.0, 144000)
    for a, b in zip(snapped, snapped[1:]):
        assert a.end <= b.start
    assert all(s.end > s.start for s in snapped)
