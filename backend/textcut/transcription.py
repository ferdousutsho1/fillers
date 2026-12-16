"""The transcription job: prepare audio, run an engine, normalise, save only on success."""
from __future__ import annotations

from typing import Callable

from . import media
from .jobs import Job
from .models import EditState
from .project_store import ProjectStore
from .transcribe.base import Transcriber
from .words import normalize_words


def run_transcription(store: ProjectStore, project_id: str, transcriber: Transcriber) -> Callable[[Job], dict]:
    def fn(job: Job) -> dict:
        p = store.load(project_id)
        pdir = store.dir(project_id)
        job.progress(0.02, "Preparing audio…")
        if transcriber.wants_upload_audio:
            audio = media.make_upload_audio(p.media.path, pdir / "cache" / "upload.ogg")
        else:
            audio = media.ensure_working_wav(pdir, p.media)
        job.check_cancel()
        t = transcriber.transcribe(audio, "en", lambda f, m: job.progress(0.05 + f * 0.9, m), job.cancel_event)
        job.check_cancel()
        t = t.model_copy(update={"words": normalize_words(t.words, p.media.duration)})
        p = store.load(project_id)  # re-read in case it changed meanwhile
        store.save(p.model_copy(update={"transcript": t, "edits": EditState()}))
        return {"words": len(t.words), "speakers": len(t.speakers)}
    return fn
