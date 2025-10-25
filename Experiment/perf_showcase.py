from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Tuple, Optional


def _safe_get(lst: list, idx: int, default=None):
    try:
        return lst[idx]
    except Exception:
        return default


def _run_coro(coro):
    try:
        import asyncio

        loop = asyncio.get_running_loop()
        try:
            import nest_asyncio  # type: ignore

            nest_asyncio.apply()
            return loop.run_until_complete(coro)
        except Exception:
            out = {}

            def _runner():
                out["res"] = asyncio.run(coro)

            import threading

            t = threading.Thread(target=_runner, daemon=True)
            t.start()
            t.join()
            return out.get("res")
    except RuntimeError:
        import asyncio

        return asyncio.run(coro)


def _fmt_ms(x: Optional[float]) -> str:
    if x is None:
        return "n/a"
    try:
        return f"{float(x):.0f}ms"
    except Exception:
        return "n/a"


def showcase_memory_performance(
    *,
    ctx: Dict[str, Any],
    memory_service: Any,
    monitor: Any | None = None,
    vg_stats: Dict[str, Any] | None = None,
    queries: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Generate an at‑a‑glance performance showcase image + JSON report.

    Returns (metrics, summary).
    Saves:
      - Experiment/.artifacts/visual/memory_performance_showcase.png
      - Experiment/.artifacts/visual/memory_performance_report.json
    """

    import numpy as np
    import json
    import matplotlib.pyplot as plt
    from matplotlib import rcParams, font_manager as fm

    # CJK font for clean Chinese display
    try:
        available = {f.name for f in fm.fontManager.ttflist}
        for name in (
            "PingFang SC",
            "Hiragino Sans GB",
            "Noto Sans CJK SC",
            "Source Han Sans SC",
            "SimHei",
            "Microsoft YaHei",
            "Arial Unicode MS",
            "DejaVu Sans",
        ):
            if name in available:
                rcParams["font.sans-serif"] = [name]
                rcParams["axes.unicode_minus"] = False
                break
    except Exception:
        pass

    filters = {
        "user_id": ctx.get("user_id"),
        "memory_domain": ctx.get("memory_domain"),
        "run_id": ctx.get("run_id"),
    }

    # Build queries
    if queries is None:
        queries = []
        if "QUERIES" in globals():
            try:
                queries = list(globals()["QUERIES"])  # type: ignore[index]
            except Exception:
                pass
        if not queries:
            # fallback examples
            queries = [
                "人物对话场景",
                "室内场景",
                "近景人脸",
                "远景全身",
                "动作/互动",
            ]

    per_q: List[Dict[str, Any]] = []
    for q in queries:
        t0 = time.perf_counter()
        try:
            res = _run_coro(
                memory_service.search(q, topk=10, filters=filters, expand_graph=True)
            )
            t1 = time.perf_counter()
            lat_ms = (t1 - t0) * 1000
            hits = getattr(res, "hits", []) or []
            # hits may be Pydantic models; extract fields robustly
            def _get(h, k, d=None):
                try:
                    return getattr(h, k)
                except Exception:
                    try:
                        return h.get(k, d)  # type: ignore[attr-defined]
                    except Exception:
                        return d

            top1 = float(_get(_safe_get(hits, 0), "score", 0.0) or 0.0)
            modalities = set()
            for h in hits:
                m = _get(h, "modality")
                if m:
                    modalities.add(str(m))
            per_q.append(
                {
                    "query": q,
                    "latency_ms": float(lat_ms),
                    "hits": int(len(hits)),
                    "top1": top1,
                    "modalities": sorted(list(modalities)),
                }
            )
        except Exception as e:
            per_q.append(
                {
                    "query": q,
                    "latency_ms": None,
                    "hits": 0,
                    "top1": 0.0,
                    "error": str(e),
                    "modalities": [],
                }
            )

    # Summary metrics
    lat = [x["latency_ms"] for x in per_q if x.get("latency_ms") is not None]
    lat_arr = np.array(lat, dtype=float) if lat else np.array([], dtype=float)
    avg_latency = float(lat_arr.mean()) if lat_arr.size else None
    p95_latency = float(np.percentile(lat_arr, 95)) if lat_arr.size else None
    avg_recall = float(np.mean([x["hits"] for x in per_q])) if per_q else 0.0
    avg_score = float(np.mean([x["top1"] for x in per_q])) if per_q else 0.0
    avg_multimodal = float(
        np.mean([len(set(x.get("modalities", []))) for x in per_q])
    )

    # Graph depth proxy
    avg_graph_depth = 1.0
    try:
        # If vg_stats provided, derive a simple proxy
        if vg_stats and vg_stats.get("edge_count") and vg_stats.get("node_count"):
            n = float(vg_stats["node_count"]) or 1.0
            e = float(vg_stats["edge_count"]) or 0.0
            # average degree / 2 ≈ a tiny depth proxy (bounded)
            avg_graph_depth = max(1.0, min(3.0, (e / n) ** 0.5))
    except Exception:
        avg_graph_depth = 1.0

    summary = {
        "avg_latency": avg_latency or 0.0,
        "p95_latency": p95_latency or 0.0,
        "avg_recall": avg_recall,
        "avg_score": avg_score,
        "avg_multimodal": avg_multimodal,
        "avg_graph_depth": avg_graph_depth,
    }

    # Figure (2x2): per-query Top-1, per-query latency, modalities count, text summary
    import math

    fig, axs = plt.subplots(2, 2, figsize=(16, 10))

    # Top-1 by query
    ax = axs[0, 0]
    ax.bar(range(len(per_q)), [x["top1"] for x in per_q], color="#4e79a7", alpha=0.9)
    ax.set_xticks(range(len(per_q)))
    ax.set_xticklabels([f"Q{i+1}" for i in range(len(per_q))])
    ax.set_title("各查询 Top-1 分数（越高越好）")
    ax.set_ylabel("Top-1 分数")
    ax.grid(alpha=0.3, axis="y")

    # Latency by query
    ax = axs[0, 1]
    ax.bar(range(len(per_q)), [x["latency_ms"] or 0.0 for x in per_q], color="#f28e2b", alpha=0.9)
    ax.set_xticks(range(len(per_q)))
    ax.set_xticklabels([f"Q{i+1}" for i in range(len(per_q))])
    ax.set_title("各查询延迟（毫秒，越低越好）")
    ax.set_ylabel("延迟 (ms)")
    ax.grid(alpha=0.3, axis="y")

    # Modalities count per query (bar)
    ax = axs[1, 0]
    ax.bar(range(len(per_q)), [len(set(x.get("modalities", []))) for x in per_q], color="#59a14f", alpha=0.9)
    ax.set_xticks(range(len(per_q)))
    ax.set_xticklabels([f"Q{i+1}" for i in range(len(per_q))])
    ax.set_title("多模态融合度（每查询命中涉及的模态种类数）")
    ax.set_ylabel("模态种类数")
    ax.grid(alpha=0.3, axis="y")

    # Text panel
    ax = axs[1, 1]
    ax.axis("off")
    txt = (
        f"平均延迟: {_fmt_ms(avg_latency)}  P95: {_fmt_ms(p95_latency)}\n"
        f"平均召回: {avg_recall:.1f} 条/查询  平均相关性: {avg_score:.3f}\n"
        f"多模态融合: {avg_multimodal:.1f} 种  图谱深度(估): {avg_graph_depth:.1f}\n"
        f"说明: 分数为最终重排分=向量(α)+BM25(β)+图谱(γ)+时间(δ)，越高越相关。"
    )
    ax.text(
        0.02,
        0.95,
        txt,
        transform=ax.transAxes,
        fontsize=12,
        va="top",
        family="sans-serif",
        bbox=dict(boxstyle="round", facecolor="lightyellow", alpha=0.85),
    )

    fig.suptitle("记忆体性能与优势展示", fontsize=18, fontweight="bold", y=0.98)
    fig.subplots_adjust(top=0.90, bottom=0.10, left=0.08, right=0.98, hspace=0.35, wspace=0.30)

    out_dir = "Experiment/.artifacts/visual"
    os.makedirs(out_dir, exist_ok=True)
    fig.savefig(os.path.join(out_dir, "memory_performance_showcase.png"), dpi=200, bbox_inches="tight")

    report = {
        "filters": filters,
        "queries": queries,
        "per_query": per_q,
        "summary": summary,
        "vg_stats": vg_stats or {},
    }
    with open(os.path.join(out_dir, "memory_performance_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    metrics = {"per_query": per_q, "report_path": os.path.join(out_dir, "memory_performance_report.json")}
    return metrics, summary
