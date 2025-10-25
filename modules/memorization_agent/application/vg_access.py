from __future__ import annotations

"""
Access helpers for VideoGraph-like objects to reduce coupling.

We expect a minimal interface:
- nodes: dict-like {id -> node} OR method iter_nodes() -> Iterable[(id, node)]
- edges: dict-like {(src, dst) -> weight} OR method iter_edges() -> Iterable[((src,dst), weight)]
- node has attributes: type, metadata (dict), embeddings (optional)

These helpers try common patterns and fall back gracefully.
"""

from typing import Any, Dict, Iterable, Tuple


def iter_nodes(vg: Any) -> Iterable[Tuple[int, Any]]:
    # priority: method iter_nodes
    try:
        it = getattr(vg, "iter_nodes", None)
        if callable(it):
            for nid, n in it():
                yield int(nid), n
            return
    except Exception:
        pass
    # fallback: dict-like vg.nodes
    try:
        for nid, n in (getattr(vg, "nodes", {}) or {}).items():
            yield int(nid), n
    except Exception:
        return


def iter_edges(vg: Any) -> Iterable[Tuple[Tuple[int, int], float]]:
    # priority: method iter_edges
    try:
        it = getattr(vg, "iter_edges", None)
        if callable(it):
            for k, w in it():
                (a, b) = k
                yield (int(a), int(b)), float(w or 1.0)
            return
    except Exception:
        pass
    # fallback: dict-like vg.edges
    try:
        for (a, b), w in (getattr(vg, "edges", {}) or {}).items():
            yield (int(a), int(b)), float(w or 1.0)
    except Exception:
        return

