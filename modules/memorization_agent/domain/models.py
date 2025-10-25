from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Any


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

