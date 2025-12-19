from __future__ import annotations

from typing import List, Dict, Any
from pydantic import BaseModel


class GraphNode(BaseModel):
    id: int
    type: str
    label: str
    degree: int | None = None
    clip_id: int | None = None
    timestamp: float | None = None


class GraphEdge(BaseModel):
    src: int
    dst: int
    rel: str = "link"
    weight: float | None = None


class GraphSnapshot(BaseModel):
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    summary: Dict[str, Any] = {}
    visualization: Dict[str, Any] = {}

