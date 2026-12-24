"""Saved versions of a project: its transcript and edits at one moment, kept in <project>/versions/<id>.json.

Going back to a version never loses work: whatever isn't saved anywhere yet is kept as an automatic version
first. A new transcription does the same, so transcripts from different models sit side by side.
"""
from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel

from .edits import output_plan, plan_length
from .models import EditState, Project, Transcript
from .project_store import ProjectStore

_ID = re.compile(r"[0-9a-f]{12}")
MAX_NAME = 80


class VersionInfo(BaseModel):
    id: str
    name: str
    created: datetime
    kind: Literal["manual", "auto"]
    engine: str
    model: str
    words: int
    fillers: int  # um/uh-type words the model wrote down: what tells transcripts apart most
    cuts: int
    duration: float  # edited length, seconds


class Version(VersionInfo):
    digest: str
    transcript: Transcript
    edits: EditState

    def info(self) -> VersionInfo:
        return VersionInfo(**{k: getattr(self, k) for k in VersionInfo.model_fields})


def digest(p: Project) -> str:
    """Same digest = same transcript and same edits."""
    h = hashlib.sha1(p.transcript.model_dump_json().encode("utf-8"))
    h.update(p.edits.model_dump_json().encode("utf-8"))
    return h.hexdigest()


def model_label(t: Transcript) -> str:
    if t.engine == "elevenlabs":
        return t.model.replace("_", " ").capitalize()  # scribe_v3 -> Scribe v3
    from .transcribe import registry
    try:
        return registry.spec(t.model).name
    except ValueError:
        return t.model


class VersionStore:
    """`count_fillers` tells how many filler words a transcript has (it depends on the settings)."""

    def __init__(self, store: ProjectStore, count_fillers: Callable[[Transcript], int] = lambda t: 0):
        self.store = store
        self.count_fillers = count_fillers

    def _dir(self, pid: str) -> Path:
        return self.store.dir(pid) / "versions"

    def _path(self, pid: str, vid: str) -> Path:
        if not _ID.fullmatch(vid):
            raise KeyError(vid)
        return self._dir(pid) / f"{vid}.json"

    def _write(self, pid: str, v: Version) -> None:
        path = self._path(pid, v.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(v.model_dump_json(), encoding="utf-8")
        os.replace(tmp, path)

    def _all(self, pid: str) -> list[Version]:
        out = []
        for f in self._dir(pid).glob("*.json"):
            try:
                out.append(Version.model_validate_json(f.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                continue  # an unreadable version must not hide the others
        out.sort(key=lambda v: v.created, reverse=True)
        return out

    def get(self, pid: str, vid: str) -> Version:
        path = self._path(pid, vid)
        if not path.exists():
            raise KeyError(vid)
        return Version.model_validate_json(path.read_text(encoding="utf-8"))

    def view(self, p: Project) -> dict:
        """Newest first. `current`: the version identical to the project as it is now (None: unsaved changes);
        `base`: the version the project was last saved to or restored from."""
        versions = self._all(p.id)
        now = digest(p) if p.transcript else None
        same = [v.id for v in versions if v.digest == now]
        ids = {v.id for v in versions}
        current = p.version_id if p.version_id in same else (same[0] if same else None)
        return {"versions": [{**v.info().model_dump(mode="json"), "label": model_label(v.transcript)} for v in versions],
                "current": current, "base": p.version_id if p.version_id in ids else None}

    def save(self, p: Project, name: str = "", kind: Literal["manual", "auto"] = "manual") -> tuple[Project, Version]:
        """Save the project's state as a version. Returns the project, now based on it (and stored)."""
        if p.transcript is None:
            raise ValueError("Transcribe the project before saving a version.")
        name = name.strip()[:MAX_NAME]
        if not name:
            used = {v.name for v in self._all(p.id)}
            n = 1
            while f"Version {n}" in used:
                n += 1
            name = f"Version {n}"
        plan = output_plan(p.edits, p.media.total_samples, p.media.sample_rate)
        v = Version(id=uuid.uuid4().hex[:12], name=name, created=datetime.now(), kind=kind,
                    engine=p.transcript.engine, model=p.transcript.model, words=len(p.transcript.words),
                    fillers=self.count_fillers(p.transcript), cuts=len(p.edits.cuts),
                    duration=plan_length(plan) / p.media.sample_rate,
                    digest=digest(p), transcript=p.transcript, edits=p.edits)
        self._write(p.id, v)
        return self.store.save(p.model_copy(update={"version_id": v.id})), v

    def keep(self, p: Project, name: str) -> Version | None:
        """Save the state as an automatic version unless it's already in one (or there's nothing to save)."""
        if p.transcript is None:
            return None
        now = digest(p)
        if any(v.digest == now for v in self._all(p.id)):
            return None
        return self.save(p, name, "auto")[1]

    def restore(self, p: Project, vid: str) -> tuple[Project, Version | None]:
        """Put a version back. Returns the project and the automatic version made of unsaved work, if any."""
        v = self.get(p.id, vid)
        kept = self.keep(p, f"Before going back to “{v.name}”"[:MAX_NAME])
        return self.store.save(p.model_copy(update={
            "transcript": v.transcript, "edits": v.edits, "version_id": v.id})), kept

    def rename(self, pid: str, vid: str, name: str) -> None:
        name = name.strip()[:MAX_NAME]
        if not name:
            raise ValueError("Give the version a name.")
        # A version someone took the trouble to name is theirs now.
        self._write(pid, self.get(pid, vid).model_copy(update={"name": name, "kind": "manual"}))

    def delete(self, pid: str, vid: str) -> None:
        self.get(pid, vid)
        self._path(pid, vid).unlink()
