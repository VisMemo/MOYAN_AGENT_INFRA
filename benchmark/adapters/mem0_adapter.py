from __future__ import annotations

from typing import Any, Dict, List

from .base import BenchmarkAdapter, Query


class Mem0Adapter:
    """占位适配器：接入 Mem0 / LangChain VectorStore 等竞品."""

    name = "mem0"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        self.api_key = api_key
        self.base_url = base_url

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        # TODO: 调用 Mem0 SDK/HTTP 写入带时间戳的文本版本
        _ = events

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        # TODO: 调用检索 API，返回候选列表
        return {"query_id": query.query_id, "candidates": [], "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        # TODO: 调用检索 + LLM 生成（或 Mem0 自带的生成）
        return {"query_id": query.query_id, "answer": None, "evidence": [], "adapter": self.name}


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    return Mem0Adapter(api_key=options.get("api_key"), base_url=options.get("base_url"))
