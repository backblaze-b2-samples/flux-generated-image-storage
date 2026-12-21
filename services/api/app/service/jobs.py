"""In-process FIFO of generation jobs: one worker thread, one GPU job at a time.

This is not a batch scheduler: jobs live in memory and are lost on restart
(their images, once written, are not). The single worker keeps one model on the
GPU and makes the API process the manifests' single writer.
"""

import logging
import queue
import threading
import uuid
from collections.abc import Callable
from datetime import datetime

from app.service.images import PreparedBatch, utcnow
from app.types.generation import StageCallback, StepCallback
from app.types.images import GenerationJob, ImageRecord, PresignedLink

logger = logging.getLogger(__name__)

Runner = Callable[[PreparedBatch, StepCallback, StageCallback], list[ImageRecord]]
Linker = Callable[[ImageRecord], PresignedLink]
MAX_HISTORY = 200


class JobQueue:
    def __init__(self, runner: Runner, linker: Linker, clock: Callable[[], datetime] = utcnow):
        self._runner = runner
        self._linker = linker
        self._clock = clock
        self._jobs: dict[str, GenerationJob] = {}
        self._queue: queue.Queue[tuple[str, PreparedBatch]] = queue.Queue()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self.succeeded = 0
        self.failed = 0
        self.images_generated = 0

    def submit(self, prepared: PreparedBatch) -> GenerationJob:
        job = GenerationJob(
            job_id=uuid.uuid4().hex,
            user=prepared.user,
            prompt=prepared.spec.prompt,
            status="queued",
            num_images=prepared.spec.num_images,
            width=prepared.spec.width,
            height=prepared.spec.height,
            step=0,
            total_steps=prepared.spec.num_inference_steps,
            created_at=self._clock(),
        )
        with self._lock:
            self._jobs[job.job_id] = job
            self._trim()
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._loop, daemon=True, name="flux-jobs")
                self._worker.start()
        self._queue.put((job.job_id, prepared))
        return job

    def get(self, job_id: str) -> GenerationJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[GenerationJob]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def active_users(self) -> set[str]:
        """Users with a queued or running job (erase refuses them with 409)."""
        with self._lock:
            return {j.user for j in self._jobs.values() if j.status in ("queued", "running")}

    def clear_completed(self, user: str) -> None:
        """Remove a user's finished jobs after their coordinated erase succeeds."""
        with self._lock:
            for job_id, job in list(self._jobs.items()):
                if job.user == user and job.status in ("succeeded", "failed"):
                    del self._jobs[job_id]

    def wait_idle(self, timeout: float | None = None) -> None:
        """Block until every queued job has finished (tests and the CLI)."""
        if timeout is None:
            self._queue.join()
            return
        done = threading.Event()
        threading.Thread(target=lambda: (self._queue.join(), done.set()), daemon=True).start()
        if not done.wait(timeout):
            raise TimeoutError("jobs still running")

    def _update(self, job_id: str, **changes) -> None:
        with self._lock:
            self._jobs[job_id] = self._jobs[job_id].model_copy(update=changes)

    def _trim(self) -> None:
        finished = [j for j in self._jobs.values() if j.status in ("succeeded", "failed")]
        finished.sort(key=lambda j: j.created_at)
        for job in finished[: max(0, len(self._jobs) - MAX_HISTORY)]:
            del self._jobs[job.job_id]

    def _loop(self) -> None:
        while True:
            job_id, prepared = self._queue.get()
            try:
                self._run(job_id, prepared)
            finally:
                self._queue.task_done()

    def _run(self, job_id: str, prepared: PreparedBatch) -> None:
        self._update(job_id, status="running", started_at=self._clock())

        def on_step(step: int, total: int) -> None:
            self._update(job_id, stage="generating", stage_detail=None, stage_done=None,
                         stage_total=None, step=step, total_steps=total)

        def on_stage(
            stage: str, detail: str | None, done: int | None = None, total: int | None = None
        ) -> None:
            loaded = {"loaded_model": True} if stage == "loading" else {}
            self._update(job_id, stage=stage, stage_detail=detail, stage_done=done,
                         stage_total=total, **loaded)

        try:
            records = self._runner(prepared, on_step, on_stage)
            links = [self._linker(r) for r in records]
        except Exception as e:
            logger.error("Generation job %s failed", job_id, exc_info=True)
            self.failed += 1
            self._update(
                job_id, status="failed", error=str(e) or type(e).__name__,
                stage=None, stage_detail=None, stage_done=None, stage_total=None,
                finished_at=self._clock(),
            )
            return
        self.succeeded += 1
        self.images_generated += len(records)
        self._update(
            job_id, status="succeeded", image_ids=[r.image_id for r in records], links=links,
            stage=None, stage_detail=None, stage_done=None, stage_total=None,
            step=prepared.spec.num_inference_steps,
            finished_at=self._clock(),
        )
