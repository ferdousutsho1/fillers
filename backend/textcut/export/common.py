from __future__ import annotations

from dataclasses import dataclass

from ..edits import TimeMapper
from ..models import Transcript, Word


@dataclass
class KeptWord:
    word: Word
    text: str
    start: int  # output samples
    end: int


def kept_words(transcript: Transcript, ranges: list[tuple[int, int]], sr: int) -> list[KeptWord]:
    """Non-deleted spoken words with their output-time span (partly cut words are clipped)."""
    tm = TimeMapper(ranges)
    out: list[KeptWord] = []
    for w in transcript.words:
        if w.kind != "word":
            continue
        text = w.display.strip()
        if not text:
            continue
        s, e = round(w.start * sr), round(w.end * sr)
        span = tm.clip(s, max(e, s + 1))
        if span is None:
            continue
        out.append(KeptWord(w, text, span[0], span[1]))
    return out


def speaker_name(transcript: Transcript, speaker: str | None) -> str | None:
    if speaker is None:
        return None
    return transcript.speakers.get(speaker, speaker)
