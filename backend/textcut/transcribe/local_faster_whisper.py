"""Local transcription with faster-whisper (CTranslate2). Loads per job and frees the GPU afterwards."""
from __future__ import annotations

import gc
import os
import sys
import threading
from pathlib import Path

from ..jobs import Cancelled, UserError
from ..models import Transcript, Word
from .base import ProgressFn


def _add_cuda_dll_dirs() -> None:
    """pip-installed NVIDIA cuBLAS/cuDNN wheels put DLLs in site-packages/nvidia/*/bin; make them findable."""
    if sys.platform != "win32":
        return
    for base in map(Path, sys.path):
        nv = base / "nvidia"
        if nv.is_dir():
            for b in nv.glob("*/bin"):
                try:
                    os.add_dll_directory(str(b))
                except OSError:
                    pass
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


class FasterWhisperTranscriber:
    name = "faster-whisper"
    wants_upload_audio = False  # reads the working WAV directly

    def __init__(self, spec, path: Path):
        self.spec = spec
        self.model = spec.id
        self.path = Path(path)

    def _load(self):
        _add_cuda_dll_dirs()
        from faster_whisper import WhisperModel
        try:
            return WhisperModel(str(self.path), device="cuda", compute_type="float16"), "GPU"
        except Exception:
            # No usable CUDA (driver/arch/libraries): fall back to CPU so it still works, just slower.
            return WhisperModel(str(self.path), device="cpu", compute_type="int8"), "CPU"

    def transcribe(self, audio: Path, language: str, on_progress: ProgressFn,
                   cancel: threading.Event) -> Transcript:
        on_progress(0.02, f"Loading {self.spec.name}…")
        model, where = self._load()
        try:
            segments, info = model.transcribe(
                str(audio), language=language, word_timestamps=True, vad_filter=False,
                condition_on_previous_text=False, initial_prompt=self.spec.initial_prompt, beam_size=5)
            total = max(1e-6, float(info.duration))
            words: list[Word] = []
            for seg in segments:  # generator: decoding happens while iterating
                if cancel.is_set():
                    raise Cancelled()
                for w in seg.words or []:
                    text = w.word.strip()
                    if text:
                        words.append(Word(id=len(words), text=text, start=float(w.start), end=float(w.end)))
                on_progress(min(0.98, seg.end / total), f"Transcribing on {where}… {int(seg.end // 60)} min done")
            if not words:
                raise UserError("No speech was found in this recording.")
            return Transcript(language=language, engine=self.name, model=self.model, words=words, speakers={})
        finally:
            del model
            gc.collect()
