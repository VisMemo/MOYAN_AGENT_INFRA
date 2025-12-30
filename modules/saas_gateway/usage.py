from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional, Sequence
import hashlib
import time

import httpx


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_request_event_id(tenant_id: str, api_key_id: Optional[str], request_id: str) -> str:
    seed = f"{tenant_id}|{api_key_id or ''}|{request_id}"
    digest = hashlib.sha256(seed.encode()).hexdigest()[:32]
    return f"request_{digest}"


def _get_header(scope: Dict[str, Any], name: str) -> Optional[str]:
    want = name.lower().encode()
    for key, val in scope.get("headers") or []:
        if key.lower() == want:
            try:
                return val.decode()
            except Exception:
                return None
    return None


def build_request_usage_event(
    *,
    tenant_id: str,
    api_key_id: Optional[str],
    request_id: str,
    path: str,
    method: str,
    status: int,
    latency_ms: int,
    request_bytes: int,
    response_bytes: int,
) -> Dict[str, Any]:
    return {
        "event_id": _hash_request_event_id(tenant_id, api_key_id, request_id),
        "event_type": "request",
        "tenant_id": tenant_id,
        "api_key_id": api_key_id,
        "request_id": request_id,
        "timestamp": _now_iso(),
        "metrics": {
            "path": path,
            "method": method,
            "status": int(status),
            "latency_ms": int(latency_ms),
            "request_bytes": int(request_bytes),
            "response_bytes": int(response_bytes),
        },
    }


EmitFn = Callable[[Dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class UsageRequestConfig:
    tenant_header: str = "x-tenant-id"
    api_key_header: str = "x-api-key-id"
    request_id_header: str = "x-request-id"
    exclude_paths: Sequence[str] = ("/health", "/metrics", "/metrics_prom")


class UsageRequestMiddleware:
    def __init__(self, app: Any, *, emit: EmitFn, config: Optional[UsageRequestConfig] = None) -> None:
        self.app = app
        self.emit = emit
        self.config = config or UsageRequestConfig()

    async def __call__(self, scope: Dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        if path in set(self.config.exclude_paths):
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status_code = 500
        response_bytes = 0

        async def _send(message: Dict[str, Any]) -> None:
            nonlocal status_code, response_bytes
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status") or 500)
            if message.get("type") == "http.response.body":
                body = message.get("body") or b""
                response_bytes += len(body)
            await send(message)

        await self.app(scope, receive, _send)

        tenant_id = _get_header(scope, self.config.tenant_header)
        request_id = _get_header(scope, self.config.request_id_header)
        if not tenant_id or not request_id:
            return
        api_key_id = _get_header(scope, self.config.api_key_header)
        req_len = _get_header(scope, "content-length")
        try:
            request_bytes = int(req_len) if req_len is not None else 0
        except Exception:
            request_bytes = 0
        latency_ms = int((time.perf_counter() - started) * 1000)
        event = build_request_usage_event(
            tenant_id=str(tenant_id),
            api_key_id=(str(api_key_id) if api_key_id else None),
            request_id=str(request_id),
            path=path,
            method=str(scope.get("method") or ""),
            status=int(status_code),
            latency_ms=int(latency_ms),
            request_bytes=int(request_bytes),
            response_bytes=int(response_bytes),
        )
        await self.emit(event)


class HttpUsageEventEmitter:
    def __init__(
        self,
        *,
        sink_url: str,
        internal_key: Optional[str] = None,
        timeout_s: float = 3.0,
    ) -> None:
        self._url = str(sink_url or "").strip()
        self._internal_key = str(internal_key or "").strip() or None
        self._timeout_s = float(timeout_s)

    async def __call__(self, event: Dict[str, Any]) -> None:
        if not self._url:
            return
        headers = {}
        if self._internal_key:
            headers["X-Internal-Key"] = self._internal_key
        payload = {"events": [event]}
        async with httpx.AsyncClient(timeout=self._timeout_s) as client:
            await client.post(self._url, json=payload, headers=headers)


__all__ = [
    "UsageRequestConfig",
    "UsageRequestMiddleware",
    "HttpUsageEventEmitter",
    "build_request_usage_event",
]
