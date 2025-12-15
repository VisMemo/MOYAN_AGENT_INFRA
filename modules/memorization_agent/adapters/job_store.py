from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Protocol


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    created_at: float
    updated_at: float
    status: str
    tenant_id: str
    payload: Dict[str, Any] = field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class JobStore(Protocol):
    async def create(self, *, tenant_id: str, payload: Dict[str, Any]) -> JobRecord: ...
    async def get(self, job_id: str) -> Optional[JobRecord]: ...
    async def update(
        self,
        job_id: str,
        *,
        status: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Optional[JobRecord]: ...


class InMemoryJobStore:
    def __init__(self) -> None:
        self._jobs: Dict[str, JobRecord] = {}
        self._lock = asyncio.Lock()

    async def create(self, *, tenant_id: str, payload: Dict[str, Any]) -> JobRecord:
        now = time.time()
        job_id = f"job-{uuid.uuid4().hex}"
        rec = JobRecord(
            job_id=job_id,
            created_at=now,
            updated_at=now,
            status="queued",
            tenant_id=tenant_id,
            payload=dict(payload),
        )
        async with self._lock:
            self._jobs[job_id] = rec
        return rec

    async def get(self, job_id: str) -> Optional[JobRecord]:
        async with self._lock:
            return self._jobs.get(job_id)

    async def update(
        self,
        job_id: str,
        *,
        status: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Optional[JobRecord]:
        async with self._lock:
            cur = self._jobs.get(job_id)
            if cur is None:
                return None
            now = time.time()
            rec = JobRecord(
                job_id=cur.job_id,
                created_at=cur.created_at,
                updated_at=now,
                status=status or cur.status,
                tenant_id=cur.tenant_id,
                payload=cur.payload,
                result=result if result is not None else cur.result,
                error=error if error is not None else cur.error,
            )
            self._jobs[job_id] = rec
            return rec

