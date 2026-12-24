"""Core data. Cut positions are integer sample indices at the source rate; end is exclusive."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Word(BaseModel):
    id: int
    text: str
    start: float  # seconds
    end: float
    speaker: str | None = None
    kind: Literal["word", "event"] = "word"
    corrected: str | None = None

    @property
    def display(self) -> str:
        return self.text if self.corrected is None else self.corrected


class Transcript(BaseModel):
    language: str = "en"
    engine: str
    model: str
    words: list[Word]
    speakers: dict[str, str] = Field(default_factory=dict)
    # "aligned": word times come from the forced aligner; "model": from the speech model (older projects)
    timing: Literal["model", "aligned"] = "model"


class Cut(BaseModel):
    id: str
    start: int
    end: int
    origin: Literal["text", "filler", "trim", "range"]
    word_ids: list[int] = Field(default_factory=list)
    # How the cut sounds. Old projects have none of these and load as plain cuts.
    style: Literal["plain", "silence", "gap", "crossfade"] = "plain"
    style_ms: int | None = None  # gap or crossfade length
    style_rev: int = 0  # when the style was set; the latest non-plain style wins in overlaps


class EditState(BaseModel):
    cuts: list[Cut] = Field(default_factory=list)


class MediaInfo(BaseModel):
    path: str
    duration: float
    sample_rate: int
    channels: int
    has_video: bool
    fps: float | None = None
    video_codec: str | None = None
    width: int | None = None
    height: int | None = None
    audio_codec: str
    total_samples: int


class Project(BaseModel):
    id: str
    name: str
    media: MediaInfo
    transcript: Transcript | None = None
    edits: EditState = Field(default_factory=EditState)
    version_id: str | None = None  # the saved version this state was last saved to or restored from
    created: datetime
    modified: datetime
