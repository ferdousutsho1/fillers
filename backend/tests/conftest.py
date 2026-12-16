import shutil
import subprocess
from pathlib import Path

import pytest

SAMPLE = Path(__file__).resolve().parents[2] / "Test File" / "sample.wav"


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def fixtures_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("fixtures")
    # 3 s stereo 48 kHz 16-bit tone (440 Hz left, 660 Hz right)
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
            "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=3",
            "-filter_complex", "[0][1]amerge=inputs=2", "-c:a", "pcm_s16le", str(d / "tone.wav"))
    # 3 s 25 fps H.264 video with AAC audio
    _ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=3",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / "video.mp4"))
    return d


@pytest.fixture
def tone_wav(fixtures_dir) -> Path:
    return fixtures_dir / "tone.wav"


@pytest.fixture
def video_mp4(fixtures_dir) -> Path:
    return fixtures_dir / "video.mp4"


@pytest.fixture
def sample_wav() -> Path:
    if not SAMPLE.exists():
        pytest.skip("sample file not present")
    return SAMPLE


@pytest.fixture
def copy_to(tmp_path):
    def _copy(src: Path, name: str) -> Path:
        dst = tmp_path / name
        shutil.copy(src, dst)
        return dst
    return _copy
