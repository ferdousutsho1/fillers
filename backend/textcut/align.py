"""Sharp word timings: force-align the transcript to the audio.

Speech models time words from their own attention, which drifts by 50-300 ms; a cut placed on such a
time chops the end off a word or leaves half an "um" behind. A forced aligner (nyra-forced-aligner,
WavLM features + HMM) instead finds where each known word's sounds actually are, to the 10 ms frame.

The transcript is aligned in chunks of 20-60 s split in the middle of long pauses, so a long recording
needs little memory and a chunk the aligner can't place simply keeps the timings it had.
"""
from __future__ import annotations

import contextlib
import difflib
import importlib.util
import logging
import os
import re
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from .jobs import Cancelled, UserError
from .local_files import Places, model_ready
from .models import EditState, Word

log = logging.getLogger(__name__)

SR = 16000
MIN_CHUNK_S = 20.0
MAX_CHUNK_S = 60.0

_FILLERS = {"um", "uh", "hm", "mm", "er", "ah", "eh", "uhm", "hmm", "mhm"}
_NORM = re.compile(r"[^a-z0-9\[\]]+")


def supports(language: str) -> bool:
    return (language or "").strip().lower().replace("_", "-").split("-")[0] == "en"


def available() -> bool:
    """Whether the aligner's libraries are installed (they come with local transcription)."""
    return all(importlib.util.find_spec(m) is not None for m in ("nyra_align", "torch", "espeakng_loader"))


def ready(where: "Places | Path") -> bool:
    """Whether word timing can and may be used here."""
    from .transcribe.registry import TIMING
    places = Places.of(where)
    return not places.paid_work and available() and model_ready(places, TIMING.id)


def token(w: Word) -> str:
    """The word as the aligner reads it: fillers and sounds in brackets, one token per word."""
    text = "".join(w.text.split())
    if w.kind != "word":
        return "[" + text.strip("()[]").lower() + "]"
    bare = text.lower().strip(".,?!;:\"'")
    if bare in _FILLERS:
        return f"[{bare}]"
    return text


def _norm(tok: str) -> str:
    return _NORM.sub("", tok.lower())


def chunk_spans(words: list[Word], total_s: float) -> list[tuple[int, int, float, float]]:
    """(first word, last word, audio start, audio end) chunks covering the whole recording.

    Each split falls in the middle of the longest pause available 20-60 s into the chunk, the place
    least likely to have a word's sound on either side of it.
    """
    spans: list[tuple[int, int, float, float]] = []
    i, t0, n = 0, 0.0, len(words)
    while i < n:
        if total_s - t0 <= MAX_CHUNK_S or i == n - 1:
            spans.append((i, n - 1, t0, total_s))
            break
        best, best_gap = None, -1.0
        for j in range(i, n - 1):
            if words[j + 1].start > t0 + MAX_CHUNK_S:
                break
            if words[j].end < t0 + MIN_CHUNK_S and j + 2 < n and words[j + 2].start <= t0 + MAX_CHUNK_S:
                continue
            gap = words[j + 1].start - words[j].end
            if gap > best_gap:
                best, best_gap = j, gap
        if best is None:  # one word runs past the window
            best = i
        mid = (words[best].end + words[best + 1].start) / 2
        mid = min(max(mid, t0), total_s)
        spans.append((i, best, t0, mid))
        i, t0 = best + 1, mid
    return spans


