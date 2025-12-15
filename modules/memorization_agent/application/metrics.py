from __future__ import annotations

"""
Lightweight metrics registry for Memorization Agent (Prometheus text format).

Usage:
- counters: inc(name, val=1, labels={})
- histograms: observe(name, val, labels={}, buckets=[...])
  default buckets for latency in ms.

Export via metrics_text().
"""

from typing import Dict, Tuple, List, Any
import threading


_lock = threading.Lock()
_counters: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = {}
_histograms: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], Dict[str, float]] = {}
_hist_buckets_default = [1, 5, 10, 20, 50, 100, 200, 500, 1000, 2000]


def _norm_labels(labels: Dict[str, str] | None) -> Tuple[Tuple[str, str], ...]:
    if not labels:
        return tuple()
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))


def inc(name: str, val: float = 1.0, labels: Dict[str, str] | None = None) -> None:
    key = (name, _norm_labels(labels))
    with _lock:
        _counters[key] = _counters.get(key, 0.0) + float(val)


def observe(name: str, val: float, labels: Dict[str, str] | None = None, buckets: List[float] | None = None) -> None:
    if buckets is None:
        buckets = _hist_buckets_default
    key = (name, _norm_labels(labels))
    with _lock:
        h = _histograms.get(key)
        if h is None:
            h = {f"le_{b}": 0.0 for b in buckets}
            h["sum"] = 0.0
            h["count"] = 0.0
            _histograms[key] = h
        # increment buckets
        for b in buckets:
            if val <= b:
                h[f"le_{b}"] += 1.0
        h["sum"] += float(val)
        h["count"] += 1.0


def metrics_text() -> str:
    lines: List[str] = []
    with _lock:
        # counters
        for (name, labels), val in sorted(_counters.items(), key=lambda x: x[0][0]):
            if labels:
                label_s = ",".join([f"{k}=\"{v}\"" for k, v in labels])
                lines.append(f"{name}{{{label_s}}} {int(val)}")
            else:
                lines.append(f"{name} {int(val)}")
        # histograms (export as cumulative buckets)
        for (name, labels), h in sorted(_histograms.items(), key=lambda x: x[0][0]):
            label_s = ",".join([f"{k}=\"{v}\"" for k, v in labels]) if labels else ""
            def _emit(suffix: str, value: Any):
                if label_s:
                    lines.append(f"{name}_{suffix}{{{label_s}}} {value}")
                else:
                    lines.append(f"{name}_{suffix} {value}")
            # buckets
            for k, v in sorted(((k, v) for k, v in h.items() if k.startswith("le_")), key=lambda kv: float(kv[0].split("_", 1)[1])):
                _emit(f"bucket{{le=\"{k.split('_',1)[1]}\"}}", int(v))
            _emit("sum", h.get("sum", 0.0))
            _emit("count", int(h.get("count", 0.0)))
    return "\n".join(lines) + "\n"


def counter_value(name: str, labels: Dict[str, str] | None = None) -> float:
    """Return current counter value for assertions/diagnostics."""
    key = (name, _norm_labels(labels))
    with _lock:
        return _counters.get(key, 0.0)


def reset_metrics() -> None:
    """Clear in-memory registry (test-only)."""
    with _lock:
        _counters.clear()
        _histograms.clear()


__all__ = ["inc", "observe", "metrics_text", "counter_value", "reset_metrics"]
