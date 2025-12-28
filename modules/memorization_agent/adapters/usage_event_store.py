from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, date
from typing import Any, Dict, Iterable, List, Optional, Tuple
import json
import os
import sqlite3
import threading


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class UsageEvent:
    event_id: str
    tenant_id: str
    api_key_id: Optional[str]
    event_type: str
    ts: str
    status: str
    latency_ms: Optional[int]
    payload: Dict[str, Any]


@dataclass(frozen=True)
class UsageDailyRecord:
    tenant_id: str
    d: str
    requests_ingest_total: int
    requests_retrieval_total: int
    requests_search_total: int
    requests_other_total: int
    llm_calls_total: int
    llm_tokens_in_total: int
    llm_tokens_out_total: int
    graph_nodes_written_total: int
    vector_points_written_total: int


def _normalize_event(raw: Dict[str, Any]) -> UsageEvent:
    event_id = str(raw.get("event_id") or raw.get("id") or "").strip()
    if not event_id:
        raise ValueError("missing_event_id")
    tenant_id = str(raw.get("tenant_id") or "").strip()
    if not tenant_id:
        raise ValueError("missing_tenant_id")
    event_type = str(raw.get("event_type") or "").strip()
    if not event_type:
        raise ValueError("missing_event_type")
    api_key_id = str(raw.get("api_key_id") or "").strip() or None
    ts = str(raw.get("timestamp") or raw.get("ts") or "").strip() or _now_iso()
    status = str(raw.get("status") or "").strip() or "success"
    latency_ms = raw.get("latency_ms")
    try:
        latency_ms = int(latency_ms) if latency_ms is not None else None
    except Exception:
        latency_ms = None
    payload_raw = raw.get("payload")
    if payload_raw is None:
        payload_raw = raw.get("metrics")
    payload = dict(payload_raw) if isinstance(payload_raw, dict) else {}
    return UsageEvent(
        event_id=event_id,
        tenant_id=tenant_id,
        api_key_id=api_key_id,
        event_type=event_type,
        ts=ts,
        status=status,
        latency_ms=latency_ms,
        payload=payload,
    )


