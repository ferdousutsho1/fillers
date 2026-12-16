import io

import soundfile as sf

from textcut import media


def test_probe_wav(tone_wav):
    info = media.probe(tone_wav)
    assert info.sample_rate == 48000
    assert info.channels == 2
    assert abs(info.duration - 3.0) < 0.01
    assert info.total_samples == 144000
    assert info.has_video is False
    assert info.audio_codec == "pcm_s16le"


def test_probe_video(video_mp4):
    info = media.probe(video_mp4)
    assert info.has_video is True
    assert info.fps == 25.0
    assert info.video_codec == "h264"


def test_probe_path_with_spaces_and_unicode(tone_wav, copy_to):
    p = copy_to(tone_wav, "a b ü.wav")
    info = media.probe(p)
    assert info.path == str(p)
    assert info.sample_rate == 48000


def test_working_wav_reuses_pcm_source(tone_wav, tmp_path):
    info = media.probe(tone_wav)
    out = media.ensure_working_wav(tmp_path, info)
    assert out == tone_wav
    assert not (tmp_path / "cache").exists()


def test_working_wav_extracts_from_video(video_mp4, tmp_path):
    info = media.probe(video_mp4)
    out = media.ensure_working_wav(tmp_path, info)
    assert out == tmp_path / "cache" / "working.wav"
    data, sr = sf.read(out)
    assert sr == info.sample_rate


def test_working_wav_concurrent_requests_extract_once(video_mp4, tmp_path, monkeypatch):
    import threading
    info = media.probe(video_mp4)
    real_run, calls = media._run, []

    def counting_run(args):
        calls.append(args)
        return real_run(args)

    monkeypatch.setattr(media, "_run", counting_run)
    results, start = [], threading.Barrier(4)

    def worker():
        start.wait()
        results.append(media.ensure_working_wav(tmp_path, info))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1
    assert len(set(results)) == 1
    data, sr = sf.read(results[0])
    assert sr == info.sample_rate and len(data) > 0


def test_pcm_chunk_exact_length(tone_wav):
    blob = media.pcm_chunk(tone_wav, 1000, 49000)
    data, sr = sf.read(io.BytesIO(blob))
    assert sr == 48000
    assert data.shape == (48000, 2)


def test_peaks_shape(tone_wav):
    p = media.peaks(tone_wav, 0, 144000, 100)
    assert len(p) == 100
    assert all(lo <= hi for lo, hi in p)
    assert max(hi for _, hi in p) > 0.1  # ffmpeg sine amplitude is 1/8


def test_upload_audio_is_small_mono(tone_wav, tmp_path):
    out = media.make_upload_audio(tone_wav, tmp_path / "up.ogg")
    info = media.probe(out)
    assert info.channels == 1
    assert out.stat().st_size < tone_wav.stat().st_size / 5


def test_preview_not_needed_for_h264(video_mp4, tmp_path):
    assert media.ensure_preview(tmp_path, media.probe(video_mp4)) is None


def test_edited_peaks_matches_source_when_nothing_cut(tone_wav):
    from textcut.edits import PlanSeg
    plan = [PlanSeg(0, 3 * 48000)]
    assert media.edited_peaks(tone_wav, plan, 1000, 41000, 20) == media.peaks(tone_wav, 1000, 41000, 20)


def test_edited_peaks_muted_span_is_zero(tone_wav):
    from textcut.edits import PlanSeg
    plan = [PlanSeg(0, 24000), PlanSeg(24000, 48000, muted=True), PlanSeg(48000, 144000)]
    pk = media.edited_peaks(tone_wav, plan, 24000, 48000, 8)
    assert pk == [(0.0, 0.0)] * 8
    loud = media.edited_peaks(tone_wav, plan, 0, 24000, 4)
    assert all(hi > 0.05 for _, hi in loud)


def test_edited_peaks_skip_cut_audio(tone_wav):
    from textcut.edits import PlanSeg
    # output = [0, 1000) then [100000, 101000): bucket 1 must come from the second source range
    plan = [PlanSeg(0, 1000), PlanSeg(100000, 101000)]
    pk = media.edited_peaks(tone_wav, plan, 0, 2000, 2)
    assert pk[0] == media.peaks(tone_wav, 0, 1000, 1)[0]
    assert pk[1] == media.peaks(tone_wav, 100000, 101000, 1)[0]


def test_peaks_match_a_naive_min_max(tmp_path):
    import numpy as np
    rng = np.random.default_rng(7)
    data = rng.uniform(-1, 1, size=(10007, 2)).astype("float32")
    path = tmp_path / "r.wav"
    sf.write(str(path), data, 48000, subtype="FLOAT")
    mono = data.mean(axis=1)
    edges = np.linspace(123, 9900, 38).astype(np.int64)
    expect = [(float(mono[a:b].min()), float(mono[a:b].max())) for a, b in zip(edges, edges[1:])]
    got = media.peaks(path, 123, 9900, 37)
    assert np.allclose(got, expect, atol=1e-6)
