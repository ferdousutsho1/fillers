import numpy as np

from textcut.quiet import FRAME_S, envelope, quietest


def test_target_on_the_window_edge_stays_when_quiet():
    env = np.full(400, -80.0, dtype=np.float32)
    assert quietest(env, 0.58, 0.7, 0.7) == 0.7
    assert quietest(env, 0.7, 0.8, 0.7) == 0.7


def test_moves_to_the_quiet_part_nearest_the_target():
    env = np.full(400, -20.0, dtype=np.float32)
    env[round(0.30 / FRAME_S):round(0.34 / FRAME_S)] = -80.0
    env[round(0.50 / FRAME_S):round(0.52 / FRAME_S)] = -80.0
    t = quietest(env, 0.25, 0.55, 0.45)
    assert 0.50 <= t <= 0.52


def test_envelope_of_silence_and_tone():
    sr = 16000
    x = np.concatenate([np.zeros(sr // 10), 0.5 * np.sin(np.arange(sr // 10) * 2 * np.pi * 400 / sr)])
    e = envelope(x.astype(np.float32), sr)
    assert len(e) == 40 and e[:20].max() < -100 and e[20:].min() > -12


def test_sound_span_skips_quiet_edges():
    from textcut.quiet import sound_span
    env = np.full(400, -80.0, dtype=np.float32)
    env[round(0.30 / FRAME_S):round(0.60 / FRAME_S)] = -20.0
    on, off = sound_span(env, 0.2, 0.9)
    assert abs(on - 0.30) < 1e-9 and abs(off - 0.60) < 1e-9
    assert sound_span(np.full(400, -80.0, dtype=np.float32), 0.2, 0.9) == (0.2, 0.9)
