"""App settings, stored in %APPDATA%\\TextCut\\config.json.

The ElevenLabs API key lives only in this file. Never log it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


def default_data_dir() -> Path:
    base = os.environ.get("TEXTCUT_DATA_DIR") or os.path.join(
        os.environ.get("APPDATA", str(Path.home())), "TextCut"
    )
    return Path(base)


class FillerCategory(BaseModel):
    label: str
    # Each pattern is either a regex matched against one normalised token,
    # or (when it contains a space) a sequence of exact tokens.
    patterns: list[str] = Field(default_factory=list)
    default_on: bool = False


def default_filler_categories() -> dict[str, FillerCategory]:
    cats = {
        "um": FillerCategory(label="um", patterns=[r"^(u+h?m+|e+r?m+)$"], default_on=True),
        "uh": FillerCategory(label="uh", patterns=[r"^u+h+$"], default_on=True),
        "hm": FillerCategory(label="hm", patterns=[r"^h+m+$"], default_on=True),
        "mm": FillerCategory(label="mm", patterns=[r"^m{2,}$"], default_on=True),
        "you know": FillerCategory(label="you know", patterns=["you know"]),
        "so": FillerCategory(label="so", patterns=[r"^so$"]),
        "like": FillerCategory(label="like", patterns=[r"^like$"]),
        "i mean": FillerCategory(label="I mean", patterns=["i mean"]),
        "well": FillerCategory(label="well", patterns=[r"^well$"]),
        "right": FillerCategory(label="right", patterns=[r"^right$"]),
        "sort of": FillerCategory(label="sort of", patterns=["sort of"]),
        "kind of": FillerCategory(label="kind of", patterns=["kind of"]),
        "mm-hmm": FillerCategory(label="mm-hmm", patterns=[r"^(mm+-?h+m+|mhm+|uh-?huh)$"]),
        # Special: handled in code (a word equal to the next word).
        "repeated": FillerCategory(label="Repeated words", patterns=[]),
    }
    return cats


class AppConfig(BaseModel):
    elevenlabs_api_key: str | None = None
    elevenlabs_model_id: str = "scribe_v3"
    port: int = 8765
    padding_ms: int = 30
    gap_ms: int = 250  # default length for "Gap" cuts
    crossfade_ms: int = 20  # default length for "Crossfade" cuts
    default_fps: float = 25.0
    words_per_caption: int = 6
    max_chars_per_line: int = 42
    theme: Literal["system", "dark", "light"] = "system"
    startup_animation: bool = True  # the logo clip while the app opens
    filler_categories: dict[str, FillerCategory] = Field(default_factory=default_filler_categories)
    data_dir: Path = Field(default_factory=default_data_dir)
    check_updates: bool = True
    seen_version: str | None = None  # the last version whose "what's new" was shown
    # ---------- offline transcription ----------
    local_dir: Path | None = None  # models and libraries; None means the data folder
    linked_files: dict[str, str] = Field(default_factory=dict)  # model id or "libraries:<pack>" -> used where it is
    leftovers: list[str] = Field(default_factory=list)  # moved or deleted folders still in use, removed at next start
    paid_work: bool = False  # leaves out everything licensed for non-commercial use only
    noncommercial_accepted: bool = False
    setup_done: bool = False  # the first-start questions were answered or skipped


def config_path() -> Path:
    return default_data_dir() / "config.json"


def load_config(path: Path | None = None) -> AppConfig:
    path = path or config_path()
    if path.exists():
        try:
            return AppConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            pass  # corrupt file: fall back to defaults rather than refusing to start
    return AppConfig()


def save_config(cfg: AppConfig, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)
