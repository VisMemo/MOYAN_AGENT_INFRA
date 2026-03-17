from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional


FactType = Literal["fact", "preference", "task", "rule"]
OpType = Literal["ADD", "UPDATE", "DELETE", "KEEP"]
ScopeType = Literal["permanent", "until_changed", "temporary"]
StatusType = Literal["open", "done", "cancelled", "n/a"]
SpeakerType = Literal["A", "B", "Unknown", "Both"]
ImportanceType = Literal["low", "medium", "high"]


@dataclass
class FactItem:
    """中间层抽取结果，尚未绑定具体 MemoryEntry 结构。

    对齐 docs/时空知识记忆系统构建理论/5. 文本层设计/文本记忆统一接入方案.md 中的输出 Schema，
    但保持简单易映射。
    """

    op: OpType
    fact_type: FactType
    statement: str
    title: str | None = None
    id: str | None = None  # optional old id for UPDATE/DELETE
    status: StatusType = "n/a"
    scope: ScopeType = "until_changed"
    valid_from: Optional[str] = None  # ISO datetime
    valid_to: Optional[str] = None
    source_sample_id: str | None = None
    source_session_id: str | None = None
    source_turn_ids: List[str] = field(default_factory=list)  # e.g. ["D5:3", "D5:4"]
    rationale: str | None = None
    # v2 新增字段
    speaker: str = "Unknown"  # A | B | Unknown | Both
    importance: str = "medium"  # low | medium | high
    mentions: List[str] = field(default_factory=list)  # 提及的实体/概念
    
    # v3 Temporal Grounding (TimeSlice 锚定核心)
    # 存储提取到的时间锚点信息，用于后续构建 TimeSlice 关联
    temporal_grounding: List[Dict[str, str]] = field(default_factory=list) 
    # Example: [{"text": "last Friday", "estimated": "2023-07-07", "confidence": "high"}]

    extra: Dict[str, Any] = field(default_factory=dict)


def factitem_from_dict(d: Dict[str, Any]) -> FactItem:
    """构造 FactItem，并做宽松的字段兼容."""

    return FactItem(
        op=str(d.get("op", "ADD")).upper() or "ADD",  # type: ignore[arg-type]
        fact_type=str(d.get("type") or d.get("fact_type") or "fact"),  # type: ignore[arg-type]
        statement=str(d.get("statement") or d.get("text") or "").strip(),
        title=(d.get("title") or None),
        id=d.get("id") or None,
        status=str(d.get("status") or "n/a"),  # type: ignore[arg-type]
        scope=str(d.get("scope") or "until_changed"),  # type: ignore[arg-type]
        valid_from=d.get("valid_from"),
        valid_to=d.get("valid_to"),
        source_sample_id=d.get("source_sample_id") or d.get("sample_id"),
        source_session_id=d.get("source_session_id"),
        source_turn_ids=list(d.get("source_turn_ids") or d.get("turn_ids") or []),
        rationale=d.get("rationale") or None,
        # v2 新增字段
        speaker=str(d.get("speaker") or "Unknown"),
        importance=str(d.get("importance") or "medium"),
        mentions=list(d.get("mentions") or []),
        # v3 新增字段
        temporal_grounding=list(d.get("temporal_grounding") or []),
        extra={k: v for k, v in d.items() if k not in {
            "op",
            "type",
            "fact_type",
            "statement",
            "text",
            "title",
            "id",
            "status",
            "scope",
            "valid_from",
            "valid_to",
            "source_sample_id",
            "sample_id",
            "source_session_id",
            "source_turn_ids",
            "turn_ids",
            "rationale",
            "speaker",
            "importance",
            "mentions",
            "temporal_grounding",
        }},
    )


