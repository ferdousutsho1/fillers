"""Clean up word timings from any transcription engine."""
from __future__ import annotations

from .models import Word


def normalize_words(words: list[Word], duration: float) -> list[Word]:
    """Clamp to [0, duration], force end >= start, sort, renumber ids, and remove word-on-word overlaps.

    Overlaps between spoken words are resolved by clipping the *earlier* word's end, so a word is never
    moved away from where it is spoken. Audio events (music, laughter) may overlap speech and are left as is.
    """
    clamped = []
    for w in words:
        start = min(max(w.start, 0.0), duration)
        end = min(max(w.end, start), duration)
        clamped.append(w.model_copy(update={"start": start, "end": end}))
    clamped.sort(key=lambda w: (w.start, w.end))

    prev: int | None = None  # index of the previous spoken word
    for i, w in enumerate(clamped):
        if w.kind != "word":
            continue
        if prev is not None and clamped[prev].end > w.start:
            p = clamped[prev]
            clamped[prev] = p.model_copy(update={"end": max(p.start, w.start)})
        prev = i
    return [w.model_copy(update={"id": i}) for i, w in enumerate(clamped)]
