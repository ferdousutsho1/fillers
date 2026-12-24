"""HTTP API (localhost only). Every edit returns an EditView so the UI stays in sync with one model."""
from __future__ import annotations

import contextlib
import logging
import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

from . import __version__, align, corrections, edits as E, fetch, local_files, media, packs, quiet, updates
from . import about as about_info
from .config import AppConfig, config_path as default_config_path, load_config, save_config
from .export import fcpxml as fcpxml_mod
from .export.srt import write_srt
from .export.txt import write_txt
from .export.video import render_video
from .export.wav import render_plan
from .fillers import find_fillers
from .history import History, ProjectState
from .jobs import JobManager, Line
from .local_files import Places
from .models import Cut, EditState, Project
from .project_store import ProjectStore
from .transcription import run_retime, run_transcription
from .versions import VersionStore

log = logging.getLogger(__name__)

MAX_CHUNK_SECONDS = 30
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class State:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.cfg: AppConfig = load_config(config_path)
        self.places = Places(lambda: self.cfg)
        self.store = ProjectStore(self.cfg.data_dir / "projects")
        self.versions = VersionStore(self.store, self.count_fillers)
        self.jobs = JobManager()
        self.gpu = Line(1)  # local models and word timings: one at a time
        self.downloads = Line(1)  # offline downloads share libraries, so one at a time
        self.uploads = Line(4)  # cloud transcriptions at once (ElevenLabs limits how many it accepts)
        self.histories: dict[str, History] = {}
        self.envelopes: dict = {}
        self.locks: dict[str, threading.Lock] = {}
        self._glock = threading.Lock()

    def configure(self, **changes) -> None:
        """Change settings and save them."""
        self.cfg = AppConfig.model_validate({**self.cfg.model_dump(), **changes})
        save_config(self.cfg, self.config_path)

    def tidy(self) -> None:
        """Delete folders that were moved or removed while still in use. A complete one is never deleted."""
        left = [d for d in map(Path, self.cfg.leftovers)
                if d.parent.name in ("models", "libraries") and not (d / local_files.MARKER).exists()
                and not local_files.remove_tree(d)]
        if [str(d) for d in left] != self.cfg.leftovers:
            self.configure(leftovers=[str(d) for d in left])

    def discard(self, dirs) -> None:
        """Delete model or library folders; whatever is in use goes at the next start."""
        left = []
        for d in map(Path, dirs):
            (d / local_files.MARKER).unlink(missing_ok=True)
            if d.exists() and not local_files.remove_tree(d):
                left.append(str(d))
        if left:
            self.configure(leftovers=[*self.cfg.leftovers, *left])

    def count_fillers(self, t) -> int:
        cats = {k: c for k, c in self.cfg.filler_categories.items() if c.default_on}
        return sum(len(m) for m in find_fillers(t.words, cats).values())

    def lock(self, pid: str) -> threading.Lock:
        with self._glock:
            return self.locks.setdefault(pid, threading.Lock())

    def history(self, pid: str) -> History:
        return self.histories.setdefault(pid, History())

    def load(self, pid: str) -> Project:
        try:
            return self.store.load(pid)
        except KeyError:
            raise HTTPException(404, "Project not found")

    def transcribed(self, pid: str) -> Project:
        p = self.load(pid)
        if p.transcript is None:
            raise HTTPException(400, "This project hasn't been transcribed yet.")
        return p

    def envelope(self, p: Project):
        """The recording's loudness (quiet.envelope), so cut edges land in silence; None if unavailable."""
        hit = self.envelopes.get(p.id)
        if hit is not None:
            return hit
        try:
            pdir = self.store.dir(p.id)
            env = quiet.load_envelope(media.ensure_speech16k(pdir, p.media), pdir / "cache" / "envelope.npy")
        except Exception as e:
            log.warning("no loudness envelope for %s: %s", p.id, e)
            return None
        self.envelopes[p.id] = env
        return env

    def working_wav(self, p: Project) -> Path:
        return media.ensure_working_wav(self.store.dir(p.id), p.media)

    def view(self, p: Project) -> dict:
        h = self.history(p.id)
        st = ProjectState.of(p)
        plan = E.output_plan(p.edits, p.media.total_samples, p.media.sample_rate)
        return {"edits": p.edits.model_dump(), "keep_ranges": E.unmuted_ranges(plan),
                "segments": [[g.start, g.end, int(g.muted), g.fade_in, g.fade_out] for g in plan],
                "corrected": {str(k): v for k, v in st.corrected.items()}, "speakers": st.speakers,
                "can_undo": h.can_undo, "can_redo": h.can_redo}

    def mutate(self, pid: str, fn) -> Project:
        """Apply fn(project) -> project under the project lock, as one undo step."""
        with self.lock(pid):
            p = self.load(pid)
            before = ProjectState.of(p)
            p2 = fn(p)
            if ProjectState.of(p2) != before:
                self.history(pid).push(before)
                p2 = self.store.save(p2)
            return p2


