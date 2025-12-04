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

