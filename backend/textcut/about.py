"""What the Help menu needs: details for bug reports, the log folder, and licences."""
from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

from .local_files import nvidia_card

HERE = Path(__file__).resolve()
PLACES = (HERE.parents[1], HERE.parents[2])  # installed: next to the code; from source: the project folder


def windows() -> str:
    if sys.platform != "win32":
        return platform.platform()
    v = sys.getwindowsversion()
    # Windows 11 still calls itself 10; only the build number tells them apart.
    return f"Windows {11 if v.build >= 22000 else 10} {platform.win32_edition() or ''} (build {v.build})".replace("  ", " ")


def graphics() -> str:
    return nvidia_card() or "No NVIDIA card"


def licence() -> str:
    for p in PLACES:
        try:
            return (p / "LICENSE").read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def parts() -> list[dict]:
    """Everything inside the installer with its licence. The list is made by the build, so it's empty from source."""
    try:
        return json.loads((HERE.parents[1] / "licences.json").read_text(encoding="utf-8"))
    except OSError:
        return []
