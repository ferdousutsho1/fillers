"""Find a file dropped into the browser on this PC.

Browsers never reveal a dropped file's path, only its name, size and modified time. Those three
together identify a file reliably, so the app searches likely folders for that combination and
works on the original in place (exports land next to it, as with Browse).
"""
from __future__ import annotations

import os
import sys
import time
from collections import deque
from pathlib import Path

SKIP_DIRS = {"node_modules", "__pycache__", "windows", "program files", "program files (x86)",
             "programdata", "appdata", "system volume information", "recovery", "perflogs"}
USER_FOLDERS = ("Desktop", "Downloads", "Videos", "Music", "Documents", "OneDrive")
MTIME_TOLERANCE_MS = 2000  # FAT/exFAT drives store times in 2-second steps


def local_drives() -> list[Path]:
    """Fixed and removable drives (never network or optical, which can stall a search)."""
    if sys.platform != "win32":
        return [Path("/")]
    import ctypes
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    out = []
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            if k32.GetDriveTypeW(root) in (2, 3):  # DRIVE_REMOVABLE, DRIVE_FIXED
                out.append(Path(root))
    return out


def candidate_roots(recent_media: list[Path], home: Path, drives: list[Path] | None = None) -> list[Path]:
    """Folders to search, most likely first: recent projects' folders, their parents,
    the usual user folders, then whole drives."""
    roots: list[Path] = []
    roots += [Path(m).parent for m in recent_media]
    roots += [Path(m).parent.parent for m in recent_media]
    roots += [home / f for f in USER_FOLDERS if (home / f).is_dir()]
    roots += local_drives() if drives is None else drives
    seen, out = set(), []
    for r in roots:
        key = os.path.normcase(str(r))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def _skip(name: str) -> bool:
    return name.startswith((".", "$")) or name.lower() in SKIP_DIRS


def find_file(name: str, size: int, modified_ms: float, roots: list[Path],
              time_limit: float = 25.0) -> Path | None:
    """First file under `roots` with this name (any case), exact size and modified time, or None
    if not found within `time_limit` seconds.

    One breadth-first search over all roots together: every root's own folder is listed first (in
    priority order), then their subfolders level by level. A file a few folders deep on a later
    drive is found long before the search has worked through every deep folder on an earlier one.
    """
    deadline = time.monotonic() + time_limit
    want = name.lower()
    walked: set[str] = set()
    queue = deque(str(r) for r in roots)
    while queue:
        if time.monotonic() > deadline:
            return None
        folder = queue.popleft()
        key = os.path.normcase(folder)
        if key in walked:
            continue
        walked.add(key)
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    if not _skip(e.name):
                        queue.append(e.path)
                elif e.name.lower() == want:
                    st = e.stat()
                    if st.st_size == size and abs(st.st_mtime * 1000 - modified_ms) <= MTIME_TOLERANCE_MS:
                        return Path(e.path)
            except OSError:
                continue
    return None
