"""Local model catalog: download, list, delete, and build transcribers."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .. import packs
from ..fetch import Meter, client, fetch, need_space, remaining
from ..jobs import Job, UserError
from ..local_files import MARKER as COMPLETE_MARKER
from ..local_files import Places, manifest, model_ready

Engine = Literal["crisperwhisper", "faster-whisper"]

# Python modules each engine needs at runtime.
ENGINE_MODULES: dict[str, tuple[str, ...]] = {
    "crisperwhisper": ("crisperwhisper", "torch", "huggingface_hub"),
    "faster-whisper": ("faster_whisper", "huggingface_hub"),
}


class ModelSpec(BaseModel):
    id: str
    name: str
    size_gb: float
    engine: Engine
    hf_repo: str
    notes: str
    keeps_fillers: bool
    commercial: bool = False  # whether paid work may use it
    initial_prompt: str | None = None


_CW_NOTES = ("Writes down every um, uh, stumble and sound like laughter, so you can cut them.")

CATALOG: list[ModelSpec] = [
    ModelSpec(id="crisperwhisper", name="CrisperWhisper 2.0 large", size_gb=3.1, engine="crisperwhisper",
              hf_repo="nyralabs/CrisperWhisper2.0_large", keeps_fillers=True, notes=_CW_NOTES),
    ModelSpec(id="crisperwhisper-medium", name="CrisperWhisper 2.0 medium", size_gb=1.5, engine="crisperwhisper",
              hf_repo="nyralabs/CrisperWhisper2.0_medium", keeps_fillers=True,
              notes="Near-large quality at half the size. " + _CW_NOTES),
    ModelSpec(id="faster-whisper-large-v3", name="Whisper large-v3", size_gb=3.1, engine="faster-whisper",
              hf_repo="Systran/faster-whisper-large-v3",
              keeps_fillers=False, commercial=True,
              notes="Fast and accurate on clean speech.",
              # Nudges Whisper to write fillers instead of cleaning them up.
              initial_prompt="Umm, let me think, uh, like, hmm. Okay, so, um, here's what I, uh, mean."),
]

# Not a transcriber: lines words up with the sound, for every English transcript.
TIMING = ModelSpec(id="nyra-aligner-en", name="Sharper word timing", size_gb=1.3, engine="crisperwhisper",
                   hf_repo="nyralabs/nyra_forced_aligner_en", keeps_fillers=False,
                   notes="Makes cuts land exactly on the words, whichever model transcribed them. English only. "
                         "Comes with CrisperWhisper.")


def spec(model_id: str) -> ModelSpec:
    for m in [*CATALOG, TIMING]:
        if m.id == model_id:
            return m
    raise ValueError(f"Unknown local model: {model_id}")


def model_dir(where: Places | Path, model_id: str) -> Path:
    return Places.of(where).model(model_id)


def installed(where: Places | Path) -> list[str]:
    return [m.id for m in CATALOG if model_ready(Places.of(where), m.id)]


def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def runtime_available(engine: str) -> bool:
    return all(_has(n) for n in ENGINE_MODULES[engine])


def usable(where: Places | Path, s: ModelSpec) -> bool:
    """False for models whose licence rules out what this person does with Fillers."""
    return s.commercial or not Places.of(where).paid_work


def _wants(places: Places, model_id: str) -> tuple[list[str], str | None]:
    """The models and library pack still missing before `model_id` works."""
    s = spec(model_id)
    ids = [model_id] if s.commercial or model_id == TIMING.id else [model_id, TIMING.id]
    missing = [i for i in ids if not model_ready(places, i)]
    pack = packs.PACK_FOR[s.engine]
    return missing, None if runtime_available(s.engine) or not packs.supported() else pack


def download_size(where: Places | Path, model_id: str) -> int:
    """Bytes left to fetch, libraries included."""
    places = Places.of(where)
    missing, pack = _wants(places, model_id)
    return (sum(remaining(manifest()["models"][i]["files"], lambda f, i=i: places.model(i) / f["path"]) for i in missing)
            + (packs.download_size(places, pack) if pack else 0))


def download(where: Places | Path, model_id: str, job: Job) -> None:
    """Fetch a model and whatever it needs to run. Stopping keeps what has arrived."""
    places = Places.of(where)
    s = spec(model_id)
    if not usable(places, s):
        raise UserError(f"{s.name} is for non-commercial use only, and Fillers is set up for paid work.")
    for mid in [m for m in _wants(places, model_id)[0] if m in places.linked]:
        raise UserError(f"{spec(mid).name} isn't at {places.linked[mid]} any more. Find it again, or stop using "
                        "that copy and download a new one.")
    missing, pack = _wants(places, model_id)
    meter = Meter(job, s.name if missing else f"the libraries for {s.name}", download_size(places, model_id))
    models_left = sum(remaining(manifest()["models"][i]["files"], lambda f, i=i: places.model(i) / f["path"])
                      for i in missing)
    need_space(places.root, models_left + (packs.disk_size(places, pack) if pack else 0))
    if pack:
        packs.install(places, pack, meter)
        packs.activate(places)
    with client() as web:
        for mid in missing:
            d = places.model(mid)
            for f in manifest()["models"][mid]["files"]:
                fetch(web, f["url"], d / f["path"], f["size"], f["sha256"], meter)
            (d / COMPLETE_MARKER).write_text("ok")
    job.progress(1.0, f"{s.name} is ready")


def make_transcriber(engine: str, model: str | None, where: Places | Path):
    s = spec(model or "")
    if s not in CATALOG or engine != s.engine:
        raise ValueError(f"Model {s.id} runs on {s.engine}, not {engine}")
    if not usable(where, s):
        raise ValueError(f"{s.name} is for non-commercial use only, and Fillers is set up for paid work.")
    if s.id not in installed(where):
        raise ValueError(f"{s.name} is not downloaded yet. Get it on the Models page.")
    if not runtime_available(s.engine):
        raise ValueError("The libraries for local transcription are missing. Get them on the Models page.")
    if s.engine == "crisperwhisper":
        from .local_crisper import CrisperTranscriber
        return CrisperTranscriber(s, model_dir(where, s.id))
    from .local_faster_whisper import FasterWhisperTranscriber
    return FasterWhisperTranscriber(s, model_dir(where, s.id))
