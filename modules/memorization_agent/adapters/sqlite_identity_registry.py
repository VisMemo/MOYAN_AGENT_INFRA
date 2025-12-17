from __future__ import annotations

import asyncio
import concurrent.futures
import math
import os
import sqlite3
import struct
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, TypeVar


@dataclass(frozen=True)
class MergeDecision:
    tenant_id: str
    merge_id: str
    canonical_person_id: str
    merged_person_id: str
    reason: str
    created_at: float
    rolled_back_at: Optional[float] = None


class SqliteIdentityRegistry:
    """Very small identity registry for PERSON canonicalization.

    Goal: ensure person_id stability across videos by allowing:
      - manual merge: merged_person -> canonical_person
      - rollback: restore merged_person to itself
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._async_enabled = str(os.getenv("MEMA_IDENTITY_REGISTRY_ASYNC", "1")).strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path, timeout=30, isolation_level=None, check_same_thread=False)

    _T = TypeVar("_T")
    _EXECUTOR: concurrent.futures.ThreadPoolExecutor | None = None

    @classmethod
    def _get_executor(cls) -> concurrent.futures.ThreadPoolExecutor:
        """Return a shared executor for SQLite I/O.

        SQLite operations are blocking; callers await these methods as part of an async pipeline.
        We isolate DB work into a small dedicated thread pool to avoid blocking the event loop.

        Override:
        - Set `MEMA_IDENTITY_REGISTRY_ASYNC=0` to run DB calls synchronously (debug/fallback).
        - Set `MEMA_IDENTITY_REGISTRY_WORKERS=<n>` to tune concurrency (default: 1).
        """

        if cls._EXECUTOR is not None:
            return cls._EXECUTOR
        try:
            workers = int(os.getenv("MEMA_IDENTITY_REGISTRY_WORKERS", "1") or "1")
        except Exception:
            workers = 1
        workers = max(1, min(int(workers), 8))
        cls._EXECUTOR = concurrent.futures.ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="mema-sqlite-identity"
        )
        return cls._EXECUTOR

    async def _run_blocking(self, fn: Callable[[], _T]) -> _T:
        if not self._async_enabled:
            return fn()
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._get_executor(), fn)

    def _ensure_schema(self) -> None:
        con = self._connect()
        try:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS person_merges (
                    tenant_id TEXT NOT NULL,
                    merged_person_id TEXT NOT NULL,
                    canonical_person_id TEXT NOT NULL,
                    merge_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    rolled_back_at REAL,
                    reason TEXT,
                    PRIMARY KEY (tenant_id, merged_person_id)
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_person_merges_tenant ON person_merges(tenant_id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_person_merges_canonical ON person_merges(tenant_id, canonical_person_id)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS merge_audit (
                    tenant_id TEXT NOT NULL,
                    merge_id TEXT NOT NULL,
                    canonical_person_id TEXT NOT NULL,
                    merged_person_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, merge_id, action)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS person_prototypes (
                    tenant_id TEXT NOT NULL,
                    person_id TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    sample_count INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, person_id, modality)
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_person_prototypes_tenant ON person_prototypes(tenant_id)")
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_person_prototypes_modality ON person_prototypes(tenant_id, modality)"
            )
        finally:
            con.close()

    @staticmethod
    def _pack_f32(vec: Sequence[float]) -> bytes:
        vals = [float(x) for x in vec]
        return struct.pack(f"<{len(vals)}f", *vals)

    @staticmethod
    def _unpack_f32(buf: bytes) -> Tuple[float, ...]:
        if not buf:
            return ()
        if len(buf) % 4 != 0:
            return ()
        n = len(buf) // 4
        try:
            return tuple(struct.unpack(f"<{n}f", buf))
        except Exception:
            try:
                return tuple(struct.unpack(f">{n}f", buf))
            except Exception:
                return ()

    @staticmethod
    def _l2_normalize(vec: Sequence[float]) -> Tuple[float, ...] | None:
        try:
            vals = [float(x) for x in vec]
        except Exception:
            return None
        if not vals:
            return None
        s = 0.0
        for v in vals:
            s += v * v
        if s <= 0.0:
            return None
        inv = 1.0 / math.sqrt(s)
        return tuple(v * inv for v in vals)

    @staticmethod
    def _dot(a: Sequence[float], b: Sequence[float]) -> float | None:
        if not a or not b:
            return None
        if len(a) != len(b):
            return None
        s = 0.0
        for x, y in zip(a, b):
            s += float(x) * float(y)
        return s

    @staticmethod
    def _mean_update(
        *,
        centroid: Sequence[float],
        count: int,
        sample: Sequence[float],
    ) -> Tuple[float, ...] | None:
        if count < 0:
            return None
        if not centroid or not sample:
            return None
        if len(centroid) != len(sample):
            return None
        denom = float(count + 1)
        out = [0.0] * len(centroid)
        for i in range(len(centroid)):
            out[i] = (float(centroid[i]) * float(count) + float(sample[i])) / denom
        return tuple(out)

    async def match_or_create(
        self,
        *,
        tenant_id: str,
        face_embedding: Sequence[float] | None = None,
        voice_embedding: Sequence[float] | None = None,
        face_cosine_threshold: float = 0.75,
        voice_cosine_threshold: float = 0.85,
    ) -> str:
        """Match embeddings to an existing PERSON prototype, or create a new person_id.

        Notes:
        - Conservative by default: only auto-match when cosine similarity >= threshold.
        - Stores per-tenant prototypes in SQLite; keeps a running centroid per modality.
        - Returns a tenant-scoped stable id: person::<tenant>::<uuid>.
        """

        face_vec = self._l2_normalize(face_embedding or ()) if face_embedding is not None else None
        voice_vec = self._l2_normalize(voice_embedding or ()) if voice_embedding is not None else None

        def _run() -> str:
            now = time.time()
            con = self._connect()
            try:
                con.execute("BEGIN IMMEDIATE")

                def _best_match(modality: str, vec: Tuple[float, ...], threshold: float) -> Tuple[str | None, float]:
                    cur = con.execute(
                        """
                        SELECT person_id, embedding, sample_count
                        FROM person_prototypes
                        WHERE tenant_id=? AND modality=?
                        """,
                        (tenant_id, modality),
                    )
                    best_id: str | None = None
                    best_score = -1.0
                    for pid, emb_blob, _cnt in cur.fetchall() or []:
                        proto = self._unpack_f32(emb_blob or b"")
                        if not proto:
                            continue
                        score = self._dot(vec, proto)
                        if score is None:
                            continue
                        if score > best_score:
                            best_score = float(score)
                            best_id = str(pid)
                    if best_id is None or best_score < float(threshold):
                        return None, best_score
                    return best_id, best_score

                face_match_id: str | None = None
                voice_match_id: str | None = None
                if face_vec is not None:
                    face_match_id, _face_score = _best_match("face", face_vec, float(face_cosine_threshold))
                if voice_vec is not None:
                    voice_match_id, _voice_score = _best_match("voice", voice_vec, float(voice_cosine_threshold))

                # Conservative conflict rule: never auto-merge two different existing persons.
                if face_match_id is not None and voice_match_id is not None and face_match_id != voice_match_id:
                    chosen = f"person::{tenant_id}::{uuid.uuid4().hex}"
                elif face_match_id is not None:
                    chosen = face_match_id
                elif voice_match_id is not None:
                    chosen = voice_match_id
                else:
                    chosen = f"person::{tenant_id}::{uuid.uuid4().hex}"

                def _upsert(modality: str, vec: Tuple[float, ...]) -> None:
                    cur = con.execute(
                        """
                        SELECT embedding, sample_count
                        FROM person_prototypes
                        WHERE tenant_id=? AND person_id=? AND modality=?
                        """,
                        (tenant_id, chosen, modality),
                    )
                    row = cur.fetchone()
                    if row:
                        emb_blob, cnt = row
                        centroid = self._unpack_f32(emb_blob or b"")
                        updated = self._mean_update(centroid=centroid, count=int(cnt or 0), sample=vec)
                        updated_norm = self._l2_normalize(updated or ()) if updated is not None else None
                        if updated_norm is None:
                            return
                        con.execute(
                            """
                            UPDATE person_prototypes
                            SET embedding=?, sample_count=?, updated_at=?
                            WHERE tenant_id=? AND person_id=? AND modality=?
                            """,
                            (
                                sqlite3.Binary(self._pack_f32(updated_norm)),
                                int(cnt or 0) + 1,
                                now,
                                tenant_id,
                                chosen,
                                modality,
                            ),
                        )
                        return
                    con.execute(
                        """
                        INSERT INTO person_prototypes(tenant_id, person_id, modality, embedding, sample_count, created_at, updated_at)
                        VALUES(?, ?, ?, ?, 1, ?, ?)
                        """,
                        (tenant_id, chosen, modality, sqlite3.Binary(self._pack_f32(vec)), now, now),
                    )

                if face_vec is not None:
                    _upsert("face", face_vec)
                if voice_vec is not None:
                    _upsert("voice", voice_vec)

                con.execute("COMMIT")
                return str(chosen)
            except Exception:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                return f"person::{tenant_id}::{uuid.uuid4().hex}"
            finally:
                con.close()

        return await self._run_blocking(_run)

    async def resolve_canonical(self, *, tenant_id: str, person_id: str) -> str:
        def _read(pid: str) -> str:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT canonical_person_id, rolled_back_at
                    FROM person_merges
                    WHERE tenant_id=? AND merged_person_id=?
                    """,
                    (tenant_id, pid),
                )
                row = cur.fetchone()
            finally:
                con.close()
            if not row:
                return pid
            canonical, rolled_back_at = row
            if rolled_back_at is not None:
                return pid
            return str(canonical)

        # Follow chains defensively.
        seen = set()
        cur_id = person_id
        for _ in range(16):
            if cur_id in seen:
                return person_id
            seen.add(cur_id)
            nxt = await self._run_blocking(lambda: _read(cur_id))
            if nxt == cur_id:
                return cur_id
            cur_id = nxt
        return cur_id

    async def merge(
        self,
        *,
        tenant_id: str,
        canonical_person_id: str,
        merged_person_id: str,
        reason: str = "",
    ) -> MergeDecision:
        if canonical_person_id == merged_person_id:
            raise ValueError("cannot_merge_same_person")
        now = time.time()
        merge_id = f"merge-{uuid.uuid4().hex}"

        def _write() -> None:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT INTO person_merges(tenant_id, merged_person_id, canonical_person_id, merge_id, created_at, rolled_back_at, reason)
                    VALUES(?, ?, ?, ?, ?, NULL, ?)
                    ON CONFLICT(tenant_id, merged_person_id) DO UPDATE SET
                        canonical_person_id=excluded.canonical_person_id,
                        merge_id=excluded.merge_id,
                        created_at=excluded.created_at,
                        rolled_back_at=NULL,
                        reason=excluded.reason
                    """,
                    (tenant_id, merged_person_id, canonical_person_id, merge_id, now, reason),
                )
                con.execute(
                    """
                    INSERT INTO merge_audit(tenant_id, merge_id, canonical_person_id, merged_person_id, action, reason, created_at)
                    VALUES(?, ?, ?, ?, 'merge', ?, ?)
                    """,
                    (tenant_id, merge_id, canonical_person_id, merged_person_id, reason, now),
                )
            finally:
                con.close()

        await self._run_blocking(_write)
        return MergeDecision(
            tenant_id=tenant_id,
            merge_id=merge_id,
            canonical_person_id=canonical_person_id,
            merged_person_id=merged_person_id,
            reason=reason,
            created_at=now,
            rolled_back_at=None,
        )

    async def rollback(self, *, tenant_id: str, merged_person_id: str, reason: str = "") -> None:
        now = time.time()

        def _write() -> None:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT merge_id, canonical_person_id
                    FROM person_merges
                    WHERE tenant_id=? AND merged_person_id=? AND rolled_back_at IS NULL
                    """,
                    (tenant_id, merged_person_id),
                )
                row = cur.fetchone()
                if not row:
                    return
                merge_id, canonical_person_id = row
                con.execute(
                    """
                    UPDATE person_merges
                    SET rolled_back_at=?
                    WHERE tenant_id=? AND merged_person_id=?
                    """,
                    (now, tenant_id, merged_person_id),
                )
                con.execute(
                    """
                    INSERT INTO merge_audit(tenant_id, merge_id, canonical_person_id, merged_person_id, action, reason, created_at)
                    VALUES(?, ?, ?, ?, 'rollback', ?, ?)
                    """,
                    (tenant_id, merge_id, canonical_person_id, merged_person_id, reason, now),
                )
            finally:
                con.close()

        await self._run_blocking(_write)

    async def list_merges(self, *, tenant_id: str, limit: int = 200) -> List[Dict[str, object]]:
        def _read() -> List[Dict[str, object]]:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT merged_person_id, canonical_person_id, merge_id, created_at, rolled_back_at, reason
                    FROM person_merges
                    WHERE tenant_id=?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (tenant_id, int(limit)),
                )
                rows = cur.fetchall()
            finally:
                con.close()
            out: List[Dict[str, object]] = []
            for merged, canonical, merge_id, created_at, rolled_back_at, reason in rows or []:
                out.append(
                    {
                        "merged_person_id": str(merged),
                        "canonical_person_id": str(canonical),
                        "merge_id": str(merge_id),
                        "created_at": float(created_at),
                        "rolled_back_at": float(rolled_back_at) if rolled_back_at is not None else None,
                        "reason": str(reason) if reason is not None else "",
                    }
                )
            return out

        return await self._run_blocking(_read)

    async def get_active_redirects(self, *, tenant_id: str) -> Dict[str, str]:
        """Return merged_person_id -> canonical_person_id for active (non-rolled-back) merges."""

        def _read() -> Dict[str, str]:
            con = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT merged_person_id, canonical_person_id
                    FROM person_merges
                    WHERE tenant_id=? AND rolled_back_at IS NULL
                    """,
                    (tenant_id,),
                )
                rows = cur.fetchall()
            finally:
                con.close()
            out: Dict[str, str] = {}
            for merged, canonical in rows or []:
                if merged and canonical:
                    out[str(merged)] = str(canonical)
            return out

        return await self._run_blocking(_read)


__all__ = ["MergeDecision", "SqliteIdentityRegistry"]
