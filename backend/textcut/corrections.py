"""Transcript text corrections. These change text only, never timing or audio."""
from __future__ import annotations

import re

from .fillers import normalize_token
from .models import Transcript


def correct_word(t: Transcript, word_id: int, text: str) -> Transcript:
    words = list(t.words)
    w = words[word_id]
    words[word_id] = w.model_copy(update={"corrected": None if text == w.text else text})
    return t.model_copy(update={"words": words})


def _match_starts(t: Transcript, find: str) -> list[int]:
    needle = [normalize_token(x) for x in find.split()]
    needle = [x for x in needle if x]
    if not needle:
        return []
    idx = [i for i, w in enumerate(t.words) if w.kind == "word" and w.display.strip()]
    toks = [normalize_token(t.words[i].display) for i in idx]
    out = []
    j = 0
    while j <= len(toks) - len(needle):
        if toks[j:j + len(needle)] == needle:
            out.append(idx[j:j + len(needle)])
            j += len(needle)
        else:
            j += 1
    return out


def find_occurrences(t: Transcript, text: str) -> list[int]:
    """First word id of each case-insensitive, whole-word occurrence (phrases allowed)."""
    return [m[0] for m in _match_starts(t, text)]


def replace_all(t: Transcript, find: str, replace: str) -> tuple[Transcript, int]:
    matches = _match_starts(t, find)
    if not matches:
        return t, 0
    words = list(t.words)
    for m in matches:
        # Keep the punctuation around the match: "(Green Wood," -> "(Greenwood,"
        lead = _LEAD.match(words[m[0]].display).group(0)
        trail = _TRAIL.search(words[m[-1]].display).group(0)
        words[m[0]] = words[m[0]].model_copy(update={"corrected": f"{lead}{replace}{trail}"})
        for i in m[1:]:
            words[i] = words[i].model_copy(update={"corrected": ""})
    return t.model_copy(update={"words": words}), len(matches)


_LEAD = re.compile(r"^[^\w]*")
_TRAIL = re.compile(r"[^\w]*$")


def rename_speaker(t: Transcript, speaker_id: str, name: str) -> Transcript:
    return t.model_copy(update={"speakers": {**t.speakers, speaker_id: name}})
