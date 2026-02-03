from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class SemanticBaseRequest(BaseModel):
    user_tokens: Optional[List[str]] = None
    memory_domain: Optional[str] = None
    complex_search: bool = False


class ExplainRequest(SemanticBaseRequest):
    event_id: Optional[str] = None
    event_text: Optional[str] = None
    max_evidence: int = Field(default=5, ge=0, le=50)
    include_knowledge: bool = True


class TopicTimelineRequest(SemanticBaseRequest):
    topic: Optional[str] = None
    event_id: Optional[str] = None
    event_text: Optional[str] = None
    limit: int = Field(default=20, ge=1, le=200)


class RelationsRequest(SemanticBaseRequest):
    entity_id: Optional[str] = None
    entity_text: Optional[str] = None
    other_entity_id: Optional[str] = None
    other_entity_text: Optional[str] = None
    max_hops: int = Field(default=2, ge=0, le=4)
    neighbor_cap_per_seed: int = Field(default=10, ge=1, le=200)
    rel_whitelist: Optional[List[str]] = None


class QuotesRequest(SemanticBaseRequest):
    entity_id: Optional[str] = None
    entity_text: Optional[str] = None
    limit: int = Field(default=10, ge=1, le=200)


class EntityProfileRequest(SemanticBaseRequest):
    entity: Optional[str] = None
    entity_text: Optional[str] = None
    entity_id: Optional[str] = None
    entity_type: Optional[str] = None
    limit_events: int = Field(default=20, ge=1, le=200)


class TimeSinceRequest(SemanticBaseRequest):
    topic: Optional[str] = None
    event_id: Optional[str] = None
    event_text: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=200)
