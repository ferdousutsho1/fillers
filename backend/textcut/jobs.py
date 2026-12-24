"""Background jobs with progress and cancel, one thread per job."""
from __future__ import annotations

import contextlib
import threading
import uuid
from typing import Any, Callable, Literal

from pydantic import BaseModel


class Cancelled(Exception):
    pass


class UserError(Exception):
    """An error whose message is safe and meaningful to show the owner."""


class JobStatus(BaseModel):
    id: str
    kind: str
    project: str | None = None  # the project it works on
    state: Literal["running", "done", "failed", "cancelled"] = "running"
    progress: float = 0.0
    message: str = ""
    result: Any = None


class Job:
    def __init__(self, status: JobStatus):
        self.status = status
        self.cancel_event = threading.Event()

    def progress(self, fraction: float, message: str = "") -> None:
        self.status.progress = max(0.0, min(1.0, fraction))
        if message:
            self.status.message = message
        if self.cancel_event.is_set():
            raise Cancelled()

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


class Line:
    """A first-come-first-served line for something only `places` jobs can use at once (the graphics card)."""

    def __init__(self, places: int = 1):
        self.places = places
        self._waiting: list[object] = []  # whoever is in the first `places` spots is being served
        self._changed = threading.Condition()

    @contextlib.contextmanager
    def turn(self, job: Job | None, message: str = "Waiting for its turn…"):
        """Wait for a place, then hold it. A waiting job can be cancelled."""
        me = object()
        with self._changed:
            self._waiting.append(me)
        try:
            with self._changed:
                while me not in self._waiting[:self.places]:
                    if job:
                        job.progress(job.status.progress, message)
                    self._changed.wait(0.25)
            yield
        finally:
            with self._changed:
                self._waiting.remove(me)
                self._changed.notify_all()


class JobManager:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, fn: Callable[[Job], Any], project: str | None = None) -> str:
        job = Job(JobStatus(id=uuid.uuid4().hex[:12], kind=kind, project=project))
        with self._lock:
            self._jobs[job.status.id] = job

        def run():
            try:
                result = fn(job)
                if job.cancel_event.is_set():
                    raise Cancelled()
                job.status.result = result
                job.status.progress = 1.0
                job.status.state = "done"
            except Cancelled:
                job.status.state = "cancelled"
                job.status.message = "Cancelled"
            except UserError as e:
                job.status.state = "failed"
                job.status.message = str(e)
            except Exception as e:  # unexpected: show type + message
                job.status.state = "failed"
                job.status.message = f"Unexpected error: {type(e).__name__}: {e}"

        threading.Thread(target=run, name=f"job-{kind}", daemon=True).start()
        return job.status.id

    def get(self, job_id: str) -> JobStatus:
        return self._jobs[job_id].status

    def cancel(self, job_id: str) -> None:
        job = self._jobs.get(job_id)
        if job:
            job.cancel_event.set()

    def running(self, kind: str | None = None) -> list[JobStatus]:
        return [j.status for j in list(self._jobs.values())
                if j.status.state == "running" and (kind is None or j.status.kind == kind)]
