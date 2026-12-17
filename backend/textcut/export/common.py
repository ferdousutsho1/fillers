from __future__ import annotations

from dataclasses import dataclass

from ..edits import TimeMapper, as_plan
from ..models import Transcript, Word


@dataclass
class KeptWord:
    word: Word
    text: str
    start: int  # output samples
    end: int


def kept_words(transcript: Transcript, plan, sr: int, removed: frozenset[int] | set[int] = frozenset()) -> list[KeptWord]:
    """Non-deleted spoken words with their output-time span (partly cut words are clipped).

    `plan` is an output plan or plain kept ranges. Muted parts (silence, gap) take output time but their
    words are left out."""
    plan = as_plan(plan)
    tm = TimeMapper([(g.start, g.end) for g in plan])
    heard = TimeMapper([(g.start, g.end) for g in plan if not g.muted])
    out: list[KeptWord] = []
    for w in transcript.words:
        if w.kind != "word" or w.id in removed:
            continue
        text = w.display.strip()
        if not text:
            continue
        s, e = round(w.start * sr), round(w.end * sr)
        if heard.clip(s, max(e, s + 1)) is None:
            continue
        span = tm.clip(s, max(e, s + 1))
        out.append(KeptWord(w, text, span[0], span[1]))
    return out


def speaker_name(transcript: Transcript, speaker: str | None) -> str | None:
    if speaker is None:
        return None
    return transcript.speakers.get(speaker, speaker)
