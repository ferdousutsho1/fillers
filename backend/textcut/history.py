"""Undo/redo of the parts of a project that edits change."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .models import EditState, Project


class ProjectState(BaseModel):
    edits: EditState
    corrected: dict[int, str | None] = Field(default_factory=dict)  # word id -> corrected text
    speakers: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, p: Project) -> "ProjectState":
        t = p.transcript
        return cls(edits=p.edits,
                   corrected={w.id: w.corrected for w in t.words if w.corrected is not None} if t else {},
                   speakers=dict(t.speakers) if t else {})

    def apply_to(self, p: Project) -> Project:
        t = p.transcript
        if t is not None:
            words = [w.model_copy(update={"corrected": self.corrected.get(w.id)}) for w in t.words]
            t = t.model_copy(update={"words": words, "speakers": dict(self.speakers)})
        return p.model_copy(update={"edits": self.edits, "transcript": t})


class History:
    """push(state) before every change; undo/redo take the current state and return the one to restore."""

    def __init__(self, max_depth: int = 200):
        self.max_depth = max_depth
        self._undo: list[ProjectState] = []
        self._redo: list[ProjectState] = []

    def push(self, state: ProjectState) -> None:
        self._undo.append(state)
        if len(self._undo) > self.max_depth:
            del self._undo[0]
        self._redo.clear()

    def undo(self, current: ProjectState) -> ProjectState | None:
        if not self._undo:
            return None
        self._redo.append(current)
        return self._undo.pop()

    def redo(self, current: ProjectState) -> ProjectState | None:
        if not self._redo:
            return None
        self._undo.append(current)
        return self._redo.pop()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)
