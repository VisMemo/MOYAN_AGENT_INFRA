"""Context-related metrics lightweight registry.

No external deps; intended for unit-test visibility and simple counters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Tuple, Optional, FrozenSet


CONTEXT_COMPACTIONS_TOTAL = "context_compactions_total"
RETRIEVAL_CARD_BYTES = "retrieval_card_bytes"
TAIL_HISTORY_N_EFFECTIVE = "tail_history_n_effective"


def _labels_key(labels: Optional[Dict[str, Any]]) -> FrozenSet[Tuple[str, Any]]:
    if not labels:
        return frozenset()
    return frozenset(sorted(labels.items()))


@dataclass
class _Metrics:
    counters: Dict[Tuple[str, FrozenSet[Tuple[str, Any]]], int] = field(default_factory=dict)
    gauges: Dict[Tuple[str, FrozenSet[Tuple[str, Any]]], float] = field(default_factory=dict)
    hist: Dict[Tuple[str, FrozenSet[Tuple[str, Any]]], Dict[str, float]] = field(default_factory=dict)

    def inc(self, name: str, value: int = 1, labels: Optional[Dict[str, Any]] = None) -> None:
        key = (name, _labels_key(labels))
        self.counters[key] = self.counters.get(key, 0) + int(value)

    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        key = (name, _labels_key(labels))
        self.gauges[key] = float(value)

    def observe(self, name: str, value: float, labels: Optional[Dict[str, Any]] = None) -> None:
        key = (name, _labels_key(labels))
        agg = self.hist.setdefault(key, {"count": 0.0, "sum": 0.0})
        agg["count"] += 1.0
        agg["sum"] += float(value)

    def get_counter(self, name: str, labels: Optional[Dict[str, Any]] = None) -> int:
        return self.counters.get((name, _labels_key(labels)), 0)

    def get_gauge(self, name: str, labels: Optional[Dict[str, Any]] = None) -> Optional[float]:
        return self.gauges.get((name, _labels_key(labels)))

    def get_hist(self, name: str, labels: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
        return self.hist.get((name, _labels_key(labels)), {"count": 0.0, "sum": 0.0})

    def reset(self) -> None:
        self.counters.clear()
        self.gauges.clear()
        self.hist.clear()

    def snapshot(self) -> Dict[str, Any]:
        return {
            "counters": {f"{k[0]}|{dict(k[1])}": v for k, v in self.counters.items()},
            "gauges": {f"{k[0]}|{dict(k[1])}": v for k, v in self.gauges.items()},
            "hist": {f"{k[0]}|{dict(k[1])}": v for k, v in self.hist.items()},
        }


_global: Optional[_Metrics] = None


def get_metrics() -> _Metrics:
    global _global
    if _global is None:
        _global = _Metrics()
    return _global


def reset_metrics() -> None:
    m = get_metrics()
    m.reset()

