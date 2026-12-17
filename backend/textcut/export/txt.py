"""Plain-text transcript of what's kept, one paragraph per speaker turn."""
from __future__ import annotations

from pathlib import Path

from ..models import Transcript
from .common import kept_words, speaker_name


def write_txt(transcript: Transcript, plan, sr: int, out: Path,
              removed: frozenset[int] | set[int] = frozenset()) -> Path:
    paras: list[tuple[str | None, list[str]]] = []
    for kw in kept_words(transcript, plan, sr, removed):
        if not paras or paras[-1][0] != kw.word.speaker:
            paras.append((kw.word.speaker, []))
        paras[-1][1].append(kw.text)
    lines = []
    for spk, words in paras:
        name = speaker_name(transcript, spk)
        text = " ".join(words)
        lines.append(f"{name}: {text}" if name else text)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    return out
