"""Filler-word detection by word matching (no AI judgement; the owner reviews matches)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import FillerCategory
from .models import Word

REPEATED = "repeated"
_STRIP = re.compile(r"^[^\w]+|[^\w]+$")


@dataclass(frozen=True)
class FillerMatch:
    category: str
    first: int  # index into the word list
    last: int


def normalize_token(text: str) -> str:
    """Lower-case, strip surrounding punctuation, keep inner hyphens/apostrophes."""
    return _STRIP.sub("", text.lower())


def find_fillers(words: list[Word], categories: dict[str, FillerCategory]) -> dict[str, list[FillerMatch]]:
    # Only spoken words take part; keep original indices.
    spoken = [(i, normalize_token(w.text)) for i, w in enumerate(words) if w.kind == "word"]
    tokens = [t for _, t in spoken]
    result: dict[str, list[FillerMatch]] = {k: [] for k in categories}

    compiled: dict[str, tuple[list[re.Pattern], list[list[str]]]] = {}
    for key, cat in categories.items():
        regexes, phrases = [], []
        for p in cat.patterns:
            if " " in p.strip():
                phrases.append(p.lower().split())
            else:
                try:
                    regexes.append(re.compile(p, re.IGNORECASE))
                except re.error:
                    phrases.append([p.lower()])  # treat an invalid user regex as a literal word
        compiled[key] = (regexes, phrases)

    for key, (regexes, phrases) in compiled.items():
        if key == REPEATED:
            continue
        for j, tok in enumerate(tokens):
            if not tok:
                continue
            if any(r.fullmatch(tok) for r in regexes):
                idx = spoken[j][0]
                result[key].append(FillerMatch(key, idx, idx))
            for ph in phrases:
                if tokens[j:j + len(ph)] == ph:
                    result[key].append(FillerMatch(key, spoken[j][0], spoken[j + len(ph) - 1][0]))

    if REPEATED in categories:
        for j in range(len(tokens) - 1):
            if tokens[j] and tokens[j] == tokens[j + 1]:
                idx = spoken[j][0]
                result[REPEATED].append(FillerMatch(REPEATED, idx, idx))

    for key in result:
        result[key].sort(key=lambda m: m.first)
    return result
