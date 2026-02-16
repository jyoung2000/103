"""In-memory async job queue — max 1 concurrent job."""
import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.logging import logger

JOBS_PATH = Path("/app/data/config/jobs.json")
STATS_PATH = Path("/app/data/config/stats.json")


class Job:
    """Represents a scraping job."""

    def __init__(self, urls: list[str], config_overrides: dict | None = None):
        self.id = str(uuid.uuid4())[:8]
        self.urls = urls
        self.config_overrides = config_overrides or {}
        self.status = "queued"  # queued, running, completed, failed, cancelled
        self.progress = 0
        self.total = 0
        self.message = "Queued"
        self.stats: dict[str, int] = {}
        self.errors: list[str] = []
        self.created_at = datetime.now().isoformat()
        self.started_at = ""
        self.completed_at = ""
        self.cancel_event = asyncio.Event()
        self._task: asyncio.Task | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "status": self.status,
            "urls": self.urls,
            "progress": self.progress,
            "total": self.total,
            "message": self.message,
            "stats": self.stats,
            "errors": self.errors[-10:],  # Last 10 errors
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


class JobQueue:
    """Manages scraping jobs — max 1 concurrent."""

    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._running: bool = False
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None
        self._cumulative_stats = self._load_stats()

    def start_worker(self, run_job_callback):
        """Start the background worker that processes jobs."""
        self._run_job = run_job_callback
        self._worker_task = asyncio.create_task(self._worker())

    async def _worker(self):
        """Background worker that processes queued jobs one at a time."""
        while True:
            try:
                job = await self._queue.get()
                if job.status == "cancelled":
                    self._queue.task_done()
                    continue

                self._running = True
                job.status = "running"
                job.started_at = datetime.now().isoformat()
                job.message = "Starting..."

                try:
                    await self._run_job(job)
                    if job.status != "cancelled":
                        job.status = "completed"
                        job.message = (
                            f"Done — {job.stats.get('uploaded', 0)} uploaded, "
                            f"{job.stats.get('duplicates_skipped', 0)} dupes, "
                            f"{job.stats.get('errors', 0)} errors"
                        )
                except Exception as e:
                    job.status = "failed"
                    job.message = f"Failed: {str(e)}"
                    job.errors.append(str(e))
                    logger.error(f"Job {job.id} failed: {e}")
                finally:
                    job.completed_at = datetime.now().isoformat()
                    self._running = False
                    self._update_cumulative_stats(job.stats)
                    self._save_jobs()
                    self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Job worker error: {e}")
                self._running = False

    def submit(self, urls: list[str], config_overrides: dict | None = None) -> Job:
        """Submit a new scraping job."""
        job = Job(urls, config_overrides)
        self._jobs[job.id] = job
        self._queue.put_nowait(job)
        self._save_jobs()
        logger.info(f"Job {job.id} submitted: {len(urls)} URLs")
        return job

    def get_job(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[dict]:
        """List all jobs, most recent first."""
        jobs = sorted(
            self._jobs.values(),
            key=lambda j: j.created_at,
            reverse=True,
        )
        return [j.to_dict() for j in jobs]

    def cancel_job(self, job_id: str) -> bool:
        """Cancel a queued or running job."""
        job = self._jobs.get(job_id)
        if not job:
            return False
        if job.status in ("queued", "running"):
            job.cancel_event.set()
            job.status = "cancelled"
            job.message = "Cancelled by user"
            job.completed_at = datetime.now().isoformat()
            self._save_jobs()
            return True
        return False

    @property
    def is_running(self) -> bool:
        return self._running

    def get_stats(self) -> dict:
        return self._cumulative_stats.copy()

    def _update_cumulative_stats(self, job_stats: dict) -> None:
        """Add job stats to cumulative totals."""
        for key, value in job_stats.items():
            if key in self._cumulative_stats:
                self._cumulative_stats[key] += value
            else:
                self._cumulative_stats[key] = value
        self._save_stats()

    def _save_jobs(self) -> None:
        """Persist job history to disk."""
        try:
            JOBS_PATH.parent.mkdir(parents=True, exist_ok=True)
            jobs_data = [j.to_dict() for j in self._jobs.values()]
            # Keep last 100 jobs
            jobs_data = sorted(jobs_data, key=lambda j: j["created_at"], reverse=True)[:100]
            with open(JOBS_PATH, "w") as f:
                json.dump(jobs_data, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not save jobs: {e}")

    def _save_stats(self) -> None:
        """Persist cumulative stats to disk."""
        try:
            STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(STATS_PATH, "w") as f:
                json.dump(self._cumulative_stats, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not save stats: {e}")

    def _load_stats(self) -> dict:
        """Load cumulative stats from disk."""
        try:
            if STATS_PATH.exists():
                with open(STATS_PATH, "r") as f:
                    return json.load(f)
        except Exception as e:
            logger.warning(f"Could not load stats: {e}")
        return {
            "discovered": 0,
            "downloaded": 0,
            "validated": 0,
            "duplicates_skipped": 0,
            "uploaded": 0,
            "errors": 0,
        }
