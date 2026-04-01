from __future__ import annotations

import json
from typing import Any, Dict, List

import requests

from .base import BenchmarkAdapter, Query


class ZepAdapter:
    """连接 Zep HTTP API；无 base_url 时直接报错，禁止内存兜底."""

    name = "zep"

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        ingest_path: str = "/api/v1/memories",
        search_path: str = "/api/v1/search",
        timeout: float = 15.0,
    ) -> None:
        if not base_url:
            raise ValueError("ZepAdapter requires base_url for live calls")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.ingest_path = ingest_path
        self.search_path = search_path
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        payload = {
            "memories": [
                {
                    "text": ev.get("text", ""),
                    "metadata": {
                        "event_id": ev.get("event_id"),
                        "timestamp": ev.get("timestamp"),
                        "user_id": ev.get("user_id"),
                    },
                }
                for ev in events
            ]
        }
        resp = requests.post(
            f"{self.base_url}{self.ingest_path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        payload = {"text": query.text, "top_k": query.top_k or 5}
        resp = requests.post(
            f"{self.base_url}{self.search_path}",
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
                "timestamp": item.get("metadata", {}).get("timestamp"),
            }
            for item in data.get("results", [])
        ]
        return {"query_id": query.query_id, "candidates": candidates, "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        retrieval = self.retrieve_raw(query)
        candidates = retrieval.get("candidates", [])
        top_text = candidates[0].get("text") if candidates else ""
        return {
            "query_id": query.query_id,
            "answer": top_text,
            "evidence": [c.get("event_id") for c in candidates],
            "adapter": self.name,
        }


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    return ZepAdapter(
        base_url=options.get("base_url"),
        api_key=options.get("api_key"),
        ingest_path=options.get("ingest_path", "/api/v1/memories"),
        search_path=options.get("search_path", "/api/v1/search"),
        timeout=options.get("timeout", 15.0),
    )
