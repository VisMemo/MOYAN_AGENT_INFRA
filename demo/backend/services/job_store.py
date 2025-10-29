from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Dict, Any, Optional


class JobStatus(Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"


@dataclasses.dataclass
class Job:
    job_id: str
    status: JobStatus = JobStatus.pending
    progress: int = 0
    current_step: str | None = None
    metrics: Dict[str, Any] | None = None
    error: str | None = None
    user_id: str | None = None
    domain: str | None = None


class JobStore:
    def __init__(self):
        self._jobs: Dict[str, Job] = {}

    def create(self, job_id: str, *, user_id: Optional[str] = None, domain: Optional[str] = None) -> Job:
        job = Job(job_id=job_id, user_id=user_id, domain=domain)
        self._jobs[job_id] = job
        return job

    def exists(self, job_id: str) -> bool:
        return job_id in self._jobs

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def update(self, job_id: str, **kw) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        for k, v in kw.items():
            if hasattr(job, k):
                setattr(job, k, v)

