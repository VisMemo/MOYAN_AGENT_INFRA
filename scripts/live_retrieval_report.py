from __future__ import annotations

"""
Live Retrieval and Graph Expansion Report

Purpose
- Query the live MemoryService (Qdrant + Neo4j) using the current memory domain
- Demonstrate: semantic-to-image retrieval, default graph expansion, and multimodal completeness
- Produce a Markdown report at project root: RETRIEVAL_REPORT.md

Usage
  python scripts/live_retrieval_report.py \
    --user performance_test_user \
    --domain system_validation \
    --topk 5 \
    --threshold 0.35 \
    --expand true \
    --queries 纸巾盒 茶几 冰箱 可乐 杯子 风扇 厨房 客厅 对话 讲话

Notes
- Requires Qdrant/Neo4j configured per modules/memory/config/memory.config.yaml
- If backends are unavailable, the report will state the reason and exit gracefully.
"""

import argparse
from typing import Any, Dict, List
from datetime import datetime
import os, sys

# Ensure repository root is on sys.path for `modules.*` imports
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _mk_filters(user: List[str] | None, domain: str | None) -> Dict[str, Any]:
    f: Dict[str, Any] = {}
    if user:
        f["user_id"] = [str(x) for x in user]
    if domain is not None:
        f["memory_domain"] = str(domain)
    return f


def _fmt_entry(e: Dict[str, Any]) -> str:
    md = e.get("metadata") or {}
    contents = e.get("contents") or []
    c0 = contents[0] if contents else ""
    src = md.get("source")
    ts = md.get("timestamp")
    clip = md.get("clip_id")
    kind = e.get("kind")
    mod = e.get("modality")
    return f"kind={kind} modality={mod} source={src} clip_id={clip} ts={ts} contents={c0!r}"


def _neighbors_summary(nbrs: List[Dict[str, Any]]) -> Dict[str, Any]:
    rels = sorted({str(n.get("rel")) for n in nbrs})
    hops = sorted({int(n.get("hop", 1)) for n in nbrs})
    return {"count": len(nbrs), "rels": rels, "hops": hops}


def _infer_scope_from_corpus(svc, *, limit: int = 500) -> tuple[list[str] | None, str | None]:
    """Best-effort: pick the most frequent user_id and memory_domain from a text corpus.

    Returns (user_ids, domain) or (None, None) on failure.
    """
    try:
        corpus = svc._run_sync(svc.vectors.fetch_text_corpus({}, limit=limit))  # type: ignore[attr-defined]
    except Exception:
        return None, None
    if not corpus:
        return None, None
    from collections import Counter
    dom_cnt: Counter[str] = Counter()
    usr_cnt: Counter[str] = Counter()
    for item in corpus:
        try:
            me = item.get("payload")
            if not me:
                continue
            md = getattr(me, "metadata", None) or {}
            dom = md.get("memory_domain")
            if dom is not None:
                dom_cnt[str(dom)] += 1
            u = md.get("user_id")
            if isinstance(u, list):
                for x in u:
                    usr_cnt[str(x)] += 1
            elif u is not None:
                usr_cnt[str(u)] += 1
        except Exception:
            continue
    dom_pick = dom_cnt.most_common(1)[0][0] if dom_cnt else None
    usr_pick = usr_cnt.most_common(1)[0][0] if usr_cnt else None
    return ([usr_pick] if usr_pick else None, dom_pick)