# ---------- request bodies ----------

class ConfigUpdate(BaseModel):
    elevenlabs_api_key: str | None = None
    elevenlabs_model_id: str | None = None
    padding_ms: int | None = None
    gap_ms: int | None = None
    crossfade_ms: int | None = None
    default_fps: float | None = None
    words_per_caption: int | None = None
    max_chars_per_line: int | None = None
    theme: Literal["system", "dark", "light"] | None = None
    startup_animation: bool | None = None
    check_updates: bool | None = None
    paid_work: bool | None = None
    setup_done: bool | None = None
    filler_categories: dict | None = None


class FolderReq(BaseModel):
    path: str
    move: bool = True


class UseReq(BaseModel):
    models: dict[str, str]
    accept: bool = False


class NewProject(BaseModel):
    media_path: str


class Relink(BaseModel):
    media_path: str


class TranscribeReq(BaseModel):
    engine: str = "elevenlabs"
    model: str | None = None


CutStyle = Literal["plain", "silence", "gap", "crossfade"]


class CutReq(BaseModel):
    first_word: int
    last_word: int
    origin: Literal["text", "filler"] = "text"
    style: CutStyle = "plain"
    ms: int | None = None


class CutStyleReq(BaseModel):
    start: int
    end: int
    style: CutStyle
    ms: int | None = None


class RangeReq(BaseModel):
    start: int
    end: int


class TrimReq(BaseModel):
    cut_id: str
    start: int
    end: int


class FillerRemoveReq(BaseModel):
    categories: list[str]
    style: CutStyle = "plain"
    ms: int | None = None


class CorrectReq(BaseModel):
    word_id: int
    text: str


class ReplaceReq(BaseModel):
    find: str
    replace: str


class VersionReq(BaseModel):
    name: str = ""


class SpeakerReq(BaseModel):
    id: str
    name: str


class ExportReq(BaseModel):
    video: bool = False
    wav: bool = False
    fcpxml: bool = False
    fcpxml_mode: Literal["precise", "snapped"] = "snapped"
    srt: bool = False
    srt_timing: Literal["wav", "timeline"] = "wav"
    txt: bool = False
    fps: float | None = None
    out_dir: str | None = None
    words_per_caption: int | None = None
    max_chars: int | None = None
    speaker_names: bool = False


