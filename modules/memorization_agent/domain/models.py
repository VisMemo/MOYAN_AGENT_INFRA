from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple


@dataclass(frozen=True)
class GraphEvidence:
    """Immutable evidence node captured by extractors.

    This is intentionally kept separate from the Memory service models to avoid
    mid-pipeline mutation; downstream mappers should convert to the concrete
    `modules.memory.contracts.graph_models.Evidence` shape.
    """

    id: str
    segment_id: Optional[str]
    source_id: str
    algorithm: str
    algorithm_version: str
    confidence: float
    modality: str
    embedding: Optional[Tuple[float, ...]] = None
    bbox: Optional[str] = None
    offset_in_segment: Optional[float] = None
    text: Optional[str] = None
    subtype: Optional[str] = None
    extras: Dict[str, Any] = field(default_factory=dict)

    def with_extras(self, **kwargs: Any) -> "GraphEvidence":
        data = dict(self.extras)
        data.update({k: v for k, v in kwargs.items() if v is not None})
        return GraphEvidence(
            id=self.id,
            segment_id=self.segment_id,
            source_id=self.source_id,
            algorithm=self.algorithm,
            algorithm_version=self.algorithm_version,
            confidence=self.confidence,
            modality=self.modality,
            embedding=self.embedding,
            bbox=self.bbox,
            offset_in_segment=self.offset_in_segment,
            text=self.text,
            subtype=self.subtype,
            extras=data,
        )


@dataclass(frozen=True)
class GraphEntity:
    id: str
    type: str
    evidence_ids: Tuple[str, ...]
    label: Optional[str] = None
    name: Optional[str] = None


@dataclass(frozen=True)
class GraphPendingEquiv:
    id: str
    entity_id: str
    candidate_id: str
    evidence_id: Optional[str] = None
    confidence: Optional[float] = None


@dataclass(frozen=True)
class GraphEvent:
    """Immutable event node synthesized from evidence/segments.

    Two-layer event model:
    - L1 (detection): Aggregated from Evidence within a segment, no LLM required
    - L2 (semantic): Enhanced with LLM-generated descriptions

    Downstream mappers convert to `modules.memory.contracts.graph_models.Event`.
    """

    id: str
    summary: str
    segment_id: Optional[str] = None
    t_media_start: Optional[float] = None
    t_media_end: Optional[float] = None
    evidence_ids: Tuple[str, ...] = ()
    entity_ids: Tuple[str, ...] = ()
    place_id: Optional[str] = None
    importance: float = 0.5
    source: str = "detection"  # detection | llm | user

    def with_semantic(self, summary: str) -> "GraphEvent":
        """Return a copy with LLM-enhanced summary."""
        return GraphEvent(
            id=self.id,
            summary=summary,
            segment_id=self.segment_id,
            t_media_start=self.t_media_start,
            t_media_end=self.t_media_end,
            evidence_ids=self.evidence_ids,
            entity_ids=self.entity_ids,
            place_id=self.place_id,
            importance=self.importance,
            source="llm",
        )


@dataclass
class TaskDescriptor:
    video_path: str
    task_id: str
    routing: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Report:
    ok: bool
    stats: Dict[str, Any] = field(default_factory=dict)
    error: str | None = None

