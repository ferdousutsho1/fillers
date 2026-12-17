"""Basic SRT subtitles from the corrected transcript, timed to the cut timeline."""
from __future__ import annotations

from pathlib import Path

from ..models import Transcript
from .common import KeptWord, kept_words, speaker_name

MAX_GAP_S = 1.0
MAX_LINES = 2


def _ts(samples: int, sr: int) -> str:
    ms = round(samples * 1000 / sr)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _wrap(words: list[str], max_chars: int) -> list[str] | None:
    """Fit words into at most MAX_LINES lines of max_chars; None if impossible."""
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}" if cur else w
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(cur) > max_chars and lines:
                return None
    if cur:
        lines.append(cur)
    return lines if len(lines) <= MAX_LINES else None


def _group(words: list[KeptWord], sr: int, wpc: int, max_chars: int, prefix_for) -> list[list[KeptWord]]:
    groups: list[list[KeptWord]] = []
    cur: list[KeptWord] = []
    for kw in words:
        if cur:
            gap = (kw.start - cur[-1].end) / sr
            texts = [prefix_for(cur[0])] + [w.text for w in cur] + [kw.text]
            texts = [t for t in texts if t]
            if (len(cur) >= wpc or kw.word.speaker != cur[-1].word.speaker or gap > MAX_GAP_S
                    or _wrap(texts, max_chars) is None):
                groups.append(cur)
                cur = []
        cur.append(kw)
    if cur:
        groups.append(cur)
    return groups


def write_srt(transcript: Transcript, plan, sr: int, out: Path,
              words_per_caption: int, max_chars: int, speaker_names: bool,
              removed: frozenset[int] | set[int] = frozenset()) -> Path:
    words = kept_words(transcript, plan, sr, removed)
    wpc = max(1, int(words_per_caption))

    def prefix_for(first: KeptWord) -> str:
        if not speaker_names:
            return ""
        name = speaker_name(transcript, first.word.speaker)
        return f"{name}:" if name else ""

    groups = _group(words, sr, wpc, max_chars, prefix_for)
    blocks: list[str] = []
    prev_speaker = object()
    for i, g in enumerate(groups):
        texts = [w.text for w in g]
        if speaker_names and g[0].word.speaker != prev_speaker:
            p = prefix_for(g[0])
            if p:
                texts = [p] + texts
        prev_speaker = g[0].word.speaker
        lines = _wrap(texts, max_chars) or [" ".join(texts)]
        start = g[0].start
        end = max(g[-1].end, start + 1)
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0].start)
            end = max(end, start + 1)
        blocks.append(f"{i + 1}\n{_ts(start, sr)} --> {_ts(end, sr)}\n" + "\n".join(lines))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n\n".join(blocks) + ("\n" if blocks else ""), encoding="utf-8")
    return out
