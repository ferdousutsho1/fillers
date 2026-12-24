"""Libraries for offline transcription, downloaded on demand into the offline folder.

Each pack is a fixed list of wheels (assets/offline.json). They are unpacked side by side into one folder, which
goes at the end of Python's search path, so the app's own libraries always come first.
"""
from __future__ import annotations

import importlib
import os
import platform
import shutil
import sys
import zipfile
from pathlib import Path

from .fetch import Meter, client, fetch, file_size, need_space
from .local_files import MARKER, Places, long_path, manifest, remove_tree

PACK_FOR = {"faster-whisper": "whisper", "crisperwhisper": "verbatim"}
PACK_NAMES = tuple(PACK_FOR.values())


def wanted(name: str) -> bool:
    """Skip what's only for compiling against a library: over a gigabyte in PyTorch, with very long paths."""
    return not (name.startswith("torch/include/") or name.endswith((".lib", "/")))


def supported() -> bool:
    """The wheels are built for the Python that ships with the app."""
    return (sys.platform == "win32" and platform.machine().upper() == "AMD64"
            and f"{sys.version_info[0]}.{sys.version_info[1]}" == manifest()["python"])


def _folder_name(pack: str) -> str:
    return f"{pack}-{manifest()['packs'][pack]['version']}"


def pack_dir(places: Places, pack: str) -> Path:
    linked = places.linked.get(f"libraries:{pack}")
    if linked and Path(linked).name == _folder_name(pack):  # an older version left elsewhere is no use
        return Path(linked)
    return places.root / "libraries" / _folder_name(pack)


def pack_ready(places: Places, pack: str) -> bool:
    return (pack_dir(places, pack) / MARKER).exists()


def activate(places: Places) -> None:
    """Make installed packs importable, and forget ones that have gone."""
    if not supported():
        return
    dirs = [str(pack_dir(places, p)) for p in PACK_NAMES if pack_ready(places, p)]
    sys.path[:] = [p for p in sys.path if Path(p).parent.name != "libraries" or p in dirs]
    sys.path.extend(d for d in dirs if d not in sys.path)
    importlib.invalidate_caches()


def _wheel(d: Path, f: dict) -> Path:
    return d / ".wheels" / f["url"].rsplit("/", 1)[-1]


def _done(d: Path) -> set[str]:
    try:
        return set((d / ".unpacked").read_text().split())
    except OSError:
        return set()


def download_size(places: Places, pack: str) -> int:
    d = pack_dir(places, pack)
    done = _done(d)
    return 0 if pack_ready(places, pack) else sum(
        f["size"] - min(f["size"], file_size(Path(f"{_wheel(d, f)}.part")))
        for f in manifest()["packs"][pack]["files"] if f["sha256"] not in done)


def disk_size(places: Places, pack: str) -> int:
    """Room needed to install: everything unpacked, plus the largest wheel while it is being unpacked."""
    m = manifest()["packs"][pack]
    return 0 if pack_ready(places, pack) else m["unpacked"] + max(f["size"] for f in m["files"])


def install(places: Places, pack: str, meter: Meter) -> None:
    """Download and unpack what's missing. A stopped install carries on from the last finished wheel."""
    if pack_ready(places, pack):
        return
    d = pack_dir(places, pack)
    d.mkdir(parents=True, exist_ok=True)
    done = _done(d)
    with client() as web:
        for f in manifest()["packs"][pack]["files"]:
            if f["sha256"] in done:
                continue
            wheel = _wheel(d, f)
            fetch(web, f["url"], wheel, f["size"], f["sha256"], meter)
            _unpack(wheel, d, meter)
            wheel.unlink()
            with (d / ".unpacked").open("a") as log:
                log.write(f["sha256"] + "\n")
    shutil.rmtree(d / ".wheels", ignore_errors=True)
    (d / MARKER).write_text("ok")
    for old in d.parent.glob(f"{pack}-*"):  # libraries of an earlier version
        if old != d:
            remove_tree(old)


def _unpack(wheel: Path, d: Path, meter: Meter) -> None:
    base = Path(long_path(d))
    with zipfile.ZipFile(wheel) as z:
        for e in z.infolist():
            if not wanted(e.filename):
                continue
            parts = e.filename.split("/")
            if parts[0].endswith(".data"):  # only code belongs on the path; scripts and docs don't
                if len(parts) < 3 or parts[1] not in ("purelib", "platlib"):
                    continue
                parts = parts[2:]
            if ".." in parts or any(":" in p or "\\" in p for p in parts):
                raise ValueError(f"unsafe path in {wheel.name}")
            to = base.joinpath(*parts)
            os.makedirs(to.parent, exist_ok=True)
            with z.open(e) as a, open(to, "wb") as b:
                while block := a.read(8 << 20):
                    b.write(block)
                    meter.show("Unpacking the libraries…")
