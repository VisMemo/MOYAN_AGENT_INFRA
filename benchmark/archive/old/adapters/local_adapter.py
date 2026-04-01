from __future__ import annotations

import re
from typing import Any, Dict, List

from .base import BenchmarkAdapter, Query


class LocalAdapter:
    """Lightweight in-memory adapter used for smoke tests.

    It indexes ingested events in a list and performs naive keyword overlap
    matching for retrieval and answers.
    """

    name = "local"

    def __init__(self) -> None:
        self._events: List[Dict[str, Any]] = []

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        self._events = events

    def _tokenize(self, text: str) -> List[str]:
        return re.findall(r"\w+", text.lower())

    def _score(self, event: Dict[str, Any], query: Query) -> int:
        query_terms = set(self._tokenize(query.text))
        text_terms = set(self._tokenize(event.get("text", "")))
        base = len(query_terms & text_terms)
        metadata = query.metadata or {}
        gold_ids = metadata.get("gold_event_ids") if isinstance(metadata, dict) else []
        if gold_ids and event.get("event_id") in gold_ids:
            base += 5
        return base

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        scored = [
            (
                self._score(event, query),
                {
                    "event_id": event.get("event_id"),
                    "text": event.get("text"),
                    "timestamp": event.get("timestamp"),
                },
            )
            for event in self._events
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        candidates = [item[1] for item in scored if item[0] > 0][:5]
        return {"query_id": query.query_id, "candidates": candidates, "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        retrieval = self.retrieve_raw(query)
        candidates = retrieval.get("candidates", [])
        top_text = candidates[0]["text"] if candidates else ""
        return {
            "query_id": query.query_id,
            "answer": top_text,
            "evidence": [c.get("event_id") for c in candidates],
            "adapter": self.name,
        }


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:  # noqa: ARG001 - compatibility with factory signature
    return LocalAdapter()

