"""Local verbatim transcription with CrisperWhisper 2.0 (PyTorch backend on Windows) + nyra forced aligner."""
from __future__ import annotations

import gc
import re
import threading
from pathlib import Path

from ..jobs import Cancelled, UserError
from ..models import Transcript, Word
from .base import ProgressFn

# CrisperWhisper writes fillers as [um]/[uh] and sounds as [laughter]; map to TextCut's conventions.
_SOUND_KINDS = {"sound"}


_TAG = re.compile(r"^\[([^\]]+)\](\W*)$")  # "[laughter]." / "[UM],"
_FILLER_TAGS = {"um", "uh", "hm", "mm", "er", "ah", "eh"}


def words_from_result(result) -> list[Word]:
    out: list[Word] = []
    for w in getattr(result, "words", None) or []:
        raw = (getattr(w, "word", "") or "").strip()
        if not raw:
            continue
        kind = getattr(w, "kind", None)
        m = _TAG.match(raw)
        inner, trail = (m.group(1).strip(), m.group(2)) if m else (None, "")
        if kind in _SOUND_KINDS or (inner and kind != "filler" and inner.lower() not in _FILLER_TAGS):
            text, wkind = f"({inner or raw})", "event"
        elif inner:
            # bracketed fillers ([UM], [uh]) shown lower-case like Descript, keeping trailing punctuation
            text, wkind = inner.lower() + trail, "word"
        else:
            text, wkind = raw, "word"
        out.append(Word(id=len(out), text=text, start=float(w.start), end=float(w.end), kind=wkind))
    return out


class CrisperTranscriber:
    name = "crisperwhisper"
    wants_upload_audio = False  # reads the working WAV directly

    def __init__(self, spec, path: Path):
        self.spec = spec
        self.model = spec.id
        self.path = Path(path)

    def transcribe(self, audio: Path, language: str, on_progress: ProgressFn,
                   cancel: threading.Event) -> Transcript:
        import torch
        from crisperwhisper import CrisperWhisperModel

        on_progress(0.02, f"Loading {self.spec.name}…")
        gpu = torch.cuda.is_available()
        model = None
        try:
            model = _load_model(CrisperWhisperModel, self.path, gpu)
            if cancel.is_set():
                raise Cancelled()
            import soundfile as sf
            minutes = sf.info(str(audio)).duration / 60
            est = max(1, round(minutes * (0.15 if gpu else 1.5)))  # measured ~0.12x real time on an RTX 5060 Ti
            on_progress(0.1, f"Transcribing on {'GPU' if gpu else 'CPU'}… about {est} min for this file")
            # Word timings from CrisperWhisper's supervised cross-attention alignment. (Its forced-aligner
            # option is incompatible with every published nyra-forced-aligner release as of 2.2.0.)
            result = model.transcribe(str(audio), language=language, mode="verbatim", word_timestamps=True)
            if cancel.is_set():
                raise Cancelled()
            words = words_from_result(result)
            if not words:
                raise UserError("No speech was found in this recording.")
            return Transcript(language=language, engine=self.name, model=self.model, words=words, speakers={})
        finally:
            del model
            gc.collect()
            if gpu:
                torch.cuda.empty_cache()


def _load_model(cls, path: Path, gpu: bool):
    """Construct the model on the PyTorch backend from the downloaded folder (fully offline).

    backend="transformers" is explicit: the upstream ctranslate2 installed for Whisper would otherwise make
    "auto" choose the ct2 path, which needs the CrisperWhisper fork and a one-time conversion.
    """
    return cls(str(path), backend="transformers", device="cuda" if gpu else "cpu")