class UsageEventStore:
    def append_events(self, events: Iterable[Dict[str, Any]]) -> Tuple[int, int]:
        raise NotImplementedError

    def aggregate_daily(
        self,
        *,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[UsageDailyRecord]:
        raise NotImplementedError


class InMemoryUsageEventStore(UsageEventStore):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: Dict[str, UsageEvent] = {}
        self._daily: Dict[Tuple[str, str], UsageDailyRecord] = {}

    def append_events(self, events: Iterable[Dict[str, Any]]) -> Tuple[int, int]:
        accepted = 0
        deduped = 0
        with self._lock:
            for raw in events:
                evt = _normalize_event(dict(raw))
                if evt.event_id in self._events:
                    deduped += 1
                    continue
                self._events[evt.event_id] = evt
                accepted += 1
        return accepted, deduped

    def get_event(self, event_id: str) -> Optional[UsageEvent]:
        with self._lock:
            return self._events.get(str(event_id))

    def count(self) -> int:
        with self._lock:
            return len(self._events)

    def aggregate_daily(
        self,
        *,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[UsageDailyRecord]:
        with self._lock:
            records = _aggregate_daily_records(self._events.values(), start_date=start_date, end_date=end_date)
            for rec in records:
                self._daily[(rec.tenant_id, rec.d)] = rec
            return records

    def get_daily(self, tenant_id: str, d: str) -> Optional[UsageDailyRecord]:
        with self._lock:
            return self._daily.get((str(tenant_id), str(d)))


class SqliteUsageEventStore(UsageEventStore):
    def __init__(self, sqlite_path: str) -> None:
        self._path = str(sqlite_path or "").strip() or "usage_events.db"
        if self._path != ":memory:":
            base_dir = os.path.dirname(os.path.abspath(self._path))
            if base_dir and not os.path.exists(base_dir):
                os.makedirs(base_dir, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_events (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                api_key_id TEXT,
                event_type TEXT NOT NULL,
                ts TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms INTEGER,
                payload TEXT NOT NULL
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_usage_events_tenant_ts ON usage_events(tenant_id, ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_usage_events_key_ts ON usage_events(api_key_id, ts)")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_daily (
                tenant_id TEXT NOT NULL,
                d TEXT NOT NULL,
                requests_ingest_total INTEGER DEFAULT 0,
                requests_retrieval_total INTEGER DEFAULT 0,
                requests_search_total INTEGER DEFAULT 0,
                requests_other_total INTEGER DEFAULT 0,
                llm_calls_total INTEGER DEFAULT 0,
                llm_tokens_in_total INTEGER DEFAULT 0,
                llm_tokens_out_total INTEGER DEFAULT 0,
                graph_nodes_written_total INTEGER DEFAULT 0,
                vector_points_written_total INTEGER DEFAULT 0,
                PRIMARY KEY (tenant_id, d)
            )
            """
        )
        self._conn.commit()

    def append_events(self, events: Iterable[Dict[str, Any]]) -> Tuple[int, int]:
        accepted = 0
        deduped = 0
        with self._lock:
            cur = self._conn.cursor()
            for raw in events:
                evt = _normalize_event(dict(raw))
                cur.execute(
                    """
                    INSERT OR IGNORE INTO usage_events(
                        id, tenant_id, api_key_id, event_type, ts, status, latency_ms, payload
                    ) VALUES (?,?,?,?,?,?,?,?)
                    """,
                    (
                        evt.event_id,
                        evt.tenant_id,
                        evt.api_key_id,
                        evt.event_type,
                        evt.ts,
                        evt.status,
                        evt.latency_ms,
                        json.dumps(evt.payload, ensure_ascii=False),
                    ),
                )
                if cur.rowcount == 1:
                    accepted += 1
                else:
                    deduped += 1
            self._conn.commit()
        return accepted, deduped

    def get_event(self, event_id: str) -> Optional[UsageEvent]:
        cur = self._conn.cursor()
        cur.execute(
            "SELECT id, tenant_id, api_key_id, event_type, ts, status, latency_ms, payload FROM usage_events WHERE id=?",
            (str(event_id),),
        )
        row = cur.fetchone()
        if not row:
            return None
        payload = {}
        try:
            payload = json.loads(row[7]) if row[7] else {}
        except Exception:
            payload = {}
        return UsageEvent(
            event_id=str(row[0]),
            tenant_id=str(row[1]),
            api_key_id=(str(row[2]) if row[2] else None),
            event_type=str(row[3]),
            ts=str(row[4]),
            status=str(row[5]),
            latency_ms=(int(row[6]) if row[6] is not None else None),
            payload=payload,
        )

    def count(self) -> int:
        cur = self._conn.cursor()
        cur.execute("SELECT COUNT(1) FROM usage_events")
        row = cur.fetchone()
        return int(row[0]) if row else 0

    def aggregate_daily(
        self,
        *,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[UsageDailyRecord]:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("SELECT id, tenant_id, api_key_id, event_type, ts, status, latency_ms, payload FROM usage_events")
            rows = cur.fetchall()
            events: List[UsageEvent] = []
            for row in rows:
                payload = {}
                try:
                    payload = json.loads(row[7]) if row[7] else {}
                except Exception:
                    payload = {}
                events.append(
                    UsageEvent(
                        event_id=str(row[0]),
                        tenant_id=str(row[1]),
                        api_key_id=(str(row[2]) if row[2] else None),
                        event_type=str(row[3]),
                        ts=str(row[4]),
                        status=str(row[5]),
                        latency_ms=(int(row[6]) if row[6] is not None else None),
                        payload=payload,
                    )
                )
            records = _aggregate_daily_records(events, start_date=start_date, end_date=end_date)
            for rec in records:
                cur.execute(
                    """
                    INSERT INTO usage_daily(
                        tenant_id, d,
                        requests_ingest_total, requests_retrieval_total, requests_search_total, requests_other_total,
                        llm_calls_total, llm_tokens_in_total, llm_tokens_out_total,
                        graph_nodes_written_total, vector_points_written_total
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(tenant_id, d) DO UPDATE SET
                        requests_ingest_total=excluded.requests_ingest_total,
                        requests_retrieval_total=excluded.requests_retrieval_total,
                        requests_search_total=excluded.requests_search_total,
                        requests_other_total=excluded.requests_other_total,
                        llm_calls_total=excluded.llm_calls_total,
                        llm_tokens_in_total=excluded.llm_tokens_in_total,
                        llm_tokens_out_total=excluded.llm_tokens_out_total,
                        graph_nodes_written_total=excluded.graph_nodes_written_total,
                        vector_points_written_total=excluded.vector_points_written_total
                    """,
                    (
                        rec.tenant_id,
                        rec.d,
                        rec.requests_ingest_total,
                        rec.requests_retrieval_total,
                        rec.requests_search_total,
                        rec.requests_other_total,
                        rec.llm_calls_total,
                        rec.llm_tokens_in_total,
                        rec.llm_tokens_out_total,
                        rec.graph_nodes_written_total,
                        rec.vector_points_written_total,
                    ),
                )
            self._conn.commit()
        return records

    def get_daily(self, tenant_id: str, d: str) -> Optional[UsageDailyRecord]:
        cur = self._conn.cursor()
        cur.execute(
            """
            SELECT tenant_id, d,
                requests_ingest_total, requests_retrieval_total, requests_search_total, requests_other_total,
                llm_calls_total, llm_tokens_in_total, llm_tokens_out_total,
                graph_nodes_written_total, vector_points_written_total
            FROM usage_daily WHERE tenant_id=? AND d=?
            """,
            (str(tenant_id), str(d)),
        )
        row = cur.fetchone()
        if not row:
            return None
        return UsageDailyRecord(
            tenant_id=str(row[0]),
            d=str(row[1]),
            requests_ingest_total=int(row[2]),
            requests_retrieval_total=int(row[3]),
            requests_search_total=int(row[4]),
            requests_other_total=int(row[5]),
            llm_calls_total=int(row[6]),
            llm_tokens_in_total=int(row[7]),
            llm_tokens_out_total=int(row[8]),
            graph_nodes_written_total=int(row[9]),
            vector_points_written_total=int(row[10]),
        )


def _parse_iso_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        return datetime.fromisoformat(txt).date()
    except Exception:
        return None


def _safe_int(value: Any) -> int:
    try:
        if value is None:
            return 0
        return int(value)
    except Exception:
        return 0


def _aggregate_daily_records(
    events: Iterable[UsageEvent],
    *,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> List[UsageDailyRecord]:
    buckets: Dict[Tuple[str, str], Dict[str, int]] = {}
    for evt in events:
        d = _parse_iso_date(evt.ts)
        if d is None:
            continue
        if start_date and d < start_date:
            continue
        if end_date and d > end_date:
            continue
        tenant_id = str(evt.tenant_id or "").strip()
        if not tenant_id:
            continue
        key = (tenant_id, d.isoformat())
        agg = buckets.setdefault(
            key,
            {
                "requests_ingest_total": 0,
                "requests_retrieval_total": 0,
                "requests_search_total": 0,
                "requests_other_total": 0,
                "llm_calls_total": 0,
                "llm_tokens_in_total": 0,
                "llm_tokens_out_total": 0,
                "graph_nodes_written_total": 0,
                "vector_points_written_total": 0,
            },
        )
        payload = evt.payload or {}
        if evt.event_type == "request":
            path = str(payload.get("path") or "")
            if path == "/ingest/dialog/v1":
                agg["requests_ingest_total"] += 1
            elif path == "/retrieval/dialog/v2":
                agg["requests_retrieval_total"] += 1
            elif path in {"/search", "/graph/v1/search"}:
                agg["requests_search_total"] += 1
            else:
                agg["requests_other_total"] += 1
        elif evt.event_type == "llm":
            agg["llm_calls_total"] += 1
            agg["llm_tokens_in_total"] += _safe_int(payload.get("prompt_tokens"))
            agg["llm_tokens_out_total"] += _safe_int(payload.get("completion_tokens"))
        elif evt.event_type == "write":
            agg["graph_nodes_written_total"] += _safe_int(payload.get("graph_nodes_written"))
            agg["vector_points_written_total"] += _safe_int(payload.get("vector_points_written"))
    records: List[UsageDailyRecord] = []
    for (tenant_id, day), agg in buckets.items():
        records.append(
            UsageDailyRecord(
                tenant_id=tenant_id,
                d=day,
                requests_ingest_total=agg["requests_ingest_total"],
                requests_retrieval_total=agg["requests_retrieval_total"],
                requests_search_total=agg["requests_search_total"],
                requests_other_total=agg["requests_other_total"],
                llm_calls_total=agg["llm_calls_total"],
                llm_tokens_in_total=agg["llm_tokens_in_total"],
                llm_tokens_out_total=agg["llm_tokens_out_total"],
                graph_nodes_written_total=agg["graph_nodes_written_total"],
                vector_points_written_total=agg["vector_points_written_total"],
            )
        )
    return records


__all__ = [
    "UsageEvent",
    "UsageEventStore",
    "InMemoryUsageEventStore",
    "SqliteUsageEventStore",
    "UsageDailyRecord",
]
