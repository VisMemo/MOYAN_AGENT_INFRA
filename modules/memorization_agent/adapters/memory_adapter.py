from __future__ import annotations

"""
Thin adapter to use Memory SDK/Service.
Wire up in later cycles; placeholder for interface stability.
"""

import logging
import time
from typing import Any, Dict, List, Mapping

from modules.memorization_agent.application.metrics import inc, observe
from modules.memorization_agent.application.write_guard import guard_entries_edges
from modules.memorization_agent.application.errors import AdapterError

try:
    import anyio
except Exception:
    anyio = None  # type: ignore


class MemoryAdapter:
    def __init__(self, mode: str = "local", base_url: str | None = None) -> None:
        self.mode = mode
        self.base_url = base_url
        self._svc = None
        # simple circuit-breaker state per endpoint
        self._cb_state = {"write": "closed", "link": "closed", "update": "closed"}
        self._cb_fail = {"write": 0, "link": 0, "update": 0}
        self._cb_open_until = {"write": 0.0, "link": 0.0, "update": 0.0}
        self._cb_threshold = 5
        self._cb_reset_timeout = 10.0  # seconds
        self._routing_headers: Dict[str, str] = {}
        try:
            import os as _os
            self._token = _os.getenv("MEMORY_API_TOKEN")
            self._token_header = _os.getenv("MEMORY_API_TOKEN_HEADER", "X-API-Token")
        except Exception:
            self._token = None
            self._token_header = "X-API-Token"
        self._logger = logging.getLogger(__name__)

    def _headers(self) -> dict:
        hdrs: Dict[str, str] = {}
        if self._token:
            hdrs[self._token_header] = self._token
        if self._routing_headers:
            hdrs.update(self._routing_headers)
        return hdrs

    def set_routing_headers(self, headers: Mapping[str, str] | None) -> None:
        """Set default routing headers for downstream Memory service calls."""

        self._routing_headers = {k: str(v) for k, v in (headers or {}).items() if v}

    # ---- reliability helpers (HTTP mode) ----
    def _cb_allow(self, name: str) -> bool:
        import time
        state = self._cb_state.get(name, "closed")
        if state == "open":
            if time.time() >= self._cb_open_until.get(name, 0):
                # half-open trial
                self._cb_state[name] = "half_open"
                return True
            return False
        return True

    def _cb_on_success(self, name: str) -> None:
        self._cb_state[name] = "closed"
        self._cb_fail[name] = 0

    def _cb_on_failure(self, name: str) -> None:
        import time
        self._cb_fail[name] = 1 + int(self._cb_fail.get(name, 0))
        if self._cb_fail[name] >= self._cb_threshold:
            self._cb_state[name] = "open"
            self._cb_open_until[name] = time.time() + self._cb_reset_timeout

    def _derive_idem_key_write(self, entries: List[Any], edges: List[Any]) -> str | None:
        try:
            import hashlib, json
            run_id = None
            for e in (entries or []):
                md = getattr(e, "metadata", None) or {}
                run_id = md.get("run_id")
                if run_id:
                    break
            # canonical minimal payload hash
            canon = {
                "run": run_id,
                "n": len(entries or []),
                "m": len(edges or []),
                "kinds": [getattr(e, "kind", None) for e in (entries or [])][:8],
            }
            blob = json.dumps(canon, sort_keys=True).encode("utf-8")
            return hashlib.sha1(blob).hexdigest()
        except Exception:
            return None

    def _derive_idem_key(self, prefix: str, *parts: str) -> str:
        import hashlib
        payload = ("|".join([prefix, *[str(p) for p in parts]])).encode("utf-8")
        return hashlib.sha1(payload).hexdigest()

    async def _post_json_with_retries(self, url: str, json_payload: dict, *, headers: dict | None = None, endpoint: str = "write", idem_key: str | None = None) -> dict:
        import asyncio, random, httpx
        if not self._cb_allow(endpoint):
            try:
                self._logger.warning(
                    "memorization.graph_builder.http.circuit_open",
                    extra={"event": "memorization.graph_builder.http.circuit_open", "endpoint": endpoint},
                )
            except Exception:
                pass
            raise RuntimeError(f"circuit_open:{endpoint}")
        hdrs = dict(self._headers())
        if headers:
            hdrs.update(headers)
        if idem_key:
            hdrs.setdefault("Idempotency-Key", idem_key)
        if "Idempotency-Key" not in hdrs:
            hdrs["Idempotency-Key"] = self._derive_idem_key(endpoint, str(time.time()))

        delay = 0.2
        last_err: Exception | None = None
        start = time.perf_counter()
        for attempt in range(5):
            try:
                # Do not trust env proxies by default; local shells may inject SOCKS schemes
                # that httpx does not support, and CI should be proxy-free.
                async with httpx.AsyncClient(timeout=30, headers=hdrs, trust_env=False) as client:
                    r = await client.post(url, json=json_payload)
                    # link is idempotent; duplicates may return 409 Conflict depending on backend policy.
                    if endpoint == "link" and r.status_code == 409:
                        self._cb_on_success(endpoint)
                        inc(
                            "memorization_graph_builder_http_requests_total",
                            labels={"endpoint": endpoint, "status": "conflict"},
                        )
                        return {"ok": True, "conflict": True}
                    if r.status_code >= 500:
                        raise httpx.HTTPError(f"server_error:{r.status_code}")
                    r.raise_for_status()
                    self._cb_on_success(endpoint)
                    latency_ms = int((time.perf_counter() - start) * 1000)
                    inc(
                        "memorization_graph_builder_http_requests_total",
                        labels={"endpoint": endpoint, "status": "ok"},
                    )
                    observe(
                        "memorization_graph_builder_http_latency_ms",
                        latency_ms,
                        labels={"endpoint": endpoint},
                    )
                    return r.json() if r.headers.get("content-type","" ).startswith("application/json") else {}
            except Exception as e:
                last_err = e
                self._cb_on_failure(endpoint)
                inc(
                    "memorization_graph_builder_http_requests_total",
                    labels={"endpoint": endpoint, "status": "error"},
                )
                # exponential backoff with jitter
                await asyncio.sleep(delay + random.uniform(0, delay))
                delay = min(delay * 2, 2.0)
        # exhausted
        raise last_err if last_err else RuntimeError("http_post_failed")

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        # Guard writes (three-keys + relation whitelist). Derive defaults from first entry metadata.
        try:
            defaults: Dict[str, Any] = {}
            if entries:
                md0 = getattr(entries[0], "metadata", {}) or {}
                for k in ("user_id", "memory_domain", "run_id", "memory_scope"):
                    if k in md0:
                        defaults[k] = md0.get(k)
            guard_entries_edges(entries, edges, defaults)
        except Exception as e:
            raise AdapterError(str(e))

        if self.mode == "local":
            # lazy import to avoid heavy deps at import time
            from modules.memory.api.server import create_service
            from modules.event_bus import bus as event_bus

            if self._svc is None:
                self._svc = create_service()
                try:
                    # wire memory_ready to local event bus for end-to-end flows
                    self._svc.set_event_publisher(event_bus.publish)
                except Exception:
                    pass
                # Best-effort ensure collections exist in local mode before first write
                # Use service's sync runner to avoid event-loop warnings
                try:
                    self._svc._run_sync(self._svc.vectors.ensure_collections())
                except Exception:
                    pass
            ver = await self._svc.write(entries, edges)
            return {"version": ver.value, "count": len(entries)}
        elif self.mode == "http":
            if not self.base_url:
                raise ValueError("base_url required for http mode")
            payload = {
                "entries": [e.model_dump() for e in entries],
                "links": [ed.model_dump() for ed in (edges or [])],
                "upsert": True,
            }
            idem = self._derive_idem_key_write(entries, edges)
            if idem is None:
                idem = self._derive_idem_key("write", str(time.time()))
            return await self._post_json_with_retries(f"{self.base_url}/write", payload, endpoint="write", idem_key=idem)
        else:
            raise ValueError(f"unknown memory adapter mode: {self.mode}")

    async def link(self, src_id: str, dst_id: str, rel_type: str, *, weight: float | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        if self.mode == "local":
            from modules.memory.api.server import create_service
            from modules.event_bus import bus as event_bus

            if self._svc is None:
                self._svc = create_service()
                try:
                    self._svc.set_event_publisher(event_bus.publish)
                except Exception:
                    pass
            try:
                ok = await self._svc.link(src_id, dst_id, rel_type, weight=weight, confirm=confirm)
                return {"ok": ok}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        elif self.mode == "http":
            if not self.base_url:
                raise ValueError("base_url required for http mode")
            payload = {
                "src_id": src_id,
                "dst_id": dst_id,
                "rel_type": rel_type,
                "weight": weight,
                "confirm": confirm,
            }
            idem = self._derive_idem_key("link", src_id, dst_id, rel_type, str(bool(confirm)))
            try:
                return await self._post_json_with_retries(f"{self.base_url}/link", payload, endpoint="link", idem_key=idem)
            except Exception as e:
                # best-effort 409 handling if server returns conflict-like text
                return {"ok": False, "error": str(e)}
        else:
            raise ValueError(f"unknown memory adapter mode: {self.mode}")

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        if self.mode == "local":
            from modules.memory.api.server import create_service
            from modules.event_bus import bus as event_bus

            if self._svc is None:
                self._svc = create_service()
                try:
                    self._svc.set_event_publisher(event_bus.publish)
                except Exception:
                    pass
            try:
                ver = await self._svc.update(memory_id, patch, reason=reason, confirm=confirm)
                return {"ok": True, "version": ver.value}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        elif self.mode == "http":
            if not self.base_url:
                raise ValueError("base_url required for http mode")
            payload = {"id": memory_id, "patch": patch, "reason": reason, "confirm": confirm}
            idem = self._derive_idem_key("update", memory_id)
            try:
                resp = await self._post_json_with_retries(f"{self.base_url}/update", payload, endpoint="update", idem_key=idem)
                return {"ok": True, **(resp or {})}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        else:
            raise ValueError(f"unknown memory adapter mode: {self.mode}")

    async def rollback_version(self, version: str) -> Dict[str, Any]:
        if self.mode == "local":
            from modules.memory.api.server import create_service
            if self._svc is None:
                self._svc = create_service()
                try:
                    from modules.event_bus import bus as event_bus
                    self._svc.set_event_publisher(event_bus.publish)
                except Exception:
                    pass
            try:
                ok = await self._svc.rollback_version(version)
                return {"ok": bool(ok)}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        elif self.mode == "http":
            import httpx
            if not self.base_url:
                raise ValueError("base_url required for http mode")
            async with httpx.AsyncClient(timeout=30, headers=self._headers(), trust_env=False) as client:
                r = await client.post(f"{self.base_url}/rollback", json={"version": version})
                if r.status_code >= 400:
                    return {"ok": False, "error": r.text}
                return r.json() or {"ok": True}
        else:
            raise ValueError(f"unknown memory adapter mode: {self.mode}")
