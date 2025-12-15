from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from typing import Any, Dict, Optional

from modules.memorization_agent.adapters.job_store import JobRecord, JobStore


class SqliteJobStore(JobStore):
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path, timeout=30, isolation_level=None, check_same_thread=False)

    def _ensure_schema(self) -> None:
        con = self._connect()
        try:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    payload_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_tenant ON jobs(tenant_id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        finally:
            con.close()

    async def create(self, *, tenant_id: str, payload: Dict[str, Any]) -> JobRecord:
        now = time.time()
        job_id = f"job-{uuid.uuid4().hex}"
        payload_json = json.dumps(payload, ensure_ascii=False)

        def _write() -> None:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT INTO jobs(job_id, tenant_id, status, created_at, updated_at, payload_json, result_json, error)
                    VALUES(?, ?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (job_id, tenant_id, "queued", now, now, payload_json),
                )
            finally:
                con.close()

        await asyncio.to_thread(_write)
        return JobRecord(
            job_id=job_id,
            tenant_id=tenant_id,
            status="queued",
            created_at=now,
            updated_at=now,
            payload=dict(payload),
            result=None,
            error=None,
        )

    async def get(self, job_id: str) -> Optional[JobRecord]:
        def _read() -> Optional[JobRecord]:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT job_id, tenant_id, status, created_at, updated_at, payload_json, result_json, error
                    FROM jobs WHERE job_id=?
                    """,
                    (job_id,),
                )
                row = cur.fetchone()
            finally:
                con.close()
            if not row:
                return None
            job_id_, tenant_id, status, created_at, updated_at, payload_json, result_json, error = row
            payload = json.loads(payload_json) if payload_json else {}
            result = json.loads(result_json) if result_json else None
            return JobRecord(
                job_id=str(job_id_),
                tenant_id=str(tenant_id),
                status=str(status),
                created_at=float(created_at),
                updated_at=float(updated_at),
                payload=payload if isinstance(payload, dict) else {},
                result=result if isinstance(result, dict) else None,
                error=str(error) if error is not None else None,
            )

        return await asyncio.to_thread(_read)

    async def update(
        self,
        job_id: str,
        *,
        status: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Optional[JobRecord]:
        now = time.time()
        result_json = json.dumps(result, ensure_ascii=False) if result is not None else None

        def _write() -> Optional[JobRecord]:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT tenant_id, status, created_at, payload_json, result_json, error
                    FROM jobs WHERE job_id=?
                    """,
                    (job_id,),
                )
                row = cur.fetchone()
                if not row:
                    return None
                tenant_id, cur_status, created_at, payload_json, cur_result_json, cur_error = row
                new_status = status or cur_status
                new_result_json = result_json if result_json is not None else cur_result_json
                new_error = error if error is not None else cur_error
                con.execute(
                    """
                    UPDATE jobs
                    SET status=?, updated_at=?, result_json=?, error=?
                    WHERE job_id=?
                    """,
                    (new_status, now, new_result_json, new_error, job_id),
                )
            finally:
                con.close()

            payload = json.loads(payload_json) if payload_json else {}
            result_obj = json.loads(new_result_json) if new_result_json else None
            return JobRecord(
                job_id=job_id,
                tenant_id=str(tenant_id),
                status=str(new_status),
                created_at=float(created_at),
                updated_at=now,
                payload=payload if isinstance(payload, dict) else {},
                result=result_obj if isinstance(result_obj, dict) else None,
                error=str(new_error) if new_error is not None else None,
            )

        return await asyncio.to_thread(_write)


__all__ = ["SqliteJobStore"]

