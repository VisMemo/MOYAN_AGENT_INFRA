from __future__ import annotations

"""Lightweight in-process metrics registry for tests and development.

No external dependencies; provides counters and histograms with simple labels.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple
import time


Label = Tuple[str, ...]


@dataclass
class _Metrics:
    requests: Dict[Label, int] = field(default_factory=dict)
    errors: Dict[Label, int] = field(default_factory=dict)
    latency_sec: Dict[Label, List[float]] = field(default_factory=dict)

    def reset(self) -> None:
        self.requests.clear()
        self.errors.clear()
        self.latency_sec.clear()

    def inc_request(self, mode: str, route: str, status: str) -> None:
        key = (mode, route, status)
        self.requests[key] = self.requests.get(key, 0) + 1

    def inc_error(self, mode: str, error_type: str) -> None:
        key = (mode, error_type)
        self.errors[key] = self.errors.get(key, 0) + 1

    def observe_latency(self, mode: str, status: str, seconds: float) -> None:
        key = (mode, status)
        self.latency_sec.setdefault(key, []).append(seconds)


_REGISTRY = _Metrics()


def get_metrics() -> _Metrics:
    return _REGISTRY

