"""Local model catalog. Filled in by Task 16; until then only ElevenLabs is available."""
from __future__ import annotations

from pathlib import Path


def make_transcriber(engine: str, model: str | None, data_dir: Path):
    raise ValueError(f"Unknown transcription engine: {engine}")
