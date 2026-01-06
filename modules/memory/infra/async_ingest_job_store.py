"""Async wrapper for IngestJobStore using connection-per-operation pattern.

Each operation creates a new SQLite connection and uses asyncio.to_thread
to avoid blocking. This eliminates lock contention between operations.
"""
from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import json
import os
import uuid


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _max_turn_id(turns: List[Dict[str, Any]]) -> Optional[str]:
    ids = [str(t.get("turn_id") or "").strip() for t in turns if str(t.get("turn_id") or "").strip()]
    if not ids:
        return None
    return max(ids)


@dataclass
class IngestJobRecord:
    job_id: str
    session_id: str
    commit_id: Optional[str]
    tenant_id: str
    api_key_id: Optional[str]
    request_id: Optional[str]
    user_tokens: List[str]
    memory_domain: str
    llm_policy: str
    status: str
    attempts: Dict[str, int]
    next_retry_at: Optional[str]
    last_error: Optional[Dict[str, Any]]
    metrics: Dict[str, Any]
    created_at: str
    updated_at: str
    cursor_committed: Optional[str]
    turns: List[Dict[str, Any]] = field(default_factory=list)
    client_meta: Dict[str, Any] = field(default_factory=dict)
    stage2_marks: List[Dict[str, Any]] = field(default_factory=list)
    stage2_pin_intents: List[Dict[str, Any]] = field(default_factory=list)


