import os
import time
from pathlib import Path

from textcut.locate import candidate_roots, find_file


def _make(path: Path, size: int, mtime: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (mtime, mtime))
    return path


MTIME = 1_765_000_000.0


def test_finds_file_by_name_size_and_date(tmp_path):
    f = _make(tmp_path / "shoot" / "day 2" / "Interview.wav", 1234, MTIME)
    assert find_file("Interview.wav", 1234, MTIME * 1000, [tmp_path]) == f


def test_ignores_same_name_with_other_size_or_date(tmp_path):
    _make(tmp_path / "a" / "Interview.wav", 999, MTIME)
    _make(tmp_path / "b" / "Interview.wav", 1234, MTIME - 3600)
    right = _make(tmp_path / "c" / "Interview.wav", 1234, MTIME)
    assert find_file("Interview.wav", 1234, MTIME * 1000, [tmp_path]) == right


def test_date_allows_two_seconds_of_rounding(tmp_path):
    f = _make(tmp_path / "Interview.wav", 10, MTIME + 1.5)  # FAT/exFAT drives keep 2 s steps
    assert find_file("Interview.wav", 10, MTIME * 1000, [tmp_path]) == f


def test_name_match_ignores_case(tmp_path):
    f = _make(tmp_path / "INTERVIEW.WAV", 10, MTIME)
    assert find_file("interview.wav", 10, MTIME * 1000, [tmp_path]) == f


def test_skips_tool_and_system_folders(tmp_path):
    _make(tmp_path / "node_modules" / "x" / "Interview.wav", 10, MTIME)
    _make(tmp_path / "$Recycle.Bin" / "Interview.wav", 10, MTIME)
    assert find_file("Interview.wav", 10, MTIME * 1000, [tmp_path]) is None


def test_earlier_roots_win_and_missing_roots_are_fine(tmp_path):
    first = _make(tmp_path / "recent" / "Interview.wav", 10, MTIME)
    _make(tmp_path / "other" / "Interview.wav", 10, MTIME)
    roots = [tmp_path / "gone", tmp_path / "recent", tmp_path]
    assert find_file("Interview.wav", 10, MTIME * 1000, roots) == first


def test_shallow_file_on_a_later_drive_beats_a_deep_earlier_drive(tmp_path):
    """Drives are searched level by level together, so G:\\Projects\\x.wav isn't stuck behind all of C:."""
    c, g = tmp_path / "C", tmp_path / "G"
    deep = c
    for i in range(6):
        deep = deep / f"level{i}"
    _make(deep / "Interview.wav", 10, MTIME)
    shallow = _make(g / "Projects" / "Interview.wav", 10, MTIME)
    assert find_file("Interview.wav", 10, MTIME * 1000, [c, g]) == shallow


def test_gives_up_at_the_deadline(tmp_path):
    for i in range(50):
        (tmp_path / f"d{i}").mkdir()
    started = time.monotonic()
    assert find_file("nothing.wav", 10, MTIME * 1000, [tmp_path], time_limit=0.0) is None
    assert time.monotonic() - started < 1.0


def test_candidate_roots_put_recent_folders_first(tmp_path):
    media = tmp_path / "Projects" / "Show" / "ep1.wav"
    home = tmp_path / "home"
    (home / "Videos").mkdir(parents=True)
    roots = candidate_roots([media], home, drives=[tmp_path])
    assert roots[0] == media.parent
    assert roots.index(media.parent.parent) < roots.index(home / "Videos") < roots.index(tmp_path)
    assert len(roots) == len(set(roots))
