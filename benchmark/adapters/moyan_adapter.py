from __future__ import annotations

from typing import Any, Dict, List

from .base import BenchmarkAdapter, Query


class MoyanAdapter:
    """示例适配器：调用本地 modules/memory 服务或 HTTP API."""

    name = "moyan"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = base_url
        self._cache: List[Dict[str, Any]] = []

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        # TODO: 替换为实际写入逻辑，当前仅缓存占位
        self._cache = events

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        # TODO: 调用检索接口，返回候选事件列表
        return {"query_id": query.query_id, "candidates": [], "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        # TODO: 调用检索 + LLM 生成
        return {"query_id": query.query_id, "answer": None, "evidence": [], "adapter": self.name}


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """工厂方法，供 runner 动态构建."""

    return MoyanAdapter(base_url=options.get("base_url"))
