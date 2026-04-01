from __future__ import annotations

import json
from typing import Any, Dict, List

import requests

from .base import BenchmarkAdapter, Query


class Mem0Adapter:
    """调用 Mem0 的 HTTP API（或兼容接口）；无配置则拒绝运行."""

    name = "mem0"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        ingest_path: str = "/memories",
        search_path: str = "/search",
        timeout: float = 15.0,
    ) -> None:
        if not base_url:
            raise ValueError("Mem0Adapter requires base_url for live calls")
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
                        "task": ev.get("states", {}).get("source_task"),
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
        payload = {"query": query.text, "top_k": query.top_k or 5}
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
        # Mem0 typically returns text memories; surface the top as the answer stub.
        top_text = candidates[0].get("text") if candidates else ""
        return {
            "query_id": query.query_id,
            "answer": top_text,
            "evidence": [c.get("event_id") for c in candidates],
            "adapter": self.name,
        }


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    return Mem0Adapter(
        api_key=options.get("api_key"),
        base_url=options.get("base_url"),
        ingest_path=options.get("ingest_path", "/memories"),
        search_path=options.get("search_path", "/search"),
        timeout=options.get("timeout", 15.0),
    )
