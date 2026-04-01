from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Protocol


@dataclass
class Query:
    """标准化查询模型，便于在不同系统之间复用."""

    query_id: str
    text: str
    task: str  # L1/L2/L3/L4/L5
    metadata: Dict[str, Any] | None = None
    filters: Dict[str, Any] | None = None
    top_k: int | None = None


class BenchmarkAdapter(Protocol):
    """所有系统适配器的统一接口."""

    name: str

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:  # pragma: no cover - interface stub
        """导入标准化的 LifeLog 事件列表."""
        ...

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:  # pragma: no cover - interface stub
        """仅执行检索，返回候选事件/片段及元数据."""
        ...

    def answer(self, query: Query) -> Dict[str, Any]:  # pragma: no cover - interface stub
        """执行检索 + LLM 生成，返回最终答案与使用到的证据."""
        ...
