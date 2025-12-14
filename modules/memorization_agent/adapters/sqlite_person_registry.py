from __future__ import annotations

import asyncio
import sqlite3
import time
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class PersonNameRecord:
    tenant_id: str
    person_id: str
    manual_name: str
    updated_at: float


class SqlitePersonRegistry:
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
                CREATE TABLE IF NOT EXISTS person_names (
                    tenant_id TEXT NOT NULL,
                    person_id TEXT NOT NULL,
                    manual_name TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, person_id)
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_person_names_tenant ON person_names(tenant_id)")
        finally:
            con.close()

    async def set_name(self, *, tenant_id: str, person_id: str, manual_name: str) -> PersonNameRecord:
        now = time.time()

        def _write() -> None:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT INTO person_names(tenant_id, person_id, manual_name, updated_at)
                    VALUES(?, ?, ?, ?)
                    ON CONFLICT(tenant_id, person_id) DO UPDATE SET
                        manual_name=excluded.manual_name,
                        updated_at=excluded.updated_at
                    """,
                    (tenant_id, person_id, manual_name, now),
                )
            finally:
                con.close()

        await asyncio.to_thread(_write)
        return PersonNameRecord(tenant_id=tenant_id, person_id=person_id, manual_name=manual_name, updated_at=now)

    async def get_name(self, *, tenant_id: str, person_id: str) -> Optional[PersonNameRecord]:
        def _read() -> Optional[PersonNameRecord]:
            con = self._connect()
            try:
                cur = con.execute(
                    "SELECT manual_name, updated_at FROM person_names WHERE tenant_id=? AND person_id=?",
                    (tenant_id, person_id),
                )
                row = cur.fetchone()
            finally:
                con.close()
            if not row:
                return None
            manual_name, updated_at = row
            return PersonNameRecord(
                tenant_id=tenant_id,
                person_id=person_id,
                manual_name=str(manual_name),
                updated_at=float(updated_at),
            )

        return await asyncio.to_thread(_read)

    async def get_all_names(self, *, tenant_id: str) -> Dict[str, str]:
        def _read() -> Dict[str, str]:
            con = self._connect()
            try:
                cur = con.execute("SELECT person_id, manual_name FROM person_names WHERE tenant_id=?", (tenant_id,))
                rows = cur.fetchall()
            finally:
                con.close()
            out: Dict[str, str] = {}
            for pid, name in rows or []:
                if pid and name:
                    out[str(pid)] = str(name)
            return out

        return await asyncio.to_thread(_read)


__all__ = ["PersonNameRecord", "SqlitePersonRegistry"]