def align_words(words: list[Word], audio: np.ndarray, aligner,
                on_progress: Callable[[float, str], None] | None = None,
                cancel: threading.Event | None = None) -> tuple[list[Word], int]:
    """Words with aligner timings, and how many chunks aligned. `audio` is mono 16 kHz.

    A word the aligner couldn't place keeps its old timing, squeezed between its placed neighbours.
    """
    n = len(words)
    if n == 0:
        return [], 0
    starts: list[float | None] = [None] * n
    ends: list[float | None] = [None] * n
    total_s = len(audio) / SR
    spans = chunk_spans(words, max(total_s, words[-1].end))
    ok = 0
    for k, (a, b, s0, s1) in enumerate(spans):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if on_progress:
            on_progress(k / len(spans), f"Lining words up with the audio… {k * 100 // len(spans)}%")
        toks = [token(w) for w in words[a:b + 1]]
        piece = audio[int(s0 * SR):int(s1 * SR)]
        try:
            res = aligner.align(piece, " ".join(toks))
        except Cancelled:
            raise
        except Exception as e:  # a chunk the aligner can't place keeps its timings
            log.warning("alignment failed for %.1f-%.1f s: %s", s0, s1, e)
            continue
        got = [r for r in res.words if r.end is not None and r.start is not None and r.end >= r.start]
        sm = difflib.SequenceMatcher(a=[_norm(t) for t in toks], b=[_norm(r.word) for r in got], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                for di, dj in zip(range(i1, i2), range(j1, j2)):
                    starts[a + di] = s0 + float(got[dj].start)
                    ends[a + di] = s0 + float(got[dj].end)
        ok += 1
    out: list[Word] = []
    for i, w in enumerate(words):
        if starts[i] is not None:
            s, e = starts[i], ends[i]
        else:  # keep the old time, inside the placed neighbours
            lo = next((ends[j] for j in range(i - 1, -1, -1) if ends[j] is not None), 0.0)
            hi = next((starts[j] for j in range(i + 1, n) if starts[j] is not None), float("inf"))
            hi = max(hi, lo)
            s, e = min(max(w.start, lo), hi), min(max(w.end, lo), hi)
        out.append(w.model_copy(update={"start": round(s, 4), "end": round(max(s, e), 4)}))
    if on_progress:
        on_progress(1.0, "Word timings sharpened")
    return out, ok


def retime_cuts(edits: EditState, words: list[Word], sr: int, total: int, padding_ms: int,
                env=None) -> EditState:
    """Cuts made from words (text and filler cuts) placed again at the words' new times.

    Cuts the user shaped by hand (dragged edges, waveform ranges) stay exactly where they are.
    """
    from . import edits as E
    index = {w.id: i for i, w in enumerate(words)}
    cuts = []
    for c in edits.cuts:
        idx = [index[i] for i in c.word_ids if i in index]
        if c.origin in ("text", "filler") and idx:
            first, last = min(idx), max(idx)
            if c.origin == "filler":
                fresh = E.cut_for_filler(words, first, last, sr, total, env=env)
            else:
                fresh = E.cut_for_words(words, first, last, sr, total, padding_ms, c.origin, env=env)
            c = c.model_copy(update={"start": fresh.start, "end": fresh.end})
        cuts.append(c)
    return edits.model_copy(update={"cuts": cuts})


# ---------- the real aligner ----------

def _model(where: "Places | Path") -> Path:
    """The aligner's folder. Everything that loads it comes through here, so paid work can never use it."""
    from .transcribe.registry import TIMING
    places = Places.of(where)
    if places.paid_work:
        raise UserError("Sharper word timing is for non-commercial use only, and Fillers is set up for paid work.")
    if not model_ready(places, TIMING.id):
        raise UserError("Sharper word timing isn't downloaded yet. Get it on the Models page.")
    return places.model(TIMING.id)


@contextlib.contextmanager
def _utf8_files():
    """nyra reads its UTF-8 lexicon with the system encoding, which on Windows isn't UTF-8."""
    orig = Path.read_text

    def read_text(self, encoding=None, errors=None, *a, **k):
        return orig(self, encoding or "utf-8", errors, *a, **k)

    Path.read_text = read_text
    try:
        yield
    finally:
        Path.read_text = orig


_espeak_ready = False


def _prepare_espeak() -> None:
    """Point phonemizer at the eSpeak NG bundled with espeakng-loader (it pronounces names and other
    words missing from the aligner's dictionary). Nothing to install system-wide."""
    global _espeak_ready
    if _espeak_ready:
        return
    import espeakng_loader
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    os.environ.setdefault("ESPEAK_DATA_PATH", espeakng_loader.get_data_path())
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    _espeak_ready = True


class _Aligner:
    def __init__(self, inner):
        self.inner = inner

    def align(self, audio, text):
        with _utf8_files():
            return self.inner.align(np.ascontiguousarray(audio, dtype=np.float32), text)

    def close(self):
        self.inner = None
        import gc
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def load_aligner(where: "Places | Path", on_progress: Callable[[float, str], None]):
    """The English forced aligner, on the GPU when there is one."""
    d = _model(where)
    on_progress(0.0, "Loading the word-timing model…")
    _prepare_espeak()
    import torch
    import nyra_align
    with _utf8_files():
        inner = nyra_align.Aligner(str(d), language="en", device="cuda" if torch.cuda.is_available() else "cpu")
    return _Aligner(inner)


def read_speech(wav16k: Path) -> np.ndarray:
    import soundfile as sf
    x, sr = sf.read(str(wav16k), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        import soxr
        x = soxr.resample(x, sr, SR).astype(np.float32)
    return x
