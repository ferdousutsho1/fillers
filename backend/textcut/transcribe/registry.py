"""Local model catalog: download, list, delete, and build transcribers. Runs on faster-whisper (no PyTorch)."""
from __future__ import annotations

import importlib.util
import shutil
import threading
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel

from ..jobs import UserError

COMPLETE_MARKER = ".textcut-complete"
POLL_SECONDS = 1.0


def _dir_size(d: Path) -> int:
    total = 0
    for p in Path(d).rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


Engine = Literal["crisperwhisper", "faster-whisper"]

# Python modules each engine needs at runtime.
ENGINE_MODULES: dict[str, tuple[str, ...]] = {
    "crisperwhisper": ("crisperwhisper", "torch", "huggingface_hub"),
    "faster-whisper": ("faster_whisper", "huggingface_hub"),
}


class ModelSpec(BaseModel):
    id: str
    name: str
    size_gb: float
    engine: Engine
    hf_repo: str
    notes: str
    keeps_fillers: bool
    initial_prompt: str | None = None


_CW_NOTES = ("Writes down every um, uh, stumble and sound like laughter, so you can cut them. "
             "Non-commercial licence (fine for personal use).")

CATALOG: list[ModelSpec] = [
    ModelSpec(id="crisperwhisper", name="CrisperWhisper 2.0 large", size_gb=3.1, engine="crisperwhisper",
              hf_repo="nyralabs/CrisperWhisper2.0_large", keeps_fillers=True, notes=_CW_NOTES),
    ModelSpec(id="crisperwhisper-medium", name="CrisperWhisper 2.0 medium", size_gb=1.5, engine="crisperwhisper",
              hf_repo="nyralabs/CrisperWhisper2.0_medium", keeps_fillers=True,
              notes="Near-large quality at half the size. " + _CW_NOTES),
    ModelSpec(id="faster-whisper-large-v3", name="Whisper large-v3", size_gb=3.1, engine="faster-whisper",
              hf_repo="Systran/faster-whisper-large-v3",
              keeps_fillers=False,
              notes="Fast and accurate on clean speech.",
              # Nudges Whisper to write fillers instead of cleaning them up.
              initial_prompt="Umm, let me think, uh, like, hmm. Okay, so, um, here's what I, uh, mean."),
]


def spec(model_id: str) -> ModelSpec:
    for m in CATALOG:
        if m.id == model_id:
            return m
    raise ValueError(f"Unknown local model: {model_id}")


def models_root(data_dir: Path) -> Path:
    return Path(data_dir) / "models"


def model_dir(data_dir: Path, model_id: str) -> Path:
    return models_root(data_dir) / model_id


def installed(data_dir: Path) -> list[str]:
    return [m.id for m in CATALOG if (model_dir(data_dir, m.id) / COMPLETE_MARKER).exists()]


def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def runtime_available(engine: str) -> bool:
    return all(_has(n) for n in ENGINE_MODULES[engine])


def _snapshot_download():
    from huggingface_hub import snapshot_download
    return snapshot_download


class _Discard:
    def write(self, s: str) -> int:
        return len(s)

    def flush(self) -> None:
        pass


def _byte_tracker() -> tuple[type, list]:
    """A silent progress-bar class for huggingface_hub that remembers its byte bars.

    The Xet downloader fills the model file out of order, so the file's size on disk says little
    about progress; the library's own count of bytes written is the reliable measure.
    """
    from huggingface_hub.utils import tqdm as hf_tqdm

    bars: list = []

    class Tracker(hf_tqdm):
        def __init__(self, *args, **kwargs):
            kwargs.pop("name", None)
            kwargs.update(disable=False, file=_Discard())
            super(hf_tqdm, self).__init__(*args, **kwargs)  # skip hf's "progress bars disabled" switch
            if kwargs.get("unit") == "B":
                bars.append(self)

    return Tracker, bars


def _bytes_written(bars: list) -> tuple[float, float] | None:
    """(bytes done, total bytes), or None before the library has made its byte bars.

    Done is the furthest of bytes received and bytes written: Xet writes to disk in large late
    bursts, so received bytes lead for most of the download. The total comes from the
    reconstruction bar (the real file sizes); the transfer bar's total is only an estimate.
    """
    if not bars:
        return None
    sizes = next((b for b in bars if str(b.desc).startswith("Reconstruct")), bars[0])
    return float(max(b.n or 0 for b in bars)), float(sizes.total or 0)


def download(data_dir: Path, model_id: str, on_progress: Callable[[float, str], None]) -> None:
    s = spec(model_id)
    download_repo(s.hf_repo, model_dir(data_dir, model_id), s.name, s.size_gb, on_progress)


def download_repo(repo: str, d: Path, name: str, size_gb: float,
                  on_progress: Callable[[float, str], None]) -> None:
    """Download a Hugging Face repo into `d` with byte-accurate progress; marks it complete at the end."""
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    on_progress(0.05, f"Downloading {name} (~{size_gb:g} GB)…")
    result: dict = {}
    tracker, bars = _byte_tracker()

    def run():
        try:
            _snapshot_download()(repo_id=repo, local_dir=str(d), tqdm_class=tracker)
        except Exception as e:  # reported below
            result["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    expected = size_gb * 1e9
    last = 0.05
    while t.is_alive():
        t.join(POLL_SECONDS)
        written = _bytes_written(bars)
        if written is None:
            done, total = _dir_size(d), expected
        else:
            done, total = written
            if total < 0.5 * expected:  # totals arrive file by file; don't trust a partial one
                total = expected
        done = min(done, total)
        frac = min(0.97, max(last, 0.05 + 0.92 * done / total))
        last = frac
        on_progress(frac, f"Downloading {name}… {done / 1e9:.1f} of {total / 1e9:.1f} GB")
    if "error" in result:
        e = result["error"]
        raise UserError(f"Download of {name} failed: {type(e).__name__}: {e}"[:400])
    (d / COMPLETE_MARKER).write_text("ok")
    on_progress(1.0, f"{name[0].upper() + name[1:]} ready")


def delete(data_dir: Path, model_id: str) -> None:
    spec(model_id)
    shutil.rmtree(model_dir(data_dir, model_id), ignore_errors=True)


def make_transcriber(engine: str, model: str | None, data_dir: Path):
    s = spec(model or "")
    if engine != s.engine:
        raise ValueError(f"Model {s.id} runs on {s.engine}, not {engine}")
    if s.id not in installed(data_dir):
        raise ValueError(f"{s.name} is not downloaded yet. Get it on the Models page.")
    if not runtime_available(s.engine):
        raise ValueError("Local transcription isn't installed. Run setup_local_models.bat first.")
    if s.engine == "crisperwhisper":
        from .local_crisper import CrisperTranscriber
        return CrisperTranscriber(s, model_dir(data_dir, s.id))
    from .local_faster_whisper import FasterWhisperTranscriber
    return FasterWhisperTranscriber(s, model_dir(data_dir, s.id))
