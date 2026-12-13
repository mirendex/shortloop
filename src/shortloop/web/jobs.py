"""Background runs of the pipeline for the web panel.

One worker thread takes jobs in order. Rendering already uses every core, so running two videos at
once would only make both slower. State lives in memory: a job that was running when the server
stopped can be resumed from its directory with `shortloop make --job <id>`.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from shortloop.pipeline import STEPS, Pipeline

logger = logging.getLogger(__name__)

Status = Literal["queued", "running", "done", "failed"]
PipelineFactory = Callable[[], Pipeline]


def new_job_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


@dataclass
class Job:
    id: str
    topic: str | None = None
    arms: dict[str, str] = field(default_factory=dict)
    status: Status = "queued"
    steps: list[dict[str, object]] = field(default_factory=list)
    title: str | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None

    @property
    def progress(self) -> float:
        return len(self.steps) / len(STEPS)

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "topic": self.topic,
            "arms": self.arms,
            "status": self.status,
            "steps": self.steps,
            "progress": round(self.progress, 3),
            "title": self.title,
            "error": self.error,
            "video_id": self.id if self.status == "done" else None,
            "created_at": self.created_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


class JobManager:
    def __init__(self, factory: PipelineFactory) -> None:
        self._factory = factory
        self._jobs: dict[str, Job] = {}
        self._futures: dict[str, Future[None]] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="shortloop-job")

    def submit(self, topic: str | None = None, arms: dict[str, str] | None = None) -> Job:
        job = Job(id=new_job_id(), topic=topic or None, arms=dict(arms or {}))
        with self._lock:
            self._jobs[job.id] = job
            self._futures[job.id] = self._pool.submit(self._run, job)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def wait(self, job_id: str, timeout: float | None = None) -> Job:
        """Block until a job ends. For tests and scripts; the panel polls instead."""
        self._futures[job_id].result(timeout)
        return self._jobs[job_id]

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _run(self, job: Job) -> None:
        job.status = "running"

        def on_step(name: str, cached: bool) -> None:
            job.steps.append({"name": name, "cached": cached})

        try:
            result = self._factory().run(job.id, topic=job.topic, arms=job.arms, on_step=on_step)
        except Exception as exc:  # the panel shows the reason; the traceback goes to the log
            logger.exception("job %s failed", job.id)
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"
        else:
            job.title = result.script.title
            job.status = "done"
        finally:
            job.finished_at = datetime.now(UTC)
