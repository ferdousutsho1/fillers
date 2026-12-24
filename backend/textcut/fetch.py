"""Downloads that carry on where they stopped, can be cancelled, and are checked before use."""
from __future__ import annotations

import errno
import hashlib
import shutil
import time
from pathlib import Path
from typing import Callable, Iterable

import httpx

from .jobs import Job, UserError

CHUNK = 1 << 20
TRIES = 6
RETRY_SECONDS = 2.0
SPARE = 500_000_000  # room to leave on the drive


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB"


def free_space(folder: Path) -> int:
    """Free bytes on the drive that holds `folder`, which needn't exist yet."""
    p = Path(folder).absolute()
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def need_space(folder: Path, size: float) -> None:
    try:
        free = free_space(folder)
    except OSError:
        raise UserError(f"{Path(folder).anchor} isn't connected. Connect the drive or choose another folder.")
    if free < size + SPARE:
        raise UserError(f"Not enough room: this needs {gb(size + SPARE)} free on {Path(folder).anchor}, "
                        f"and there is {gb(free)}. Free some space or choose another folder.")


def file_size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


class Meter:
    """Progress over a whole set of files, shown as part of a job (`lo` to `hi` of its bar)."""

    def __init__(self, job: Job, name: str, total: int):
        self.job, self.name, self.total, self.done = job, name, max(total, 1), 0

    def add(self, n: int) -> None:
        self.done += n
        self.show(f"Downloading {self.name}… {self.done / 1e9:.1f} of {self.total / 1e9:.1f} GB")

    def show(self, message: str) -> None:
        self.job.progress(min(0.99, self.done / self.total), message)  # raises when cancelled


def remaining(files: Iterable[dict], where: Callable[[dict], Path]) -> int:
    """Bytes of `files` not on disk yet, counting unfinished ones for what they have."""
    left = 0
    for f in files:
        dest = where(f)
        if file_size(dest) != f["size"]:
            left += f["size"] - min(f["size"], file_size(_part(dest)))
    return left


def _part(dest: Path) -> Path:
    return dest.with_name(dest.name + ".part")


def fetch(web: httpx.Client, url: str, dest: Path, size: int, sha256: str, meter: Meter) -> None:
    """Download `url` to `dest` unless it's already there. What was fetched before a stop is reused."""
    if file_size(dest) == size:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = _part(dest)
    if file_size(part) > size:
        part.unlink()
    digest = hashlib.sha256()
    if part.exists():
        with part.open("rb") as f:
            while block := f.read(CHUNK * 8):
                digest.update(block)
                meter.job.check_cancel()
    tries = 0
    try:
        while (have := file_size(part)) < size:
            try:
                headers = {"Range": f"bytes={have}-"} if have else {}
                with web.stream("GET", url, headers=headers) as r:
                    r.raise_for_status()
                    if have and r.status_code != 206:  # the server started over, so do the same
                        meter.done -= have
                        digest = hashlib.sha256()
                        have = 0
                    with part.open("ab" if have else "wb") as f:
                        for block in r.iter_bytes(CHUNK):
                            f.write(block)
                            digest.update(block)
                            tries = 0
                            meter.add(len(block))
                if file_size(part) < size:
                    raise httpx.ReadError("the connection closed early")
            except httpx.HTTPStatusError as e:
                if e.response.status_code < 500 and e.response.status_code != 429:
                    raise UserError(f"Download of {meter.name} failed: the server answered "
                                    f"{e.response.status_code} for {dest.name}.")
                tries = _again(tries, meter, e)
            except httpx.TransportError as e:
                tries = _again(tries, meter, e)
    except OSError as e:
        if e.errno == errno.ENOSPC:
            raise UserError(f"{dest.anchor} is full. Free some space, then download again to carry on.")
        raise
    if file_size(part) != size or digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise UserError(f"{dest.name} arrived damaged, so it was thrown away. Try the download again.")
    part.replace(dest)


def _again(tries: int, meter: Meter, error: Exception) -> int:
    if tries + 1 >= TRIES:
        raise UserError(f"The download of {meter.name} stopped: no connection. "
                        "Check your internet, then download again to carry on where it stopped.") from error
    meter.show("Connection lost. Trying again…")
    end = time.monotonic() + RETRY_SECONDS * (tries + 1)
    while time.monotonic() < end:
        meter.job.check_cancel()
        time.sleep(0.1)
    return tries + 1


def client() -> httpx.Client:
    return httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, connect=15))
