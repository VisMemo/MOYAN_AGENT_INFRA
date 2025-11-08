#!/usr/bin/env python3
"""
Probe current demo memory domain by running a battery of queries and printing
full, unfiltered results (vector hits + graph neighbors + trace).

Usage:
  python scripts/probe_memory_demo.py                # auto-pick latest snapshot scope
  python scripts/probe_memory_demo.py --list         # list available video snapshots and scopes
  python scripts/probe_memory_demo.py --video NAME   # use scope from a given video_name snapshot
  python scripts/probe_memory_demo.py --scope SCOPE  # explicitly provide vh::<sha8>

Notes:
  - Prints all fields (no masking), including MemoryEntry contents/metadata and neighbors.
  - Uses MemoryService.search(expand_graph=True) so graph expansion is included.
  - Queries cover episodic/semantic/time/person/object scenarios.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Any, Dict, List, Optional, Tuple


SNAP_BASE = os.path.join("demo", ".artifacts", "backend", "memorization", "snapshots")
IDX_PATH = os.path.join("demo", ".artifacts", "backend", "memorization", "index.json")


def _read_latest_scope() -> Tuple[Optional[str], Optional[str]]:
    """Return (scope, video_name) from the most recently modified snapshot."""
    if not os.path.isdir(SNAP_BASE):
        return None, None
    newest_path: Optional[str] = None
    newest_mtime = -1.0
    for fn in os.listdir(SNAP_BASE):
        if not fn.endswith(".json"):
            continue
        p = os.path.join(SNAP_BASE, fn)
        try:
            st = os.stat(p)
        except Exception:
            continue
        if st.st_mtime > newest_mtime:
            newest_mtime = st.st_mtime
            newest_path = p
    if not newest_path:
        return None, None
    try:
        with open(newest_path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        rctx = (data.get("routing_ctx") or {}) if isinstance(data, dict) else {}
        scope = rctx.get("memory_scope")
        vname = os.path.splitext(os.path.basename(newest_path))[0]
        return (scope, vname)
    except Exception:
        return None, None


def _list_snapshots() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not os.path.isdir(SNAP_BASE):
        return items
    by_name = {}
    try:
        if os.path.exists(IDX_PATH):
            with open(IDX_PATH, "r", encoding="utf-8") as f:
                idx = json.load(f) or {}
                by_name = (idx.get("by_name") or {}) if isinstance(idx, dict) else {}
    except Exception:
        by_name = {}
    for fn in os.listdir(SNAP_BASE):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(SNAP_BASE, fn)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            rctx = data.get("routing_ctx") or {}
            items.append({
                "video_name": os.path.splitext(fn)[0],
                "scope": rctx.get("memory_scope"),
                "job_id": (rctx.get("session_id") or rctx.get("run_id")),
                "nodes": len(data.get("nodes") or []),
                "edges": len(data.get("edges") or []),
            })
        except Exception:
            continue
    return items


def _scope_from_video(video_name: str) -> Optional[str]:
    p = os.path.join(SNAP_BASE, f"{video_name}.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        return (data.get("routing_ctx") or {}).get("memory_scope")
    except Exception:
        return None


async def _run_query(query: str, scope: str, *, topk: int = 12) -> Dict[str, Any]:
    from modules.memory.api.server import create_service  # lazy import
    from modules.memory.contracts.memory_models import SearchFilters

    svc = create_service()
    filters = SearchFilters(memory_scope=scope)
    res = await svc.search(query, topk=topk, filters=filters, expand_graph=True)

    # Convert Pydantic models to pure dict for full printing
    def _hit_to_dict(hit) -> Dict[str, Any]:
        try:
            entry = hit.entry
            ed = entry.model_dump(exclude_none=False)
            # Hide verbose vectors data - not useful for display
            if "vectors" in ed and isinstance(ed["vectors"], dict):
                ed["vectors"] = {k: f"<vector[{len(v)} dimensions]>" if isinstance(v, list) else v
                                for k, v in ed["vectors"].items()}
        except Exception:
            ed = {}
        return {
            "id": getattr(hit, "id", None),
            "score": getattr(hit, "score", None),
            "entry": ed,
        }

    hits = [ _hit_to_dict(h) for h in (res.hits or []) ]
    out: Dict[str, Any] = {
        "query": query,
        "hits_count": len(hits),
        "hits": hits,
        "neighbors": res.neighbors,
        "hints": res.hints,
        "trace": res.trace,
    }
    return out


async def main() -> None:
    ap = argparse.ArgumentParser(description="Probe demo memory (vector+graph)")
    ap.add_argument("--scope", help="memory_scope vh::<sha8>")
    ap.add_argument("--video", help="video name from snapshots")
    ap.add_argument("--list", action="store_true", help="list available snapshots")
    ap.add_argument("--topk", type=int, default=12, help="topK for vector recall")
    args = ap.parse_args()

    if args.list:
        items = _list_snapshots()
        print(json.dumps({"items": items}, ensure_ascii=False, indent=2))
        return

    scope = args.scope
    vname = None
    if not scope and args.video:
        scope = _scope_from_video(args.video)
        vname = args.video
    if not scope:
        scope, vname = _read_latest_scope()

    if not scope:
        raise SystemExit("No memory_scope found. Use --list or provide --scope.")

    print(f"Using scope={scope} video={vname}")

    queries = [
        "主要事件按时间顺序是什么？",
        "有人开始做饭后发生了什么？",
        "对话发生在什么时候？",
        "客厅里与电视相关的对象有哪些？",
        "男子说了什么？大约在什么时候？",
    ]

    for q in queries:
        print("\n============================================================")
        print(f"QUERY: {q}")
        print("============================================================\n")
        res = await _run_query(q, scope, topk=args.topk)
        # Full JSON (no filtering)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        # Simple neighbor stats
        try:
            nbrs = (res.get("neighbors") or {}).get("neighbors", {})
            seed_cnt = len(nbrs)
            edge_cnt = sum(len(v) for v in nbrs.values())
            print(f"\n[STATS] neighbors: seeds={seed_cnt}, edges={edge_cnt}")
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())

