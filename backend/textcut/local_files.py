"""The offline folder: where models and their libraries live, moving it, and finding models already on this PC."""
from __future__ import annotations

import ctypes
import functools
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from .config import AppConfig
from .fetch import file_size, need_space
from .jobs import Job, UserError

MARKER = ".textcut-complete"
MAX_ROOT = 90  # Windows allows 260 characters in a path and the libraries need the rest
SCAN_DEPTH = 6
SCAN_SECONDS = 20.0
SKIP = {"windows", "$recycle.bin", "system volume information", "node_modules", "program files",
        "program files (x86)", "programdata", ".git"}


@functools.cache
def manifest() -> dict:
    """Every file the offline downloads consist of (written by packaging/lock_offline.py)."""
    return json.loads((Path(__file__).parent / "assets" / "offline.json").read_text(encoding="utf-8"))


class Places:
    """Where offline files are, read from the settings each time so a change applies at once."""

    def __init__(self, cfg: Callable[[], AppConfig]):
        self._cfg = cfg

    @classmethod
    def of(cls, where: "Places | Path") -> "Places":
        if isinstance(where, Places):
            return where
        cfg = AppConfig(data_dir=Path(where))
        return cls(lambda: cfg)

    @property
    def root(self) -> Path:
        cfg = self._cfg()
        return Path(cfg.local_dir or cfg.data_dir)

    @property
    def linked(self) -> dict[str, str]:
        """Models and libraries used where they are, outside the folder."""
        return self._cfg().linked_files

    @property
    def paid_work(self) -> bool:
        return self._cfg().paid_work

    @property
    def accepted(self) -> bool:
        return self._cfg().noncommercial_accepted

    def model(self, mid: str) -> Path:
        return Path(self.linked[mid]) if mid in self.linked else self.root / "models" / mid


# ---------- models already on this PC ----------

def _weights(mid: str) -> list[dict]:
    """The big files, whose exact sizes tell one model from another."""
    return [f for f in manifest()["models"][mid]["files"] if f["size"] > 1_000_000 and "json" not in f["path"]]


def _is_model(d: Path, mid: str) -> bool:
    files = manifest()["models"][mid]["files"]
    if any(file_size(d / f["path"]) != f["size"] for f in _weights(mid)):
        return False
    return all((d / f["path"]).is_file() for f in files if not f["path"].endswith(".md"))


def model_ready(places: Places, mid: str) -> bool:
    d = places.model(mid)
    return _is_model(d, mid) if mid in places.linked else (d / MARKER).exists()


def find_models(folder: Path) -> dict[str, str]:
    """Usable models in `folder` or below it, by id. Also looks inside Hugging Face's own cache layout."""
    found: dict[str, str] = {}
    end = time.monotonic() + SCAN_SECONDS
    level = [Path(folder)]
    for _ in range(SCAN_DEPTH + 1):
        deeper = []
        for d in level:
            if time.monotonic() > end:
                return found
            for mid in manifest()["models"]:
                if mid not in found and _is_model(d, mid):
                    found[mid] = str(d)
            try:
                with os.scandir(d) as entries:
                    deeper += [Path(e.path) for e in entries
                               if e.name.lower() not in SKIP and e.is_dir(follow_symlinks=False)]
            except OSError:
                pass  # no permission, or gone
        level = deeper
    return found


# ---------- the drive and the graphics card ----------

def is_hard_drive(folder: Path) -> bool | None:
    """True for a spinning drive, False for an SSD, None when Windows doesn't say."""
    if sys.platform != "win32":
        return None
    drive = Path(folder).absolute().drive
    if len(drive) != 2:
        return None  # a network folder
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = ctypes.c_void_p
    h = k.CreateFileW(f"\\\\.\\{drive}", 0, 3, None, 3, 0, None)
    if h in (None, ctypes.c_void_p(-1).value):
        return None
    try:
        query = (ctypes.c_uint32 * 3)(7, 0, 0)  # StorageDeviceSeekPenaltyProperty
        answer, n = (ctypes.c_uint32 * 3)(), ctypes.c_uint32()
        ok = k.DeviceIoControl(ctypes.c_void_p(h), 0x2D1400, query, 12, answer, 12, ctypes.byref(n), None)
        return bool(answer[2] & 0xFF) if ok else None
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


