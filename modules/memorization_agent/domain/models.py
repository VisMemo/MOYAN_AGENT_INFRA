from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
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
    # P0-2: VLM structured output fields
    event_type: Optional[str] = None  # e.g., "meeting", "call", "walk", "eat"
    action: Optional[str] = None  # e.g., "lock", "unlock", "use_phone", "talk"
    actor_id: Optional[str] = None  # Entity ID of the actor

    def with_semantic(self, summary: str, *, event_type: Optional[str] = None, action: Optional[str] = None, actor_id: Optional[str] = None) -> "GraphEvent":
        """Return a copy with LLM-enhanced summary and optional VLM attributes."""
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
            event_type=event_type or self.event_type,
            action=action or self.action,
            actor_id=actor_id or self.actor_id,
        )


@dataclass(frozen=True)
class GraphUtterance:
    id: str
    raw_text: str
    t_media_start: float
    t_media_end: float
    speaker_track_id: Optional[str] = None
    asr_model_version: Optional[str] = None
    lang: Optional[str] = None
    segment_id: Optional[str] = None


@dataclass(frozen=True)
class GraphPlace:
    id: str
    name: str
    geo_location: Optional[str] = None
    floor: Optional[str] = None
    area_type: Optional[str] = None


@dataclass(frozen=True)
class GraphTimeSlice:
    id: str
    kind: str
    t_abs_start: Optional[datetime] = None
    t_abs_end: Optional[datetime] = None
    t_media_start: Optional[float] = None
    t_media_end: Optional[float] = None
    granularity_level: Optional[int] = None
    parent_id: Optional[str] = None


@dataclass(frozen=True)
class GraphRegion:
    id: str
    name: Optional[str] = None
    polygon: Optional[str] = None
    room: Optional[str] = None
    region_type: Optional[str] = None
    parent_id: Optional[str] = None


@dataclass(frozen=True)
class GraphState:
    id: str
    subject_id: str
    property: str
    value: str
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None


@dataclass(frozen=True)
class GraphKnowledge:
    id: str
    schema_version: Optional[str] = None
    summary: Optional[str] = None
    buckets_meta: Optional[Dict[str, str]] = None
    data: Optional[Dict[str, object]] = None
    registry_status: Optional[str] = None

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