def create_app(config_path: Path | None = None, window=None) -> FastAPI:
    """`window` is the app's own window (desktop.AppWindow); without one Fillers runs in a browser."""
    app = FastAPI(title="Fillers")
    S = State(config_path or default_config_path())
    app.state.textcut = S
    install_root = os.environ.get("FILLERS_ROOT") if window else None
    U = updates.Updates(lambda: S.cfg.data_dir, Path(install_root) if install_root else None,
                        lambda: S.cfg.check_updates)
    app.state.updates = U
    S.tidy()
    packs.activate(S.places)

    # Local-only safety: other websites open in the browser must not drive this server.
    # - Host check stops DNS-rebinding pages from reading data.
    # - Every state-changing request must carry X-TextCut, a custom header browsers won't send
    #   cross-origin without a CORS preflight (which this server never approves).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def require_app_header(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-textcut") != "1":
            return JSONResponse(status_code=403, content={"detail": "Requests must come from the Fillers app."})
        return await call_next(request)

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    # ---------- the app itself ----------
    def pick(kind: str):
        return window.pick(kind) if window else _native_dialog(kind)

    @app.get("/api/app")
    def about():
        return {"name": "fillers", "version": __version__, "windowed": window is not None}

    @app.post("/api/window/focus")
    def focus_window():
        if window:
            window.focus()
        return {"focused": window is not None}

    # ---------- help ----------
    @app.get("/api/about")
    def get_about():
        return {"version": __version__, "windows": about_info.windows(), "graphics": about_info.graphics(),
                "logs": (S.cfg.data_dir / "logs").is_dir()}

    @app.post("/api/about/logs")
    def open_logs():
        folder = S.cfg.data_dir / "logs"
        if not folder.is_dir():
            raise HTTPException(404, "There is no log yet.")
        os.startfile(folder)
        return {"ok": True}

    @app.get("/api/licences")
    def licences():
        return {"licence": about_info.licence(), "parts": about_info.parts()}

    # ---------- updates ----------
    def update_view() -> dict:
        a = U.available
        running = S.jobs.running("update")
        return {"current": __version__, "can_install": U.root is not None, "checked": U.checked, "error": U.error,
                "available": a and {k: a[k] for k in ("version", "size", "page", "notes")},
                "job_id": running[0].id if running else None,
                "whats_new": updates.between(updates.changelog(), S.cfg.seen_version, __version__)}

    @app.get("/api/updates")
    def get_updates():
        return update_view()

    @app.post("/api/updates/check")
    def check_updates():
        U.check()
        return update_view()

    @app.post("/api/updates/seen")
    def seen_updates():
        if S.cfg.seen_version != __version__:
            S.configure(seen_version=__version__)
        return {"ok": True}

    @app.get("/api/changelog")
    def full_changelog():
        return updates.changelog()

    @app.post("/api/updates/install")
    def install_update():
        if not U.root or not U.available:
            raise HTTPException(400, "There's no update to install.")
        if running := S.jobs.running("update"):
            return {"job_id": running[0].id}
        return {"job_id": S.jobs.start("update", lambda job: U.install(
            job, lambda: [j for j in S.jobs.running() if j.kind != "update"], window.close))}

    # ---------- config ----------
    def config_view() -> dict:
        d = S.cfg.model_dump(mode="json", exclude={"elevenlabs_api_key"})
        d["has_api_key"] = bool(S.cfg.elevenlabs_api_key)
        d["precise_fcpxml_supported"] = fcpxml_mod.PRECISE_FCPXML_SUPPORTED
        return d

    @app.get("/api/config")
    def get_config():
        return config_view()

    @app.put("/api/config")
    def put_config(body: ConfigUpdate):
        upd = body.model_dump(exclude_none=True)
        if "elevenlabs_api_key" in upd:
            upd["elevenlabs_api_key"] = upd["elevenlabs_api_key"].strip() or None
        S.configure(**upd)
        return config_view()

    # ---------- projects ----------
    @app.get("/api/projects")
    def list_projects():
        return [r.model_dump(mode="json") for r in S.store.recents()]

    @app.post("/api/projects")
    def new_project(body: NewProject):
        path = Path(body.media_path.strip().strip('"'))
        if not path.is_file():
            raise HTTPException(400, f"File not found: {path}")
        try:
            p = S.store.create(path)
        except Exception as e:
            raise HTTPException(400, f"Couldn't read that file as audio/video ({type(e).__name__}).")
        return {"project": p.model_dump(mode="json"), "view": S.view(p), "media_missing": False}

    @app.get("/api/projects/{pid}")
    def get_project(pid: str):
        return project_view(S.load(pid))

    def project_view(p: Project) -> dict:
        return {"project": p.model_dump(mode="json"), "view": S.view(p), "media_missing": S.store.media_missing(p),
                "can_sharpen": can_sharpen(p)}

    def can_sharpen(p: Project) -> bool:
        """Whether this project's word times came from the speech model and the aligner can sharpen them."""
        t = p.transcript
        return bool(t and t.timing != "aligned" and align.supports(t.language) and align.ready(S.places))

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        S.load(pid)
        S.store.delete(pid)
        return {"ok": True}

    @app.post("/api/projects/{pid}/relink")
    def relink(pid: str, body: Relink):
        p = S.store.relink(S.load(pid), Path(body.media_path.strip().strip('"')))
        return {"project": p.model_dump(mode="json"), "view": S.view(p), "media_missing": False}

    # ---------- transcription ----------
    def make_transcriber(engine: str, model: str | None):
        if engine == "elevenlabs":
            from .transcribe.elevenlabs import ElevenLabsTranscriber
            return ElevenLabsTranscriber(S.cfg.elevenlabs_api_key, model or S.cfg.elevenlabs_model_id)
        from .transcribe import registry
        return registry.make_transcriber(engine, model, S.places)

    @app.post("/api/projects/{pid}/transcribe")
    def transcribe(pid: str, body: TranscribeReq):
        S.load(pid)
        if any(j.project == pid for j in S.jobs.running("transcribe")):
            raise HTTPException(409, "This project is already being transcribed.")
        if body.engine != "elevenlabs" and S.jobs.running("move"):
            raise HTTPException(409, "Your offline files are being moved. Try again when that's finished.")
        tx = make_transcriber(body.engine, body.model)
        return {"job_id": S.jobs.start("transcribe", run_transcription(
            S.store, pid, tx, S.places, lock=S.lock(pid), versions=S.versions,
            after_save=lambda: S.histories.pop(pid, None), gpu=S.gpu, uploads=S.uploads), project=pid)}

    @app.post("/api/projects/{pid}/retime")
    def retime(pid: str):
        S.transcribed(pid)
        return {"job_id": S.jobs.start("retime", run_retime(
            S.store, pid, S.places, S.cfg.padding_ms, lock=S.lock(pid),
            after_save=lambda: S.histories.pop(pid, None), gpu=S.gpu), project=pid)}

    @app.get("/api/jobs")
    def running_jobs():
        """What's running now, so a refreshed page can pick up where it was."""
        return [j.model_dump(mode="json") for j in S.jobs.running()]

    @app.get("/api/jobs/{jid}")
    def job(jid: str):
        try:
            return S.jobs.get(jid).model_dump(mode="json")
        except KeyError:
            raise HTTPException(404, "Job not found")

    @app.post("/api/jobs/{jid}/cancel")
    def cancel_job(jid: str):
        S.jobs.cancel(jid)
        return {"ok": True}

    # ---------- edits ----------
    def style_fields(edits, style: str, ms: int | None) -> dict:
        """Cut fields for a chosen style; gap/crossfade lengths default to the config's."""
        if style == "plain":
            return {"style": "plain", "style_ms": None}
        if style in ("gap", "crossfade") and ms is None:
            ms = S.cfg.gap_ms if style == "gap" else S.cfg.crossfade_ms
        if style == "crossfade":
            ms = max(5, min(100, ms))
        if style == "gap":
            ms = max(1, ms)
        rev = max((c.style_rev for c in edits.cuts), default=0) + 1
        return {"style": style, "style_ms": ms if style in ("gap", "crossfade") else None, "style_rev": rev}

    def tidy(p: Project, edits: EditState) -> Project:
        """The project with these edits, minus any blip left between two cuts."""
        words = p.transcript.words if p.transcript else []
        within = max(E.SLIVER_S, S.cfg.padding_ms / 1000 + 0.05)  # two cuts side by side leave the padding
        return p.model_copy(update={"edits": E.close_slivers(edits, words, p.media.sample_rate,
                                                             p.media.total_samples, within)})

    @app.post("/api/projects/{pid}/cut")
    def cut(pid: str, body: CutReq):
        def fn(p: Project) -> Project:
            words = p.transcript.words
            if not (0 <= body.first_word < len(words) and 0 <= body.last_word < len(words)):
                raise HTTPException(400, "Word out of range")
            if body.origin == "filler":
                c = E.cut_for_filler(words, body.first_word, body.last_word, p.media.sample_rate,
                                     p.media.total_samples, env=S.envelope(p))
            else:
                c = E.cut_for_words(words, body.first_word, body.last_word, p.media.sample_rate,
                                    p.media.total_samples, S.cfg.padding_ms, body.origin, env=S.envelope(p))
            c = c.model_copy(update=style_fields(p.edits, body.style, body.ms))
            return tidy(p, E.apply_cut(p.edits, c))
        S.transcribed(pid)
        return S.view(S.mutate(pid, fn))

    @app.post("/api/projects/{pid}/cut-style")
    def cut_style(pid: str, body: CutStyleReq):
        """Set the style of every cut overlapping [start, end) (one merged join), as one undo step."""
        def fn(p: Project) -> Project:
            hit = [c for c in p.edits.cuts if c.start < max(body.end, body.start + 1) and c.end > body.start]
            if not hit:
                raise HTTPException(400, "There's no cut there.")
            upd = style_fields(p.edits, body.style, body.ms)
            ids = {c.id for c in hit}
            cuts = [c.model_copy(update=upd) if c.id in ids else c for c in p.edits.cuts]
            return p.model_copy(update={"edits": p.edits.model_copy(update={"cuts": cuts})})
        return S.view(S.mutate(pid, fn))

    @app.post("/api/projects/{pid}/cut-range")
    def cut_range(pid: str, body: RangeReq):
        """Cut an exact sample range (selected on the waveform)."""
        def fn(p: Project) -> Project:
            total, sr = p.media.total_samples, p.media.sample_rate
            s, e = sorted((max(0, min(body.start, total)), max(0, min(body.end, total))))
            if e <= s:
                raise HTTPException(400, "Select a range to cut.")
            words = p.transcript.words if p.transcript else []
            ids = [w.id for w in words if round(w.start * sr) >= s and round(w.end * sr) <= e]
            c = Cut(id=E.new_cut_id(), start=s, end=e, origin="range", word_ids=ids)
            return tidy(p, E.apply_cut(p.edits, c))
        return S.view(S.mutate(pid, fn))

    @app.post("/api/projects/{pid}/restore")
    def restore(pid: str, body: RangeReq):
        return S.view(S.mutate(pid, lambda p: p.model_copy(update={"edits": E.restore(p.edits, body.start, body.end)})))

    @app.post("/api/projects/{pid}/expose")
    def expose(pid: str, body: RangeReq):
        def fn(p: Project) -> Project:
            words = p.transcript.words if p.transcript else []
            return tidy(p, E.expose(p.edits, body.start, body.end, words, p.media.sample_rate))
        return S.view(S.mutate(pid, fn))

    @app.post("/api/projects/{pid}/trim")
    def trim(pid: str, body: TrimReq):
        def fn(p: Project) -> Project:
            s = max(0, min(body.start, p.media.total_samples))
            e = max(0, min(body.end, p.media.total_samples))
            return tidy(p, E.trim_cut(p.edits, body.cut_id, s, e))
        return S.view(S.mutate(pid, fn))

    def _step(pid: str, which: str) -> dict:
        with S.lock(pid):
            p = S.load(pid)
            h = S.history(pid)
            cur = ProjectState.of(p)
            st = h.undo(cur) if which == "undo" else h.redo(cur)
            if st is not None:
                p = S.store.save(st.apply_to(p))
            return S.view(p)

    @app.post("/api/projects/{pid}/undo")
    def undo(pid: str):
        return _step(pid, "undo")

    @app.post("/api/projects/{pid}/redo")
    def redo(pid: str):
        return _step(pid, "redo")

    # ---------- versions ----------
    @app.get("/api/projects/{pid}/versions")
    def versions(pid: str):
        return S.versions.view(S.load(pid))

    @app.post("/api/projects/{pid}/versions")
    def save_version(pid: str, body: VersionReq):
        with S.lock(pid):
            p, v = S.versions.save(S.transcribed(pid), body.name)
            return {**S.versions.view(p), "saved": v.name}

    @app.post("/api/projects/{pid}/versions/{vid}/restore")
    def restore_version(pid: str, vid: str):
        with S.lock(pid), found_version():
            p, kept = S.versions.restore(S.load(pid), vid)
            S.histories.pop(pid, None)  # undo steps belong to the state we just left
            return {**project_view(p), "kept": kept.name if kept else None}

    @app.patch("/api/projects/{pid}/versions/{vid}")
    def rename_version(pid: str, vid: str, body: VersionReq):
        with S.lock(pid), found_version():
            S.versions.rename(pid, vid, body.name)
            return S.versions.view(S.load(pid))

    @app.delete("/api/projects/{pid}/versions/{vid}")
    def delete_version(pid: str, vid: str):
        with S.lock(pid), found_version():
            S.versions.delete(pid, vid)
            return S.versions.view(S.load(pid))

    @contextlib.contextmanager
    def found_version():
        try:
            yield
        except KeyError:
            raise HTTPException(404, "That version no longer exists.")

    # ---------- fillers ----------
    def live_fillers(p: Project) -> dict:
        words = p.transcript.words
        sr = p.media.sample_rate
        # A silenced filler isn't heard any more, so it no longer counts as a live match.
        tm = E.TimeMapper(E.unmuted_ranges(E.output_plan(p.edits, p.media.total_samples, sr)))
        found = find_fillers(words, S.cfg.filler_categories)
        removed = E.removed_word_ids(p.edits, words, sr)
        out = {}
        for key, cat in S.cfg.filler_categories.items():
            matches = [m for m in found.get(key, [])
                       if not all(words[i].id in removed for i in range(m.first, m.last + 1))
                       and tm.clip(round(words[m.first].start * sr), max(round(words[m.last].end * sr),
                                                                        round(words[m.first].start * sr) + 1))]
            out[key] = {"label": cat.label, "default_on": cat.default_on,
                        "matches": [{"first": m.first, "last": m.last} for m in matches]}
        return out

    @app.get("/api/projects/{pid}/fillers")
    def fillers(pid: str):
        return live_fillers(S.transcribed(pid))

    @app.post("/api/projects/{pid}/fillers/remove")
    def remove_fillers(pid: str, body: FillerRemoveReq):
        def fn(p: Project) -> Project:
            live = live_fillers(p)
            st = p.edits
            upd = style_fields(p.edits, body.style, body.ms)
            env = S.envelope(p)
            for key in body.categories:
                for m in live.get(key, {}).get("matches", []):
                    c = E.cut_for_filler(p.transcript.words, m["first"], m["last"],
                                         p.media.sample_rate, p.media.total_samples, env=env)
                    st = E.apply_cut(st, c.model_copy(update=upd))
            return tidy(p, st)
        S.transcribed(pid)
        return S.view(S.mutate(pid, fn))

    # ---------- corrections ----------
    @app.post("/api/projects/{pid}/correct")
    def correct(pid: str, body: CorrectReq):
        p0 = S.transcribed(pid)
        if not 0 <= body.word_id < len(p0.transcript.words):
            raise HTTPException(400, "Word out of range")
        original = p0.transcript.words[body.word_id].display
        p = S.mutate(pid, lambda p: p.model_copy(
            update={"transcript": corrections.correct_word(p.transcript, body.word_id, body.text)}))
        # Offer "replace all" for occurrences that would actually change (case-only fixes included).
        others = [i for i in corrections.find_occurrences(p.transcript, original)
                  if i != body.word_id and p.transcript.words[i].display != body.text] \
            if original.strip() and original != body.text else []
        return {**S.view(p), "original": original, "other_occurrences": len(others)}

    @app.post("/api/projects/{pid}/replace-all")
    def replace_all(pid: str, body: ReplaceReq):
        S.transcribed(pid)
        count = {"n": 0}

        def fn(p: Project) -> Project:
            t, n = corrections.replace_all(p.transcript, body.find, body.replace)
            count["n"] = n
            return p.model_copy(update={"transcript": t})
        p = S.mutate(pid, fn)
        return {"count": count["n"], "view": S.view(p)}

    @app.post("/api/projects/{pid}/speakers")
    def speakers(pid: str, body: SpeakerReq):
        S.transcribed(pid)
        p = S.mutate(pid, lambda p: p.model_copy(
            update={"transcript": corrections.rename_speaker(p.transcript, body.id, body.name.strip() or body.id)}))
        return S.view(p)

    # ---------- media ----------
    @app.get("/api/projects/{pid}/audio")
    def audio(pid: str, start: int, end: int):
        p = S.load(pid)
        if end - start > MAX_CHUNK_SECONDS * p.media.sample_rate or end < start:
            raise HTTPException(400, f"Chunk must be 0–{MAX_CHUNK_SECONDS} s")
        return Response(media.pcm_chunk(S.working_wav(p), start, end), media_type="audio/wav",
                        headers={"Cache-Control": "no-store"})

    @app.get("/api/projects/{pid}/peaks")
    def peaks(pid: str, start: int, end: int, buckets: int):
        p = S.load(pid)
        return media.peaks(S.working_wav(p), start, end, min(max(buckets, 1), 8192))

    @app.get("/api/projects/{pid}/peaks-edited")
    def peaks_edited(pid: str, out_start: int, out_end: int, buckets: int):
        p = S.load(pid)
        plan = E.output_plan(p.edits, p.media.total_samples, p.media.sample_rate)
        return media.edited_peaks(S.working_wav(p), plan, out_start, out_end, min(max(buckets, 1), 8192))

    @app.get("/api/projects/{pid}/media")
    def video(pid: str):
        p = S.load(pid)
        if not p.media.has_video:
            raise HTTPException(404, "Audio-only project")
        path = media.ensure_preview(S.store.dir(pid), p.media) or Path(p.media.path)
        return FileResponse(path)

    # ---------- export ----------
    @app.post("/api/projects/{pid}/export")
    def export(pid: str, body: ExportReq):
        p = S.load(pid)
        if S.store.media_missing(p):
            raise HTTPException(400, "The media file is missing. Relink it first.")
        if body.fcpxml and body.fcpxml_mode == "precise" and not fcpxml_mod.PRECISE_FCPXML_SUPPORTED:
            raise HTTPException(400, "Precise timelines aren't supported by Resolve; use frame-snapped.")
        if (body.srt or body.txt) and p.transcript is None:
            raise HTTPException(400, "Transcribe the project before exporting subtitles or text.")
        if body.video and not p.media.has_video:
            raise HTTPException(400, "This recording has no picture, so there's no video to export.")
        sr = p.media.sample_rate
        fps = body.fps or p.media.fps or S.cfg.default_fps
        plan = E.output_plan(p.edits, p.media.total_samples, sr)
        out_dir = Path(body.out_dir) if body.out_dir else Path(p.media.path).parent
        out_dir.mkdir(parents=True, exist_ok=True)
        base = out_dir / f"{p.name} - Fillers Removed"
        wanted = [ext for ext, on in ((".wav", body.wav), (".mp4", body.video)) if on]
        if any(Path(f"{base}{ext}").resolve() == Path(p.media.path).resolve() for ext in wanted):
            raise HTTPException(400, "Export would overwrite the original media.")
        if body.video and not E.plan_length(plan):
            raise HTTPException(400, "Everything is cut, so there's no video to export.")
        files = []
        removed = E.removed_word_ids(p.edits, p.transcript.words, sr) if p.transcript else set()
        if body.wav:
            files.append(render_plan(S.working_wav(p), plan, Path(f"{base}.wav")))
        if body.fcpxml:
            files.append(fcpxml_mod.write_fcpxml(p, plan, body.fcpxml_mode, fps, Path(f"{base}.fcpxml")))
        if body.srt:
            srt_plan = plan
            if body.srt_timing == "timeline" and body.fcpxml_mode == "snapped":
                srt_plan = E.snap_plan(plan, sr, fps, total=p.media.total_samples)
            files.append(write_srt(p.transcript, srt_plan, sr, Path(f"{base}.srt"),
                                   body.words_per_caption or S.cfg.words_per_caption,
                                   body.max_chars or S.cfg.max_chars_per_line, body.speaker_names, removed))
        if body.txt:
            files.append(write_txt(p.transcript, plan, sr, Path(f"{base}.txt"), removed))
        result = {"files": [str(f) for f in files], "out_dir": str(out_dir),
                  "duration": E.plan_length(plan) / sr, "job_id": None}
        if not body.video:
            return result

        def render(job):  # minutes of work for long recordings: progress and cancel
            job.progress(0.0, "Reading the sound…")
            mp4 = render_video(p.media, S.working_wav(p), plan, Path(f"{base}.mp4"),
                               S.store.dir(pid) / "cache", job.progress)
            return {**result, "files": [str(mp4), *result["files"]]}
        return {**result, "job_id": S.jobs.start("export", render, project=pid)}

    # ---------- local models ----------
    @app.get("/api/models")
    def models():
        from .transcribe import registry
        inst = set(registry.installed(S.places))
        jobs = _download_jobs()
        return [{**m.model_dump(exclude={"initial_prompt"}), "installed": m.id in inst,
                 "available": registry.runtime_available(m.engine), "job_id": jobs.get(m.id)}
                for m in registry.CATALOG if registry.usable(S.places, m)]

    def _download_jobs() -> dict[str, str]:
        """Model id -> running download job, so a page opened later can follow it."""
        return {j.kind.removeprefix("download:"): j.id for j in S.jobs.running()
                if j.kind.startswith("download:")}

    @app.get("/api/local")
    def local():
        """Everything the Models page shows about offline transcription."""
        from .transcribe import registry
        root, jobs = S.places.root, _download_jobs()
        try:
            free = fetch.free_space(root)
        except OSError:
            free = None  # the drive isn't connected

        def row(m):
            linked = S.places.linked.get(m.id)
            ready = local_files.model_ready(S.places, m.id)
            available = registry.runtime_available(m.engine)
            return {**m.model_dump(exclude={"initial_prompt", "hf_repo"}), "installed": ready, "available": available,
                    "allowed": registry.usable(S.places, m), "linked": linked, "lost": bool(linked and not ready),
                    "download_gb": registry.download_size(S.places, m.id) / 1e9,
                    "libraries_gb": _library_size(m) / 1e9, "job_id": jobs.get(m.id)}
        moving = S.jobs.running("move")
        return {"root": str(root), "is_default": S.cfg.local_dir is None, "free_gb": None if free is None else free / 1e9,
                "hard_drive": local_files.is_hard_drive(root), "gpu": local_files.nvidia_card(),
                "can_install": packs.supported(), "accepted": S.cfg.noncommercial_accepted,
                "to_move": bool(local_files.ours(root)) if free is not None else False,
                "restart": bool(S.cfg.leftovers), "move_job": moving[0].id if moving else None,
                "models": [row(m) for m in [*registry.CATALOG, registry.TIMING]]}

    def _last_user(m) -> bool:
        """Whether nothing else on this PC needs the libraries this model runs on."""
        from .transcribe import registry
        return not any(o.id != m.id and o.engine == m.engine and local_files.model_ready(S.places, o.id)
                       for o in [*registry.CATALOG, registry.TIMING])

    def _library_size(m) -> int:
        """Bytes that go along when this model is deleted."""
        pack = packs.PACK_FOR[m.engine]
        ours = packs.pack_ready(S.places, pack) and f"libraries:{pack}" not in S.places.linked
        return local_files.manifest()["packs"][pack]["unpacked"] if ours and _last_user(m) else 0

    def _idle(what: str) -> None:
        busy = [j for j in S.jobs.running() if j.kind.split(":")[0] in ("transcribe", "retime", "download", "move")]
        if busy:
            raise HTTPException(409, f"Fillers is still transcribing or downloading. {what} when that's finished.")

    @app.post("/api/local/folder")
    def set_folder(body: FolderReq):
        """Use another folder for offline files. What's already downloaded moves along, or is used where it is."""
        _idle("Change the folder")
        old, new = S.places.root, local_files.choose_root(body.path)
        if new.resolve() == old.resolve():
            return {"root": str(new), "job_id": None}

        def switch() -> None:
            linked = dict(S.cfg.linked_files)
            if not body.move:
                for d in local_files.ours(old):
                    if (d / local_files.MARKER).exists():
                        lib = d.parent.name == "libraries"
                        linked.setdefault(f"libraries:{d.name.split('-')[0]}" if lib else d.name, str(d))
            for d in local_files.ours(new):  # copies already in the new folder win
                if (d / local_files.MARKER).exists():
                    linked.pop(d.name, None)
                    linked.pop(f"libraries:{d.name.split('-')[0]}", None)
            S.configure(local_dir=new, linked_files=linked)
            packs.activate(S.places)

        if not body.move or not local_files.ours(old):
            switch()
            return {"root": str(new), "job_id": None}

        def move(job):
            originals = local_files.move_files(old, new, job)
            switch()
            S.discard(originals)
        return {"root": str(new), "job_id": S.jobs.start("move", move)}

    @app.post("/api/local/find")
    def find_models(body: FolderReq):
        """Models someone already has, in a folder of theirs."""
        from .transcribe import registry
        folder = Path(body.path.strip().strip('"'))
        if not body.path.strip() or not folder.is_dir():
            raise HTTPException(400, "That folder doesn't exist.")
        found = local_files.find_models(folder)
        return [{"id": m.id, "name": m.name, "commercial": m.commercial, "path": found[m.id],
                 "allowed": registry.usable(S.places, m), "installed": local_files.model_ready(S.places, m.id)}
                for m in [*registry.CATALOG, registry.TIMING] if m.id in found]

    @app.post("/api/local/use")
    def use_models(body: UseReq):
        """Use models where they are. They're checked again here, and never copied, changed or deleted."""
        from .transcribe import registry
        linked = dict(S.cfg.linked_files)
        for mid, path in body.models.items():
            m = registry.spec(mid)
            _allow(m, body.accept)
            if local_files.find_models(Path(path)).get(mid) != str(Path(path)):
                raise HTTPException(400, f"{m.name} isn't in {path} any more.")
            linked[mid] = str(Path(path))
        S.configure(linked_files=linked)
        return {"ok": True}

    def _allow(m, accept: bool) -> None:
        from .transcribe import registry
        if not registry.usable(S.places, m):
            raise HTTPException(400, f"{m.name} is for non-commercial use only, and Fillers is set up for paid work.")
        if not m.commercial and not S.cfg.noncommercial_accepted:
            if not accept:
                raise HTTPException(400, f"{m.name} is for non-commercial use only. Accept that first.")
            S.configure(noncommercial_accepted=True)

    @app.post("/api/models/{mid}/download")
    def download_model(mid: str, accept: bool = False):
        from .transcribe import registry
        s = registry.spec(mid)
        if not registry.runtime_available(s.engine) and not packs.supported():
            raise HTTPException(400, "Local transcription isn't installed. Run setup_local_models.bat first.")
        if mid in (running := _download_jobs()):
            return {"job_id": running[mid]}  # already downloading: follow that one
        _allow(s, accept)
        if S.jobs.running("move"):
            raise HTTPException(409, "Your offline files are being moved. Download when that's finished.")
        if S.cfg.leftovers and not registry.runtime_available(s.engine):
            raise HTTPException(409, "Close Fillers and open it again first, so it can finish removing old files.")

        def run(job):
            with S.downloads.turn(job, "Waiting for the other download…"):
                registry.download(S.places, mid, job)
        return {"job_id": S.jobs.start(f"download:{mid}", run)}

    @app.delete("/api/models/{mid}")
    def delete_model(mid: str):
        from .transcribe import registry
        m = registry.spec(mid)
        _idle("Delete it")
        if mid in S.cfg.linked_files:  # their own copy: stop using it, never delete it
            S.configure(linked_files={k: v for k, v in S.cfg.linked_files.items() if k != mid})
            return {"ok": True}
        pack = packs.pack_dir(S.places, packs.PACK_FOR[m.engine]) if _library_size(m) else None
        S.discard([S.places.model(mid), *([pack] if pack else [])])
        packs.activate(S.places)
        return {"ok": True}

    # ---------- native pickers ----------
    @app.post("/api/pick-file")
    def pick_file():
        return {"path": pick("file")}

    @app.post("/api/pick-files")
    def pick_files():
        return {"paths": list(pick("files") or [])}

    @app.post("/api/pick-folder")
    def pick_folder():
        return {"path": pick("folder")}

    @app.post("/api/open-folder")
    def open_folder(body: Relink):
        import os
        path = Path(body.media_path)
        if path.is_dir():
            os.startfile(str(path))  # Windows only; local app
        return {"ok": True}

    if FRONTEND_DIST.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
    return app


def _native_dialog(kind: str) -> str | tuple[str, ...] | None:
    """Windows file/folder picker (browsers can't reveal real paths)."""
    result: dict = {}

    def run():
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        if kind in ("file", "files"):
            ask = filedialog.askopenfilenames if kind == "files" else filedialog.askopenfilename
            result["path"] = ask(
                title="Choose audio or video",
                filetypes=[("Media", "*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.mp4 *.mov *.mkv *.mxf *.avi *.webm"),
                           ("All files", "*.*")])
        else:
            result["path"] = filedialog.askdirectory(title="Choose export folder")
        root.destroy()

    t = threading.Thread(target=run)
    t.start()
    t.join()
    return result.get("path") or None
