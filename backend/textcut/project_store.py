"""Project folders: <root>/<id>/project.json and <root>/<id>/cache/."""
from __future__ import annotations

import os
import uuid
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from . import media
from .models import Project


class ProjectSummary(BaseModel):
    id: str
    name: str
    media_path: str
    duration: float
    has_transcript: bool
    media_missing: bool
    modified: datetime


class ProjectStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def dir(self, project_id: str) -> Path:
        return self.root / project_id

    def create(self, media_path: Path) -> Project:
        media_path = Path(media_path)
        info = media.probe(media_path)
        now = datetime.now()
        p = Project(id=uuid.uuid4().hex[:12], name=media_path.stem, media=info, created=now, modified=now)
        (self.dir(p.id) / "cache").mkdir(parents=True, exist_ok=True)
        self.save(p, touch=False)
        return p

    def load(self, project_id: str) -> Project:
        path = self.dir(project_id) / "project.json"
        if not path.exists():
            raise KeyError(project_id)
        return Project.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, p: Project, touch: bool = True) -> Project:
        if touch:
            p = p.model_copy(update={"modified": datetime.now()})
        d = self.dir(p.id)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "project.json.tmp"
        tmp.write_text(p.model_dump_json(), encoding="utf-8")
        os.replace(tmp, d / "project.json")
        return p

    def media_missing(self, p: Project) -> bool:
        return not Path(p.media.path).exists()

    def recents(self, limit: int = 20) -> list[ProjectSummary]:
        out = []
        for f in self.root.glob("*/project.json"):
            try:
                p = Project.model_validate_json(f.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            out.append(ProjectSummary(id=p.id, name=p.name, media_path=p.media.path, duration=p.media.duration,
                                      has_transcript=p.transcript is not None,
                                      media_missing=self.media_missing(p), modified=p.modified))
        out.sort(key=lambda s: s.modified, reverse=True)
        return out[:limit]

    def relink(self, p: Project, new_path: Path) -> Project:
        info = media.probe(Path(new_path))
        if (abs(info.duration - p.media.duration) > 0.1 or info.sample_rate != p.media.sample_rate
                or info.has_video != p.media.has_video):
            raise ValueError("That file doesn't match the project's media (different length, sample rate or type).")
        p = p.model_copy(update={"media": info})
        return self.save(p)

    def delete(self, project_id: str) -> None:
        import shutil
        shutil.rmtree(self.dir(project_id), ignore_errors=True)
