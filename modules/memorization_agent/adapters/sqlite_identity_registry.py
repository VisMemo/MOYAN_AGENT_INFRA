from __future__ import annotations

import asyncio
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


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
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path, timeout=30, isolation_level=None, check_same_thread=False)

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
        finally:
            con.close()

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
            nxt = await asyncio.to_thread(_read, cur_id)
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

        await asyncio.to_thread(_write)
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

        await asyncio.to_thread(_write)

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

        return await asyncio.to_thread(_read)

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

        return await asyncio.to_thread(_read)


__all__ = ["MergeDecision", "SqliteIdentityRegistry"]
