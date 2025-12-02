from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import requests

from .base import BenchmarkAdapter, Query


class MoyanAdapter:
    """调用正在运行的 modules/memory HTTP 服务，禁止使用内存假实现."""

    name = "moyan"

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        tenant_id: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not base_url:
            raise ValueError("MoyanAdapter requires a base_url to call the live memory service")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.tenant_id = tenant_id
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.tenant_id:
            headers["X-Tenant-ID"] = self.tenant_id
        return headers

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        payload = {
            "entries": [
                {
                    "text": ev.get("text", ""),
                    "metadata": {
                        "event_id": ev.get("event_id"),
                        "tenant_id": ev.get("tenant_id"),
                        "user_id": ev.get("user_id"),
                        "task": ev.get("states", {}).get("source_task"),
                    },
                    "timestamp": ev.get("timestamp"),
                }
                for ev in events
            ]
        }
        resp = requests.post(
            f"{self.base_url}/write",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "query": query.text,
            "filters": query.filters or {},
            "top_k": query.top_k or 5,
        }
        resp = requests.post(
            f"{self.base_url}/search",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = [
            {
                "event_id": item.get("metadata", {}).get("event_id") or item.get("id"),
                "text": item.get("text"),
                "score": item.get("score"),
                "timestamp": item.get("timestamp"),
            }
            for item in data.get("results", [])
        ]
        return {"query_id": query.query_id, "candidates": candidates, "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        retrieval = self.retrieve_raw(query)
        payload = {
            "query": query.text,
            "retrieval": retrieval.get("candidates", []),
        }
        resp = requests.post(
            f"{self.base_url}/timeline_summary",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data: Dict[str, Any] = resp.json() if resp.content else {}
        return {
            "query_id": query.query_id,
            "answer": data.get("answer") or data.get("summary", ""),
            "evidence": [c.get("event_id") for c in retrieval.get("candidates", [])],
            "adapter": self.name,
        }


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """工厂方法，供 runner 动态构建."""

    return MoyanAdapter(
        base_url=options.get("base_url"),
        api_key=options.get("api_key"),
        tenant_id=options.get("tenant_id"),
        timeout=options.get("timeout", 15.0),
    )
