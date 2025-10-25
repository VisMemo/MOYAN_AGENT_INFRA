from __future__ import annotations

"""
Diagnostics: vector recall sanity for label-vs-query alignment.

Usage in notebook:

    from Experiment.diagnostics.query_probe import run_query_probe
    run_query_probe(ctx,
                    queries=["couch","tv","remote","living room","sofa"],
                    topk=10,
                    scope='domain',
                    include_neighbors=True,
                    exclude_run_id=True)

This will print per-query vector hit counts, top scores and relation summaries.
"""

from typing import Any, Dict, Iterable, List, Optional, Tuple
import math

from modules.memory.api.server import create_service
from modules.memory.contracts.memory_models import SearchFilters


def _fmt_hits(hits: Iterable[Any], limit: int = 3) -> str:
    rows: List[str] = []
    for i, h in enumerate(list(hits)[: max(0, int(limit))]):
        try:
            text = (h.entry.contents[0] if getattr(h, "entry", None) and h.entry.contents else "").strip()
            rows.append(f"[{i+1}] {text[:80]} | score={h.score:.3f}")
        except Exception:
            rows.append(f"[{i+1}] <unprintable> | score={getattr(h,'score',0):.3f}")
    return "\n".join(rows)


def _fmt_neighbors(nbrs: Dict[str, Any], rid: str, limit: int = 6) -> str:
    try:
        arr = (nbrs or {}).get(rid) or []
        parts: List[str] = []
        for i, n in enumerate(arr[: max(0, int(limit))]):
            rel = n.get("rel")
            w = n.get("weight")
            hop = n.get("hop", 1)
            parts.append(f"({rel}, w={w}, hop={hop})")
        return ", ".join(parts)
    except Exception:
        return ""


def run_query_probe(
    ctx: Dict[str, Any],
    *,
    queries: Optional[List[str]] = None,
    topk: int = 10,
    scope: str = "domain",
    include_neighbors: bool = True,
    exclude_run_id: bool = True,
    modalities: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run a focused vector recall probe against current memory scope.

    - queries: defaults to ['couch','tv','remote','living room','sofa']
    - scope: 'session'|'domain'|'user'|'global' — recommended 'domain' for diagnostics
    - exclude_run_id: True to widen from current run to domain (matches previous notebook search behavior)
    - modalities: default None -> use service defaults; often ['text'] is fine here
    """
    service = create_service()
    if not queries:
        queries = ["couch", "tv", "remote", "living room", "sofa"]

    # build filters from ctx
    filters = {
        "user_id": ctx.get("user_id"),
        "memory_domain": ctx.get("memory_domain"),
    }
    if not exclude_run_id and ctx.get("run_id") is not None:
        filters["run_id"] = ctx.get("run_id")
    # default to text-only for diagnostics unless explicitly overridden
    if modalities is None:
        filters["modality"] = ["text"]
    else:
        filters["modality"] = list(modalities)
    f = SearchFilters.model_validate(filters)

    print(f"🧪 逐词检索对比 | scope={scope} | topk={topk} | filters={filters}")
    out: Dict[str, Any] = {"queries": [], "results": []}

    for q in queries:
        # Use service internal sync runner to avoid event-loop warnings
        res = service._run_sync(service.search(q, topk=topk, filters=f, expand_graph=include_neighbors, scope=scope))

        hits = list(getattr(res, "hits", []) or [])
        nbrs = getattr(res, "neighbors", {}) or {}
        top1 = hits[0].score if hits else 0.0
        print(f"\n🔎 {q} -> hits={len(hits)} | top1={top1:.3f}")
        if hits:
            print(_fmt_hits(hits, limit=5))
            if include_neighbors:
                rid = hits[0].id
                nb = _fmt_neighbors(nbrs.get("neighbors", {}), rid)
                if nb:
                    print(f"   ↳ neighbors: {nb}")
        out["queries"].append(q)
        out["results"].append({
            "query": q,
            "hits": [{"id": h.id, "score": h.score, "text": (h.entry.contents[0] if h.entry.contents else "")} for h in hits],
            "neighbors": nbrs,
            "trace": getattr(res, "trace", {}),
        })

    return out