def generate_report(args: argparse.Namespace) -> str:
    from modules.memory.api.server import create_service
    from modules.memory.contracts.memory_models import SearchFilters
    # Try to resolve scope from Memorization Agent config (routing rules)
    def _resolve_scope_from_agent_config() -> tuple[list[str] | None, str | None]:
        try:
            from modules.memorization_agent.application.config import load_memorization_config, build_routing_ctx  # type: ignore
            cfg = load_memorization_config()
            # Use a common path hint that matches default routing rules in memorization.config.yaml
            hint = "/Users/zhaoxiang/Downloads/living_room_01.mp4"
            rctx = build_routing_ctx(cfg, hint)
            u = rctx.get("user_id")
            d = rctx.get("memory_domain")
            users = [str(x) for x in (u or [])] if isinstance(u, list) else ([str(u)] if u else None)
            return users, (str(d) if d is not None else None)
        except Exception:
            return None, None

    svc = create_service()
    # health
    try:
        h = svc._run_sync(svc.health_check())  # type: ignore[attr-defined]
    except Exception as e:  # pragma: no cover
        return f"# Live Retrieval Report\n\nBackend unavailable: {e}\n"

    lines: List[str] = []
    lines.append("# Live Retrieval and Graph Expansion Report")
    lines.append("")
    lines.append(f"Generated at: {datetime.utcnow().isoformat()}Z")
    lines.append("")
    lines.append("## Backend Health")
    lines.append(f"- Vectors: {h.get('vectors')}")
    lines.append(f"- Graph: {h.get('graph')}")
    lines.append("")
    # Hard defaults for current project scope; CLI args override, routing config best-effort confirmation
    default_users = ["performance_test_user"]
    default_domain = "system_validation"
    user_ids = args.user if args.user else default_users
    domain = args.domain if args.domain else default_domain
    # Best-effort: if CLI未指定且路由配置能解析，就覆盖默认；否则保持硬编码值
    if args.user is None or args.domain is None:
        u2, d2 = _resolve_scope_from_agent_config()
        if args.user is None and u2:
            user_ids = u2
        if args.domain is None and d2:
            domain = d2
    # If defaults still produce 0 later, we will try inference

    lines.append("## Query Settings")
    lines.append(f"- user_id: {user_ids}")
    lines.append(f"- memory_domain: {domain}")
    lines.append(f"- topk: {args.topk}")
    lines.append(f"- threshold: {args.threshold}")
    lines.append(f"- expand_graph: {args.expand}")
    lines.append("")

    filters = _mk_filters(user_ids, domain)

    for q in args.queries:
        body = {
            "query": q,
            "limit": int(args.topk),
            "expand_graph": bool(args.expand),
            "threshold": float(args.threshold) if args.threshold is not None else None,
            "filters": SearchFilters.model_validate(filters),
        }
        try:
            res = svc.search_memories(body)
        except Exception as e:  # pragma: no cover
            lines.append(f"\n## Query: {q}\n- Error: {e}\n")
            continue

        hits = res.get("results") or []
        neighbors = res.get("neighbors") or {}
        lines.append("\n---")
        lines.append(f"\n## Query: {q}")
        lines.append(f"- Returned: {len(hits)}")
        if not hits:
            # Fallback 1: lower threshold to 0
            try:
                body2 = dict(body)
                body2["threshold"] = 0.0
                res2 = svc.search_memories(body2)
                hits = res2.get("results") or []
                neighbors = res2.get("neighbors") or {}
                lines.append("- Fallback: threshold=0.0")
            except Exception:
                hits = []
            # Fallback 2: infer scope if still empty
            if not hits:
                infer_users, infer_dom = _infer_scope_from_corpus(svc)
                if infer_users or infer_dom:
                    try:
                        lines.append(f"- Fallback: inferred scope users={infer_users} domain={infer_dom}")
                        body3 = dict(body)
                        body3["filters"] = SearchFilters.model_validate(_mk_filters(infer_users or user_ids, infer_dom or domain))
                        body3["threshold"] = 0.0
                        res3 = svc.search_memories(body3)
                        hits = res3.get("results") or []
                        neighbors = res3.get("neighbors") or {}
                    except Exception:
                        hits = []
        if not hits:
            continue
        # List hits
        for idx, hobj in enumerate(hits, start=1):
            eid = hobj.get("id")
            sc = hobj.get("score")
            entry = hobj.get("entry") or {}
            try:
                if isinstance(sc, (int, float)):
                    score_str = f"{float(sc):.4f}"
                else:
                    score_str = str(sc)
            except Exception:
                score_str = str(sc)
            lines.append(f"\n### Hit {idx}: id={eid} score={score_str}")
            lines.append(f"- { _fmt_entry(entry) }")
            # neighbors (summary)
            nbrs = (neighbors.get("neighbors", {}) or {}).get(eid, [])
            summ = _neighbors_summary(nbrs)
            lines.append(f"- Graph expansion: count={summ['count']} rels={summ['rels']} hops={summ['hops']}")
            if nbrs:
                # fetch up to 3 neighbors' full entries for demonstration
                lines.append("- Neighbor details (up to 3):")
                for n in nbrs[:3]:
                    nid = n.get("to")
                    rel = n.get("rel")
                    w = n.get("weight")
                    hop = n.get("hop")
                    try:
                        full = svc._run_sync(svc.vectors.get(str(nid)))  # type: ignore[attr-defined]
                        if full is not None:
                            full_d = full.model_dump() if hasattr(full, "model_dump") else {}
                            lines.append(f"  - {nid} rel={rel} w={w} hop={hop} :: {_fmt_entry(full_d)}")
                        else:
                            lines.append(f"  - {nid} rel={rel} w={w} hop={hop} :: (not found in vectors)")
                    except Exception:
                        lines.append(f"  - {nid} rel={rel} w={w} hop={hop} :: (fetch error)")

    return "\n".join(lines) + "\n"


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description="Live retrieval + expansion report")
    ap.add_argument("--user", action="append", help="user_id (repeatable)")
    ap.add_argument("--domain", help="memory_domain")
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--threshold", type=float, default=0.35)
    ap.add_argument("--expand", type=lambda s: str(s).lower() in ("1","true","yes"), default=True)
    ap.add_argument("--queries", nargs="*", default=["纸巾盒","茶几","冰箱","可乐","杯子","风扇","厨房","客厅","对话","讲话"])
    args = ap.parse_args(argv)

    report = generate_report(args)
    # Write to root markdown
    import os
    out_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "RETRIEVAL_REPORT.md"))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
