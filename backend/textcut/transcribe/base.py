from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Protocol

from ..models import Transcript

ProgressFn = Callable[[float, str], None]


class Transcriber(Protocol):
    name: str          # engine id stored on the transcript, e.g. "elevenlabs"
    model: str
    wants_upload_audio: bool  # True: give it the small Opus file; False: the working WAV

    def transcribe(self, audio: Path, language: str, on_progress: ProgressFn,
                   cancel: threading.Event) -> Transcript: ...
