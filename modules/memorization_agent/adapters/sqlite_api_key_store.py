from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ApiKeyRecord:
    api_key: str
    tenant_id: str
    status: str
    created_at: float
    disabled_at: Optional[float] = None


class SqliteApiKeyStore:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path, timeout=30, isolation_level=None, check_same_thread=False)

    def _ensure_schema(self) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS api_keys (
                        api_key TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        disabled_at REAL
                    )
                    """
                )
                con.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_tenant ON api_keys(tenant_id)")
            finally:
                con.close()

    def generate_key(self, *, bytes_: int = 24) -> str:
        return secrets.token_urlsafe(bytes_)

    def upsert(self, *, api_key: str, tenant_id: str, status: str = "active") -> ApiKeyRecord:
        now = time.time()
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT INTO api_keys(api_key, tenant_id, status, created_at, disabled_at)
                    VALUES(?, ?, ?, ?, NULL)
                    ON CONFLICT(api_key) DO UPDATE SET
                        tenant_id=excluded.tenant_id,
                        status=excluded.status
                    """,
                    (api_key, tenant_id, status, now),
                )
            finally:
                con.close()
        return ApiKeyRecord(api_key=api_key, tenant_id=tenant_id, status=status, created_at=now)

    def disable(self, *, api_key: str) -> None:
        now = time.time()
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    "UPDATE api_keys SET status='disabled', disabled_at=? WHERE api_key=?",
                    (now, api_key),
                )
            finally:
                con.close()

    def resolve_tenant(self, *, api_key: str) -> Optional[str]:
        if not api_key:
            return None
        with self._lock:
            con = self._connect()
            try:
                cur = con.execute("SELECT tenant_id, status FROM api_keys WHERE api_key=?", (api_key,))
                row = cur.fetchone()
            finally:
                con.close()
        if not row:
            return None
        tenant_id, status = row
        if status != "active":
            return None
        return str(tenant_id)


__all__ = ["ApiKeyRecord", "SqliteApiKeyStore"]

