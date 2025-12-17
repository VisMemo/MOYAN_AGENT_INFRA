"""Memory module public API.

Import only from this entry in other modules to keep internals swappable.
"""

# Public contracts
from modules.memory.contracts.memory_models import (
    MemoryEntry,
    Edge,
    SearchFilters,
    SearchResult,
    Version,
)
from modules.memory.contracts.graph_models import (
    GraphUpsertRequest,
    GraphEdge as GraphRel,
    MediaSegment as GraphMediaSegment,
    Evidence as GraphEvidence,
    UtteranceEvidence as GraphUtteranceEvidence,
    Entity as GraphEntity,
    SpatioTemporalRegion as GraphSpatioTemporalRegion,
    State as GraphState,
    Knowledge as GraphKnowledge,
    PendingEquiv as GraphPendingEquiv,
    Event as GraphEvent,
    Place as GraphPlace,
    TimeSlice as GraphTimeSlice,
)

# Primary service
from modules.memory.application.service import MemoryService
from modules.memory.application.graph_service import GraphService


def create_service(*args, **kwargs):
    """Lazy import to avoid importing FastAPI/Neo4j wiring at module import time."""
    from modules.memory.api.server import create_service as _create_service

    return _create_service(*args, **kwargs)

__all__ = [
    "MemoryEntry",
    "Edge",
    "SearchFilters",
    "SearchResult",
    "Version",
    "GraphUpsertRequest",
    "GraphRel",
    "GraphMediaSegment",
    "GraphEvidence",
    "GraphUtteranceEvidence",
    "GraphEntity",
    "GraphSpatioTemporalRegion",
    "GraphState",
    "GraphKnowledge",
    "GraphPendingEquiv",
    "GraphEvent",
    "GraphPlace",
    "GraphTimeSlice",
    "MemoryService",
    "GraphService",
    "create_service",
]
