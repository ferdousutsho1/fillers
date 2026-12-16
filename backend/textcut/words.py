"""Clean up word timings from any transcription engine."""
from __future__ import annotations

from .models import Word


def normalize_words(words: list[Word], duration: float) -> list[Word]:
    """Sort, clamp to [0, duration], force end >= start, remove overlaps, renumber ids."""
    items = sorted(words, key=lambda w: (w.start, w.end))
    out: list[Word] = []
    prev_end = 0.0
    for i, w in enumerate(items):
        start = min(max(w.start, 0.0, prev_end), duration)
        end = min(max(w.end, start), duration)
        out.append(w.model_copy(update={"id": i, "start": start, "end": end}))
        prev_end = end
    return out