class AsyncIngestJobStore:
    """Async SQLite-backed ingest job store.

    Uses connection-per-operation pattern with asyncio.to_thread.
    This avoids lock contention by not sharing connections between operations.

    Thread safety:
        - _create_lock: asyncio.Lock() protects commit_id idempotency check
        - BEGIN IMMEDIATE: SQLite-level write lock for atomic transactions
    """

    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        cfg = settings or {}
        path = cfg.get("sqlite_path") or "modules/memory/outputs/ingest_jobs.db"
        self._path = str(path)
        if self._path != ":memory:":
            base_dir = os.path.dirname(os.path.abspath(self._path))
            if base_dir and not os.path.exists(base_dir):
                os.makedirs(base_dir, exist_ok=True)
        self._schema_initialized = False
        # Lock for create_job to ensure commit_id idempotency under concurrent requests
        self._create_lock: Optional[asyncio.Lock] = None
        # Initialize schema synchronously at startup
        self._init_schema_sync()

    def _get_create_lock(self) -> asyncio.Lock:
        """Lazily initialize the create lock (must be called from async context)."""
        if self._create_lock is None:
            self._create_lock = asyncio.Lock()
        return self._create_lock

    def _get_conn_sync(self) -> sqlite3.Connection:
        """Create a new database connection with optimal settings."""
        conn = sqlite3.connect(
            self._path,
            timeout=60.0,
            check_same_thread=False,
        )
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema_sync(self) -> None:
        """Initialize schema synchronously at startup."""
        if self._schema_initialized:
            return
        conn = self._get_conn_sync()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ingest_jobs (
                    job_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    commit_id TEXT,
                    tenant_id TEXT NOT NULL,
                    api_key_id TEXT,
                    request_id TEXT,
                    user_tokens TEXT NOT NULL,
                    memory_domain TEXT NOT NULL,
                    llm_policy TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts TEXT NOT NULL,
                    next_retry_at TEXT,
                    last_error TEXT,
                    metrics TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    cursor_committed TEXT,
                    turns TEXT,
                    client_meta TEXT,
                    stage2_marks TEXT,
                    stage2_pin_intents TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ingest_session_state (
                    session_id TEXT PRIMARY KEY,
                    latest_job_id TEXT,
                    latest_status TEXT,
                    cursor_committed TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ingest_commit_index (
                    session_id TEXT NOT NULL,
                    commit_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    PRIMARY KEY (session_id, commit_id)
                )
                """
            )
            conn.commit()
            # Add columns if missing
            cursor = conn.execute("PRAGMA table_info(ingest_jobs)")
            existing = {row[1] for row in cursor.fetchall()}
            for col, col_type in [("stage2_marks", "TEXT"), ("stage2_pin_intents", "TEXT"),
                                   ("api_key_id", "TEXT"), ("request_id", "TEXT")]:
                if col not in existing:
                    conn.execute(f"ALTER TABLE ingest_jobs ADD COLUMN {col} {col_type}")
            conn.commit()
            self._schema_initialized = True
        finally:
            conn.close()

    def _create_job_sync(
        self,
        session_id: str,
        commit_id: Optional[str],
        tenant_id: str,
        api_key_id: Optional[str],
        request_id: Optional[str],
        user_tokens: List[str],
        memory_domain: str,
        llm_policy: str,
        turns: List[Dict[str, Any]],
        base_turn_id: Optional[str],
        client_meta: Optional[Dict[str, Any]],
    ) -> Tuple["IngestJobRecord", bool]:
        """Synchronous create_job - runs in thread pool.

        Uses BEGIN IMMEDIATE to acquire write lock at transaction start,
        ensuring atomic check-and-insert for commit_id idempotency.
        """
        sid = str(session_id or "").strip()
        if not sid:
            raise ValueError("session_id is required")
        cid = str(commit_id or "").strip() or None

        conn = self._get_conn_sync()
        try:
            # BEGIN IMMEDIATE acquires RESERVED lock immediately, preventing
            # concurrent writes from interleaving. This ensures the read-check
            # and insert are atomic with respect to other writers.
            conn.execute("BEGIN IMMEDIATE")

            # Check for existing job with same commit_id (within transaction)
            if cid:
                cursor = conn.execute(
                    "SELECT job_id FROM ingest_commit_index WHERE session_id=? AND commit_id=?",
                    (sid, cid),
                )
                row = cursor.fetchone()
                if row:
                    existing_job = self._get_job_sync_internal(conn, str(row[0]))
                    if existing_job is not None:
                        conn.rollback()
                        return existing_job, False

            job_id = f"job_{uuid.uuid4().hex[:12]}"
            now = _now_iso()
            cursor_val = _max_turn_id(turns) or (str(base_turn_id).strip() if base_turn_id else None)
            record = IngestJobRecord(
                job_id=job_id,
                session_id=sid,
                commit_id=cid,
                tenant_id=str(tenant_id),
                api_key_id=(str(api_key_id).strip() if api_key_id else None),
                request_id=(str(request_id).strip() if request_id else None),
                user_tokens=list(user_tokens),
                memory_domain=str(memory_domain),
                llm_policy=str(llm_policy),
                status="RECEIVED",
                attempts={"stage2": 0, "stage3": 0},
                next_retry_at=None,
                last_error=None,
                metrics={
                    "archived_turns": len(turns),
                    "kept_turns": None,
                    "graph_nodes_written": 0,
                    "vector_points_written": 0,
                },
                created_at=now,
                updated_at=now,
                cursor_committed=cursor_val,
                turns=list(turns),
                client_meta=dict(client_meta or {}),
            )
            self._upsert_job_sync_internal(conn, record)
            if cid:
                conn.execute(
                    "INSERT OR REPLACE INTO ingest_commit_index(session_id, commit_id, job_id) VALUES (?,?,?)",
                    (sid, cid, job_id),
                )
            conn.execute(
                """INSERT OR REPLACE INTO ingest_session_state(session_id, latest_job_id, latest_status, cursor_committed)
                   VALUES (?,?,?,?)""",
                (sid, job_id, record.status, cursor_val),
            )
            conn.commit()
            return record, True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def create_job(
        self,
        *,
        session_id: str,
        commit_id: Optional[str],
        tenant_id: str,
        api_key_id: Optional[str],
        request_id: Optional[str],
        user_tokens: List[str],
        memory_domain: str,
        llm_policy: str,
        turns: List[Dict[str, Any]],
        base_turn_id: Optional[str],
        client_meta: Optional[Dict[str, Any]],
    ) -> Tuple["IngestJobRecord", bool]:
        """Create or retrieve an ingest job with commit_id idempotency.

        Uses asyncio.Lock to serialize requests at Python level, plus
        BEGIN IMMEDIATE transaction at SQLite level for double protection.
        This ensures that concurrent requests with the same commit_id
        will not create duplicate jobs.
        """
        # Use lock to serialize create_job calls and avoid race conditions
        # where multiple threads check commit_id before any inserts
        async with self._get_create_lock():
            return await asyncio.to_thread(
                self._create_job_sync,
                session_id, commit_id, tenant_id, api_key_id, request_id,
                user_tokens, memory_domain, llm_policy, turns, base_turn_id, client_meta,
            )

    def _get_job_sync(self, job_id: str) -> Optional["IngestJobRecord"]:
        """Synchronous get_job - runs in thread pool."""
        conn = self._get_conn_sync()
        try:
            return self._get_job_sync_internal(conn, job_id)
        finally:
            conn.close()

    def _get_job_sync_internal(self, conn: sqlite3.Connection, job_id: str) -> Optional["IngestJobRecord"]:
        cursor = conn.execute("SELECT * FROM ingest_jobs WHERE job_id=?", (str(job_id),))
        row = cursor.fetchone()
        if not row:
            return None
        return self._row_to_record(row)

    async def get_job(self, job_id: str) -> Optional["IngestJobRecord"]:
        return await asyncio.to_thread(self._get_job_sync, job_id)

    def _get_session_sync(self, session_id: str) -> Dict[str, Any]:
        conn = self._get_conn_sync()
        try:
            cursor = conn.execute(
                "SELECT session_id, latest_job_id, latest_status, cursor_committed FROM ingest_session_state WHERE session_id=?",
                (str(session_id),),
            )
            row = cursor.fetchone()
            if not row:
                return {}
            return {"latest_job_id": row[1], "latest_status": row[2], "cursor_committed": row[3]}
        finally:
            conn.close()

    async def get_session(self, session_id: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self._get_session_sync, session_id)

    def _list_jobs_by_status_sync(self, statuses: List[str]) -> List["IngestJobRecord"]:
        if not statuses:
            return []
        conn = self._get_conn_sync()
        try:
            qs = ",".join("?" for _ in statuses)
            cursor = conn.execute(f"SELECT * FROM ingest_jobs WHERE status IN ({qs})", tuple(statuses))
            rows = cursor.fetchall()
            return [self._row_to_record(row) for row in rows]
        finally:
            conn.close()

    async def list_jobs_by_status(self, statuses: List[str]) -> List["IngestJobRecord"]:
        return await asyncio.to_thread(self._list_jobs_by_status_sync, statuses)

    def _update_status_sync(
        self,
        job_id: str,
        status: Optional[str],
        stage: Optional[str],
        error: Optional[Dict[str, Any]],
        next_retry_at: Optional[str],
        metrics_patch: Optional[Dict[str, Any]],
        attempt_inc: bool,
    ) -> None:
        conn = self._get_conn_sync()
        try:
            job = self._get_job_sync_internal(conn, job_id)
            if job is None:
                return
            if status is not None:
                job.status = str(status)
            job.updated_at = _now_iso()
            if attempt_inc and stage:
                job.attempts[stage] = int(job.attempts.get(stage, 0)) + 1
            if error is not None:
                job.last_error = dict(error) if error else None
            if next_retry_at is not None:
                job.next_retry_at = next_retry_at
            if metrics_patch:
                job.metrics.update(metrics_patch)
            self._upsert_job_sync_internal(conn, job)
            conn.execute(
                """INSERT OR REPLACE INTO ingest_session_state(session_id, latest_job_id, latest_status, cursor_committed)
                   VALUES (?,?,?,?)""",
                (job.session_id, job.job_id, job.status, job.cursor_committed),
            )
            conn.commit()
        finally:
            conn.close()

    async def update_status(
        self,
        job_id: str,
        *,
        status: Optional[str] = None,
        stage: Optional[str] = None,
        error: Optional[Dict[str, Any]] = None,
        next_retry_at: Optional[str] = None,
        metrics_patch: Optional[Dict[str, Any]] = None,
        attempt_inc: bool = False,
    ) -> None:
        await asyncio.to_thread(
            self._update_status_sync,
            job_id, status, stage, error, next_retry_at, metrics_patch, attempt_inc,
        )

    def _update_stage2_sync(
        self,
        job_id: str,
        marks: List[Dict[str, Any]],
        pin_intents: List[Dict[str, Any]],
        metrics_patch: Optional[Dict[str, Any]],
    ) -> None:
        conn = self._get_conn_sync()
        try:
            job = self._get_job_sync_internal(conn, job_id)
            if job is None:
                return
            job.stage2_marks = list(marks or [])
            job.stage2_pin_intents = list(pin_intents or [])
            if metrics_patch:
                job.metrics.update(metrics_patch)
            job.updated_at = _now_iso()
            self._upsert_job_sync_internal(conn, job)
            conn.commit()
        finally:
            conn.close()

    async def update_stage2(
        self,
        job_id: str,
        *,
        marks: List[Dict[str, Any]],
        pin_intents: List[Dict[str, Any]],
        metrics_patch: Optional[Dict[str, Any]] = None,
    ) -> None:
        await asyncio.to_thread(
            self._update_stage2_sync,
            job_id, marks, pin_intents, metrics_patch,
        )

    def _upsert_job_sync_internal(self, conn: sqlite3.Connection, record: "IngestJobRecord") -> None:
        conn.execute(
            """
            INSERT OR REPLACE INTO ingest_jobs(
                job_id, session_id, commit_id, tenant_id, api_key_id, request_id, user_tokens, memory_domain, llm_policy, status,
                attempts, next_retry_at, last_error, metrics, created_at, updated_at, cursor_committed, turns, client_meta,
                stage2_marks, stage2_pin_intents
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                record.job_id,
                record.session_id,
                record.commit_id,
                record.tenant_id,
                record.api_key_id,
                record.request_id,
                json.dumps(record.user_tokens, ensure_ascii=False),
                record.memory_domain,
                record.llm_policy,
                record.status,
                json.dumps(record.attempts, ensure_ascii=False),
                record.next_retry_at,
                json.dumps(record.last_error, ensure_ascii=False) if record.last_error else None,
                json.dumps(record.metrics, ensure_ascii=False),
                record.created_at,
                record.updated_at,
                record.cursor_committed,
                json.dumps(record.turns, ensure_ascii=False),
                json.dumps(record.client_meta, ensure_ascii=False) if record.client_meta else None,
                json.dumps(record.stage2_marks, ensure_ascii=False) if record.stage2_marks else None,
                json.dumps(record.stage2_pin_intents, ensure_ascii=False) if record.stage2_pin_intents else None,
            ),
        )

    def _row_to_record(self, row: Tuple[Any, ...]) -> "IngestJobRecord":
        def _safe_json_list(val: Any) -> list:
            """Safely parse JSON list, handling empty/whitespace strings."""
            if not val or not str(val).strip():
                return []
            try:
                return list(json.loads(val))
            except (json.JSONDecodeError, TypeError):
                return []

        def _safe_json_dict(val: Any) -> dict:
            """Safely parse JSON dict, handling empty/whitespace strings."""
            if not val or not str(val).strip():
                return {}
            try:
                return dict(json.loads(val))
            except (json.JSONDecodeError, TypeError):
                return {}

        return IngestJobRecord(
            job_id=str(row[0]),
            session_id=str(row[1]),
            commit_id=(str(row[2]) if row[2] is not None else None),
            tenant_id=str(row[3]),
            api_key_id=(str(row[4]) if len(row) > 4 and row[4] else None),
            request_id=(str(row[5]) if len(row) > 5 and row[5] else None),
            user_tokens=_safe_json_list(row[6]),
            memory_domain=str(row[7]),
            llm_policy=str(row[8]),
            status=str(row[9]),
            attempts=_safe_json_dict(row[10]),
            next_retry_at=(str(row[11]) if row[11] else None),
            last_error=_safe_json_dict(row[12]),
            metrics=_safe_json_dict(row[13]),
            created_at=str(row[14]),
            updated_at=str(row[15]),
            cursor_committed=(str(row[16]) if row[16] else None),
            turns=_safe_json_list(row[17]),
            client_meta=_safe_json_dict(row[18]),
            stage2_marks=_safe_json_list(row[19]) if len(row) > 19 else [],
            stage2_pin_intents=_safe_json_list(row[20]) if len(row) > 20 else [],
        )
