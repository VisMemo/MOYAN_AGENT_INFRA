from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from datetime import datetime, timezone
from pydantic import BaseModel, Field


class MemoryEntry(BaseModel):
    """Unified memory entry used across sources (m3/mem0/ctrl).

    - kind: episodic | semantic
    - modality: text | image | audio | structured
    - contents: primary textual form (ASR/summary/sentence). For non-text, a textual description.
    - vectors: optional precomputed vectors; if missing, application will embed.
    - metadata: clip_id/timestamp/entities/room/device/user/importance/ttl/pinned/stability/source/etc.
    """

    id: Optional[str] = None
    kind: Literal["episodic", "semantic"]
    modality: Literal["text", "image", "audio", "structured"]
    contents: List[str] = Field(default_factory=list)
    vectors: Optional[Dict[str, List[float]]] = None  # e.g. {"text": [...], "image": [...], "audio": [...]}
    metadata: Dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    """Graph relation between nodes in Neo4j.

    - rel_type examples: appears_in | said_by | located_in | equivalence | prefer | executed
    - weight: optional numeric weight for reinforce/weaken semantics.
    """

    src_id: str
    dst_id: str
    rel_type: str
    weight: Optional[float] = None


class SearchFilters(BaseModel):
    """Search filters used by MemoryPort.search()."""

    modality: Optional[List[str]] = None
    time_range: Optional[Dict[str, Any]] = None  # {"gte": ts, "lte": ts}
    clip_id: Optional[Any] = None
    entities: Optional[List[str]] = None
    rel_types: Optional[List[str]] = None
    importance_range: Optional[Dict[str, float]] = None
    stability_range: Optional[Dict[str, float]] = None
    ttl_range: Optional[Dict[str, Any]] = None
    memory_type: Optional[List[str]] = None  # ["episodic","semantic"]
    source: Optional[List[str]] = None  # ["m3","mem0","ctrl"]
    threshold: Optional[float] = None
    # New scoping filters
    user_id: Optional[List[str]] = None  # strong isolation principal (can be multiple)
    memory_domain: Optional[str] = None  # domain scoping: work/home/...
    run_id: Optional[str] = None         # session/task grouping
    user_match: Optional[Literal['any', 'all']] = 'any'  # how to match user_id list
    # Character scoping (P2): match entries annotated with a character id/name
    character_id: Optional[List[str]] = None


class Hit(BaseModel):
    id: str
    score: float
    entry: MemoryEntry


class SearchResult(BaseModel):
    hits: List[Hit]
    neighbors: Dict[str, Any] = Field(default_factory=dict)  # graph expansion summary
    hints: str = ""  # compact text for LLM context
    trace: Dict[str, Any] = Field(default_factory=dict)


class Version(BaseModel):
    value: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
