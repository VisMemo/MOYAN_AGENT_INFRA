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

# Primary service
from modules.memory.application.service import MemoryService

# Service factory (configured with YAML/env)
from modules.memory.api.server import create_service

__all__ = [
    "MemoryEntry",
    "Edge",
    "SearchFilters",
    "SearchResult",
    "Version",
    "MemoryService",
    "create_service",
]
