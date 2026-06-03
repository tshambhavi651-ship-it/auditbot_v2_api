"""
app/utils/job_tracker.py — Thread-safe In-Memory Job Tracker

Each job moves through states:
    queued → building_prompt → calling_groq → script_generated →
    running_script → script_complete → capturing_screenshots →
    generating_report → done | failed
"""

import uuid
import threading
import logging
from datetime import datetime, timezone

log = logging.getLogger(__name__)


class JobTracker:
    """Thread-safe dict of job records."""

    def __init__(self):
        self._jobs: dict = {}
        self._lock        = threading.Lock()

    # ── Public API ──────────────────────────────────────────────────

    def create(self, payload: dict = None) -> str:
        job_id = str(uuid.uuid4())[:8]
        with self._lock:
            self._jobs[job_id] = {
                "job_id"    : job_id,
                "status"    : "queued",
                "stage"     : "queued",
                "payload"   : payload or {},
                "result"    : None,
                "error"     : None,
                "history"   : [self._event("queued")],
                "created_at": _now(),
                "updated_at": _now(),
            }
        log.info("Job created: %s", job_id)
        return job_id

    def update(self, job_id: str, stage: str, meta: dict = None):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["status"]     = "running"
            job["stage"]      = stage
            job["updated_at"] = _now()
            job["history"].append(self._event(stage, meta))
        log.debug("Job %s → %s", job_id, stage)

    def finish(self, job_id: str, result: dict = None):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["status"]     = "done"
            job["stage"]      = "done"
            job["result"]     = result or {}
            job["updated_at"] = _now()
            job["history"].append(self._event("done"))
        log.info("Job %s done. result=%s", job_id, result)

    def fail(self, job_id: str, error: str):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["status"]     = "failed"
            job["stage"]      = "failed"
            job["error"]      = error
            job["updated_at"] = _now()
            job["history"].append(self._event("failed", {"error": error[:200]}))
        log.error("Job %s failed: %s", job_id, error[:200])

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            return dict(self._jobs.get(job_id, {}))

    def all(self) -> list:
        with self._lock:
            return [dict(j) for j in self._jobs.values()]

    def remove(self, job_id: str) -> bool:
        with self._lock:
            return self._jobs.pop(job_id, None) is not None

    # ── Internal ────────────────────────────────────────────────────

    @staticmethod
    def _event(stage: str, meta: dict = None) -> dict:
        e = {"stage": stage, "at": _now()}
        if meta:
            e["meta"] = meta
        return e


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Singleton
job_tracker = JobTracker()