@functools.cache
def nvidia_card() -> str | None:
    """The NVIDIA graphics card's name, if there is one."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None


# ---------- choosing and moving the folder ----------

def ours(root: Path) -> list[Path]:
    """The model and library folders inside `root` that Fillers made; nothing else is ever touched."""
    from .packs import PACK_NAMES
    models = [root / "models" / mid for mid in manifest()["models"]]
    libs = root / "libraries"
    packs = [p for p in libs.iterdir() if p.is_dir() and p.name.split("-")[0] in PACK_NAMES] if libs.is_dir() else []
    return [p for p in models if p.is_dir()] + packs


def choose_root(folder: str) -> Path:
    """The folder to use for what someone picked: a subfolder when theirs already holds other things."""
    p = Path(folder.strip().strip('"'))
    if not folder.strip() or not p.is_absolute():
        raise UserError("Choose a folder first.")
    try:
        if p.exists() and any(p.iterdir()) and not ours(p) and p.name.lower() != "fillers":
            p = p / "Fillers"
    except OSError:
        raise UserError(f"Windows won't let Fillers read {p}. Choose another folder.")
    app = os.environ.get("FILLERS_ROOT")
    if app and p.resolve().is_relative_to(Path(app).resolve()):
        raise UserError("That's inside Fillers' own install folder, which updates replace. Choose another folder.")
    if len(str(p)) > MAX_ROOT:
        raise UserError("That folder's path is too long for Windows. Choose one closer to the top of the drive.")
    probe = p / ".fillers-test"
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe.write_text("")
        probe.unlink()
    except OSError:
        raise UserError(f"Windows won't let Fillers save files in {p}. Choose another folder.")
    return p


def _tree(d: Path) -> list[Path]:
    return [p for p in d.rglob("*") if p.is_file()]


def tree_size(d: Path) -> int:
    return sum(file_size(p) for p in _tree(d))


def long_path(p: Path) -> str:
    """A form of the path Windows accepts beyond 260 characters."""
    s = str(Path(p).absolute())
    return "\\\\?\\" + s if sys.platform == "win32" and not s.startswith("\\\\") else s


def remove_tree(d: Path) -> bool:
    """Delete a folder; False when something in it is still in use."""
    shutil.rmtree(long_path(d), ignore_errors=True)
    return not d.exists()


def move_files(old: Path, new: Path, job: Job) -> list[Path]:
    """Bring Fillers' models and libraries from `old` to `new`. Returns the originals still to be deleted.

    Nothing is deleted here: the caller first saves the new folder, so a stop at any point loses nothing.
    """
    todo = [p for p in ours(old) if not (new / p.relative_to(old)).exists()]
    renamed: list[tuple[Path, Path]] = []
    copied: list[tuple[Path, Path]] = []
    same_drive = old.absolute().drive.lower() == new.absolute().drive.lower()
    try:
        rest = []
        for src in todo:
            dst = new / src.relative_to(old)
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                if not same_drive:
                    raise OSError
                src.rename(dst)
                renamed.append((src, dst))
            except OSError:  # another drive, or libraries that are in use right now
                rest.append((src, dst))
        total = sum(tree_size(s) for s, _ in rest)
        if rest:
            need_space(new, total)
        done = 0
        for src, dst in rest:
            copied.append((src, dst))
            for f in _tree(src):
                to = dst / f.relative_to(src)
                os.makedirs(long_path(to.parent), exist_ok=True)
                with open(long_path(f), "rb") as a, open(long_path(to), "wb") as b:
                    while block := a.read(8 << 20):
                        b.write(block)
                        done += len(block)
                        job.progress(min(0.99, done / max(total, 1)),
                                     f"Moving… {done / 1e9:.1f} of {total / 1e9:.1f} GB")
        job.check_cancel()
    except BaseException as e:
        for _, dst in copied:
            remove_tree(dst)
        for src, dst in renamed:
            dst.rename(src)
        if isinstance(e, OSError):
            raise UserError(f"The files couldn't be moved ({e.strerror or e}). Everything is still where it was.")
        raise
    return [src for src, _ in copied]


def delete_all(root: Path) -> None:
    """What the uninstaller runs when asked to remove offline models too."""
    for p in ours(root):
        remove_tree(p)
    for d in (root / "models", root / "libraries", root):
        try:
            d.rmdir()  # only when empty
        except OSError:
            pass


if __name__ == "__main__":  # run by the uninstaller: "check" whether there is anything, or "delete" it
    from .config import load_config
    offline_root = Places(load_config).root
    if sys.argv[1:] == ["check"]:
        sys.exit(0 if ours(offline_root) else 3)
    if sys.argv[1:] == ["delete"]:
        delete_all(offline_root)
