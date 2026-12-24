"""Updates from GitHub releases: what's new, downloading the installer, checking it, and handing over to it."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from . import __version__
from .fetch import Meter, client, fetch, need_space
from .jobs import Job, UserError

REPO = "ferdousutsho1/fillers"
EVERY = 24 * 3600.0
UNPACKED = 600_000_000  # what the app takes while the new version replaces the old
CHANGELOG_PLACES = (Path(__file__).resolve().parents[1] / "CHANGELOG.md",   # installed: next to the code
                    Path(__file__).resolve().parents[2] / "CHANGELOG.md")  # the source folder
log = logging.getLogger(__name__)

Version = tuple[int, int, int]


def parse_version(text: str | None) -> Version | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", (text or "").strip())
    return (int(m[1]), int(m[2]), int(m[3] or 0)) if m else None


def parse_changelog(text: str) -> list[dict]:
    """[{version, date, notes}], in the file's order (newest first)."""
    out = []
    for block in re.split(r"(?m)^## ", text.replace("\r\n", "\n"))[1:]:
        head, _, notes = block.partition("\n")
        name, _, date = head.partition(" - ")
        if parse_version(name):
            out.append({"version": name.strip().lstrip("v"), "date": date.strip(), "notes": notes.strip()})
    return out


def changelog() -> list[dict]:
    """The notes that came with this version."""
    for p in CHANGELOG_PLACES:
        try:
            return parse_changelog(p.read_text(encoding="utf-8"))
        except OSError:
            continue
    return []


def between(notes: list[dict], after: str | None, upto: str) -> list[dict]:
    """The notes for versions newer than `after`, up to and including `upto`."""
    lo, hi = parse_version(after), parse_version(upto)
    if lo is None or hi is None:
        return []
    return [n for n in notes if lo < (parse_version(n["version"]) or lo) <= hi]


def _source() -> str:
    """Where releases are listed. FILLERS_RELEASES points tests at a stand-in."""
    return os.environ.get("FILLERS_RELEASES") or f"https://api.github.com/repos/{REPO}/releases?per_page=50"


def _trusted(url: str) -> bool:
    test = os.environ.get("FILLERS_RELEASES")
    if test:
        return url.startswith(test.rsplit("/", 1)[0] + "/")
    return url.startswith(f"https://github.com/{REPO}/releases/download/")


def newer_release(releases: list[dict], current: str) -> dict | None:
    """The newest full release after `current` that has an installer, with the notes for everything in between."""
    mine = parse_version(current)
    found = []
    for r in releases:
        v = parse_version(r.get("tag_name"))
        if v and mine and v > mine and not r.get("draft") and not r.get("prerelease"):
            found.append((v, r))
    found.sort(key=lambda x: x[0], reverse=True)
    for v, r in found:
        name = f"FillersSetup-{'.'.join(map(str, v))}.exe"
        asset = next((a for a in r.get("assets") or [] if a.get("name") == name), None)
        digest = str((asset or {}).get("digest") or "")
        if asset and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) and _trusted(asset["browser_download_url"]):
            return {"version": ".".join(map(str, v)), "size": int(asset["size"]), "url": asset["browser_download_url"],
                    "sha256": digest[7:], "file": name, "page": r.get("html_url") or "",
                    "notes": [{"version": ".".join(map(str, w)), "date": str(x.get("published_at") or "")[:10],
                               "notes": x.get("body") or ""} for w, x in found if w <= v]}
    return None


class Updates:
    """What's known about newer versions. Checks quietly in the background, at most once a day."""

    def __init__(self, data_dir: Callable[[], Path], install_root: Path | None, enabled: Callable[[], bool]):
        self._data_dir, self.root, self._enabled = data_dir, install_root, enabled
        self.available: dict | None = None
        self.checked: float | None = None
        self.error: str | None = None
        self._lock = threading.Lock()

    @property
    def folder(self) -> Path:
        return self._data_dir() / "updates"

    def check(self) -> None:
        """Ask GitHub now. Sets `error` instead of raising, so a check never gets in the way."""
        with self._lock:
            try:
                with client() as web:
                    r = web.get(_source(), headers={"Accept": "application/vnd.github+json", "User-Agent": "Fillers"})
                if r.status_code == 404:
                    raise UserError("No releases have been published yet.")
                if r.status_code in (403, 429):
                    raise UserError("GitHub is busy. Try again in an hour.")
                r.raise_for_status()
                self.available, self.error = newer_release(r.json(), __version__), None
            except UserError as e:
                self.error = str(e)
            except httpx.TransportError:
                self.error = "Couldn't reach GitHub. Check your internet connection."
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
                log.warning("update check failed: %s", type(e).__name__)
                self.error = "GitHub's answer couldn't be read. Try again later."
            self.checked = time.time()

    def watch(self) -> None:
        """Check now and then daily while the app is open. Only the installed app does this."""
        self.tidy()

        def loop():
            while True:
                if self._enabled():
                    self.check()
                time.sleep(EVERY)
        threading.Thread(target=loop, daemon=True, name="updates").start()

    def tidy(self) -> None:
        """Remove installers that have done their job."""
        for p in self.folder.glob("FillersSetup-*"):
            v = parse_version(re.sub(r"^FillersSetup-|\.exe(\.part)?$", "", p.name))
            if v and v <= (parse_version(__version__) or v):
                p.unlink(missing_ok=True)

    def install(self, job: Job, others: Callable[[], list], close: Callable[[], None]) -> None:
        """Download, check, wait for other work to end, then start the installer and close the app."""
        new = self.available
        if not new or not self.root:
            raise UserError("There's no update to install.")
        need_space(self.folder, new["size"])
        need_space(self.root, UNPACKED)
        exe = self.folder / new["file"]
        with client() as web:
            fetch(web, new["url"], exe, new["size"], new["sha256"], _Megabytes(job, new))
        # Looked at again right before it runs: it may have been lying there since an earlier try.
        with exe.open("rb") as f:
            digest = hashlib.sha256()
            while block := f.read(1 << 20):
                digest.update(block)
        if digest.hexdigest() != new["sha256"]:
            exe.unlink()
            raise UserError("The update arrived damaged, so it was thrown away. Try again.")
        while others():
            job.progress(0.99, "Ready. Installs when your other work has finished…")
            time.sleep(0.5)
        job.progress(0.99, "Installing. Fillers will close and open again…")
        try:
            subprocess.Popen(f'"{exe}" /SILENT /SUPPRESSMSGBOXES /NORESTART /UPDATE /LOG="{self.folder / "install.log"}" '
                             f'/DIR="{self.root}"', close_fds=True,
                             creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        except OSError as e:
            raise UserError(f"Windows didn't let the update start ({e.strerror}). Nothing was changed.")
        close()


class _Megabytes(Meter):
    def __init__(self, job: Job, new: dict):
        super().__init__(job, f"Fillers {new['version']}", new["size"])

    def add(self, n: int) -> None:
        self.done += n
        self.show(f"Downloading {self.name}… {self.done / 1e6:.0f} of {self.total / 1e6:.0f} MB")
