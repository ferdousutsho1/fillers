"""The transcription job: prepare audio, run an engine, normalise, sharpen word timings, save only on success."""
from __future__ import annotations

import contextlib
import logging
from pathlib import Path
from typing import Callable

from . import align, media, quiet
from .jobs import Cancelled, Job, Line, UserError
from .models import EditState, MediaInfo, Transcript
from .project_store import ProjectStore
from .transcribe.base import Transcriber
from .versions import VersionStore, model_label
from .words import normalize_words

log = logging.getLogger(__name__)


def _turn(line: Line | None, job: Job):
    return line.turn(job) if line else contextlib.nullcontext()


def _aligned_words(t: Transcript, pdir: Path, info: MediaInfo, data_dir: Path, job: Job,
                   lo: float, hi: float):
    """(words with forced-aligner timings, chunks aligned). Raises when the aligner can't run."""
    def prog(a: float, b: float):
        return lambda f, m: job.progress(lo + (hi - lo) * (a + (b - a) * f), m)

    job.progress(lo, "Preparing to line words up with the audio…")
    wav = media.ensure_speech16k(pdir, info)
    aligner = align.load_aligner(data_dir, prog(0.0, 0.3))
    try:
        job.check_cancel()
        audio = align.read_speech(wav)
        return align.align_words(t.words, audio, aligner, prog(0.3, 1.0), job.cancel_event)
    finally:
        close = getattr(aligner, "close", None)
        if close:
            close()


def sharpen(t: Transcript, pdir: Path, info: MediaInfo, data_dir: Path | None, job: Job,
            lo: float, hi: float, gpu: Line | None = None) -> Transcript:
    """The transcript with forced-aligner word timings; unchanged if that isn't possible here."""
    if data_dir is None or not align.supports(t.language) or not align.available():
        return t
    try:
        with _turn(gpu, job):
            words, ok = _aligned_words(t, pdir, info, data_dir, job, lo, hi)
    except Cancelled:
        raise
    except Exception as e:  # the transcript is still useful with the model's own timings
        log.warning("word alignment skipped: %s: %s", type(e).__name__, e)
        return t
    if ok == 0:
        return t
    return t.model_copy(update={"words": words, "timing": "aligned"})


def run_transcription(store: ProjectStore, project_id: str, transcriber: Transcriber,
                      data_dir: Path | None = None, lock=None, versions: VersionStore | None = None,
                      after_save: Callable[[], None] | None = None, gpu: Line | None = None,
                      uploads: Line | None = None) -> Callable[[Job], dict]:
    """Replaces the transcript and edits. With `versions`, both the old state and the new transcript are
    kept as versions, so nothing is lost and models can be compared.

    Work on this PC (local models, word timings) waits its turn in `gpu`; cloud engines only share `uploads`."""
    def fn(job: Job) -> dict:
        p = store.load(project_id)
        pdir = store.dir(project_id)
        cloud = transcriber.wants_upload_audio
        with _turn(uploads if cloud else gpu, job):
            job.progress(0.02, "Preparing audio…")
            if cloud:
                audio = media.make_upload_audio(p.media.path, pdir / "cache" / "upload.ogg")
            else:
                audio = media.ensure_working_wav(pdir, p.media)
            job.check_cancel()
            t = transcriber.transcribe(audio, "en", lambda f, m: job.progress(0.05 + f * 0.7, m), job.cancel_event)
            job.check_cancel()
            t = t.model_copy(update={"words": normalize_words(t.words, p.media.duration)})
            if not cloud:
                t = sharpen(t, pdir, p.media, data_dir, job, 0.76, 0.99)
                job.check_cancel()
        if cloud:
            try:
                t = sharpen(t, pdir, p.media, data_dir, job, 0.76, 0.99, gpu)
            except Cancelled:
                job.cancel_event.clear()  # it's paid for: keep it, with the timings it came with
        with lock if lock is not None else contextlib.nullcontext():
            p = store.load(project_id)  # re-read in case it changed meanwhile
            if versions:
                versions.keep(p, "Before transcribing again")
            p = store.save(p.model_copy(update={"transcript": t, "edits": EditState()}))
            if versions:
                versions.save(p, f"{model_label(t)} transcript", "auto")
            if after_save:
                after_save()  # undo steps from before belong to the old transcript
        return {"words": len(t.words), "speakers": len(t.speakers), "timing": t.timing}
    return fn


def run_retime(store: ProjectStore, project_id: str, data_dir: Path, padding_ms: int,
               lock=None, after_save: Callable[[], None] | None = None,
               gpu: Line | None = None) -> Callable[[Job], dict]:
    """Re-time an existing transcript with the forced aligner and move the word cuts to match.

    Editing may go on meanwhile: the save re-reads the project under `lock` and moves only times.
    """
    def fn(job: Job) -> dict:
        p = store.load(project_id)
        if p.transcript is None:
            raise UserError("This project hasn't been transcribed yet.")
        if not align.supports(p.transcript.language):
            raise UserError("Sharper word timings are available for English recordings.")
        if not align.available():
            raise UserError("Sharper word timings need local transcription. Run setup_local_models.bat, "
                            "then restart Fillers.")
        pdir = store.dir(project_id)
        with _turn(gpu, job):
            words, ok = _aligned_words(p.transcript, pdir, p.media, data_dir, job, 0.0, 0.97)
        if ok == 0:
            raise UserError("Couldn't line the words up with this recording.")
        times = {w.id: (w.start, w.end) for w in words}
        env = quiet.load_envelope(media.ensure_speech16k(pdir, p.media), pdir / "cache" / "envelope.npy")
        job.check_cancel()
        with lock if lock is not None else contextlib.nullcontext():
            before = [(w.id, w.text) for w in p.transcript.words]
            p = store.load(project_id)  # keep anything changed meanwhile, move only the times
            if p.transcript is None or [(w.id, w.text) for w in p.transcript.words] != before:
                raise UserError("The transcript changed while its timings were being sharpened. Try again.")
            fresh = [w.model_copy(update=dict(zip(("start", "end"), times[w.id]))) if w.id in times else w
                     for w in p.transcript.words]
            edits = align.retime_cuts(p.edits, fresh, p.media.sample_rate, p.media.total_samples,
                                      padding_ms, env)
            t = p.transcript.model_copy(update={"words": fresh, "timing": "aligned"})
            store.save(p.model_copy(update={"transcript": t, "edits": edits}))
            if after_save:
                after_save()  # undo steps from before hold the old times
        return {"words": len(fresh), "chunks": ok}
    return fn
