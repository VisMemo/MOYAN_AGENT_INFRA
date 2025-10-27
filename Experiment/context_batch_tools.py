from __future__ import annotations

import json
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple


# ----------------------------
# Data containers (lightweight)
# ----------------------------

@dataclass
class QueryRunResult:
    key: str
    query: str
    context: Dict[str, Any]
    elapsed: float


# ----------------------------
# Collection and aggregation
# ----------------------------

async def collect_contexts_for_queries(
    queries_by_category: Dict[str, List[str]],
    build_context_func: Callable[..., Awaitable[Dict[str, Any]]],
    *,
    topk: int = 10,
    expand_graph: bool = True,
    scope: str = "global",
    show_details: bool = False,
) -> Dict[str, QueryRunResult]:
    """
    Run all queries across categories and collect context results.

    - Returns an ordered mapping key -> QueryRunResult
      where key is like "人物#1: 三位女性坐在沙发上" to keep context traceable.
    """

    results: Dict[str, QueryRunResult] = OrderedDict()

    for category, queries in queries_by_category.items():
        for i, query in enumerate(queries, start=1):
            key = f"{category}#{i}: {query}"
            t0 = time.time()
            ctx = await build_context_func(
                query=query,
                topk=topk,
                expand_graph=expand_graph,
                scope=scope,
                show_details=show_details,
            )
            elapsed = time.time() - t0
            results[key] = QueryRunResult(key=key, query=query, context=ctx, elapsed=elapsed)

    return results


def _dedupe_entries(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate memory entries by id when available; fall back to content hash.

    Keeps first occurrence order for stability.
    """
    seen_ids: set = set()
    seen_fallback: set = set()
    deduped: List[Dict[str, Any]] = []
    for e in entries:
        eid = e.get("id")
        if eid:
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
            deduped.append(e)
        else:
            key = (e.get("kind"), e.get("modality"), e.get("content"))
            if key in seen_fallback:
                continue
            seen_fallback.add(key)
            deduped.append(e)
    return deduped


def _merge_neighbors_graph(graphs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge neighbors dicts. Values can be list/dict; we try to union lists by repr.
    The structure is not strictly typed, so we do a best-effort union.
    """
    merged: Dict[str, Any] = {}
    for g in graphs:
        if not isinstance(g, dict):
            continue
        for node, relations in g.items():
            if node not in merged:
                merged[node] = relations
                continue
            # merge
            existing = merged[node]
            if isinstance(existing, list) and isinstance(relations, list):
                seen = {repr(x) for x in existing}
                for r in relations:
                    if repr(r) not in seen:
                        existing.append(r)
                        seen.add(repr(r))
            elif isinstance(existing, dict) and isinstance(relations, dict):
                # shallow update (last wins)
                existing.update(relations)
            else:
                # keep existing; we won't coerce types
                pass
    return merged


def aggregate_contexts(contexts_by_key: Dict[str, QueryRunResult]) -> Dict[str, Any]:
    """Aggregate multiple per-query contexts into a single combined context structure."""
    combined_entries: List[Dict[str, Any]] = []
    graphs: List[Dict[str, Any]] = []
    insights: List[Dict[str, Any]] = []
    timestamps: List[float] = []

    per_query_briefs: Dict[str, Dict[str, Any]] = {}

    for key, run in contexts_by_key.items():
        ctx = run.context or {}
        per_query_briefs[key] = {
            "query": run.query,
            "hits": ctx.get("total_hits", 0),
            "elapsed": round(run.elapsed, 3),
        }

        for e in ctx.get("memory_entries", []) or []:
            combined_entries.append(e)
            ts = e.get("timestamp")
            if isinstance(ts, (int, float)):
                timestamps.append(ts)

        rel = (ctx.get("relationships") or {}).get("neighbors")
        if isinstance(rel, dict):
            graphs.append(rel)

        insights.extend(ctx.get("insights", []) or [])

    combined_entries = _dedupe_entries(combined_entries)
    merged_graph = _merge_neighbors_graph(graphs)

    kinds = defaultdict(int)
    modalities = defaultdict(int)
    for e in combined_entries:
        kinds[e.get("kind")] += 1
        modalities[e.get("modality")] += 1

    agg = {
        "total_queries": len(contexts_by_key),
        "per_query": per_query_briefs,
        "total_entries": len(combined_entries),
        "kinds": dict(kinds),
        "modalities": dict(modalities),
        "time_range": None,
        "relationships": {
            "neighbors": merged_graph,
        },
        "entries": combined_entries,
        "insights": insights,
    }

    if timestamps:
        tmin, tmax = min(timestamps), max(timestamps)
        agg["time_range"] = {
            "min": float(tmin),
            "max": float(tmax),
            "span": float(tmax - tmin),
        }

    return agg


# ----------------------------
# Coverage evaluation (Chinese video spec)
# ----------------------------

DEFAULT_SPEC = {
    "persons": [
        "三位女性", "女性", "女孩", "女生",
        "Bob", "博布",  # 包含可能的英文/中文写法
        "黑色手套", "手套", "操作者", "拍摄者",
    ],
    "objects": [
        "电视", "TCL", "遥控器",
        "奶茶", "咖啡", "饮料", "可乐", "玻璃杯", "纸杯",
        "爆米花", "零食",
        "扑克牌",
        "手机", "平板", "支架",
        "抱枕",
        "垃圾桶",
        "空调", "窗帘",
        "冰箱", "微波炉", "洗衣机",
        "电热水壶", "洗洁精", "筷子",
    ],
    "interactions": [
        "操作遥控", "调低音量", "调高音量", "切换节目", "看电视", "选片",
        "递饮料", "拿杯子", "分享零食",
        "玩牌", "拿扑克牌",
        "拉窗帘", "调高空调温度", "调低空调温度",
        "搅拌", "使用筷子搅拌",
        "清洗", "清洁",
        "从冰箱拿可乐", "准备奶茶",
    ],
}


def _text_fields(entry: Dict[str, Any]) -> List[str]:
    texts: List[str] = []
    if c := entry.get("content"):
        texts.append(str(c))
    for c in entry.get("all_contents", []) or []:
        if c:
            texts.append(str(c))
    # metadata values (only simple str values)
    md = entry.get("full_metadata") or {}
    for v in md.values():
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, list):
            texts.extend([str(x) for x in v if isinstance(x, (str, int, float))])
    # entities field if provided
    if entry.get("entities"):
        ent = entry["entities"]
        if isinstance(ent, list):
            texts.extend([str(x) for x in ent])
        else:
            texts.append(str(ent))
    return texts


def evaluate_spatiotemporal_coverage(
    aggregated: Dict[str, Any],
    spec: Optional[Dict[str, List[str]]] = None,
    *,
    min_episodic: int = 3,
    min_relations_ratio: float = 0.1,
    min_time_span: float = 1.0,
) -> Dict[str, Any]:
    """
    Evaluate if the combined context sufficiently covers the expected persons/objects/interactions
    and basic spatiotemporal signals.
    """
    spec = spec or DEFAULT_SPEC

    entries = aggregated.get("entries", [])
    kinds = aggregated.get("kinds", {})
    neighbors = (aggregated.get("relationships") or {}).get("neighbors", {})
    time_range = aggregated.get("time_range") or {"span": 0.0}

    # Build a searchable text bag for each entry
    bag: List[str] = []
    for e in entries:
        bag.extend(_text_fields(e))

    def coverage_for(tokens: List[str]) -> Dict[str, Any]:
        found: Dict[str, int] = {}
        for t in tokens:
            count = sum(1 for s in bag if t in str(s))
            if count > 0:
                found[t] = count
        return {
            "total": len(tokens),
            "covered": len(found),
            "coverage": round((len(found) / max(1, len(tokens))) * 100, 1),
            "found": found,
        }

    persons_cov = coverage_for(spec.get("persons", []))
    objects_cov = coverage_for(spec.get("objects", []))
    actions_cov = coverage_for(spec.get("interactions", []))

    # Spatiotemporal heuristics
    episodic_count = kinds.get("episodic", 0)
    relations_count = sum(len(v) if isinstance(v, list) else 1 for v in neighbors.values()) if neighbors else 0
    nodes_count = len(neighbors) if neighbors else 0
    rel_ratio = (relations_count / max(1, nodes_count)) if nodes_count else 0.0

    spatiotemporal_ok = (
        episodic_count >= min_episodic and
        rel_ratio >= min_relations_ratio and
        float(time_range.get("span", 0.0)) >= min_time_span
    )

    overall_ok = (
        persons_cov["coverage"] >= 40.0 and
        objects_cov["coverage"] >= 40.0 and
        actions_cov["coverage"] >= 35.0 and
        spatiotemporal_ok
    )

    return {
        "persons": persons_cov,
        "objects": objects_cov,
        "interactions": actions_cov,
        "episodic_count": episodic_count,
        "relations_nodes": nodes_count,
        "relations_to_node_ratio": round(rel_ratio, 3),
        "time_span": float(time_range.get("span", 0.0)),
        "spatiotemporal_ok": spatiotemporal_ok,
        "overall_ok": overall_ok,
    }


def print_aggregate_report(
    aggregated: Dict[str, Any],
    evaluation: Dict[str, Any],
    *,
    max_preview: int = 5,
) -> None:
    """Pretty-print a one-cell report for notebook output."""
    print("\n" + "=" * 80)
    print("📦 批量查询汇总报告")
    print("=" * 80)
    print(f"🔢 查询总数: {aggregated.get('total_queries', 0)}")
    print(f"📚 聚合记忆条目: {aggregated.get('total_entries', 0)}")
    if aggregated.get("time_range"):
        tr = aggregated["time_range"]
        print(f"⏱️  时间跨度: {tr['min']:.2f} - {tr['max']:.2f} (span={tr['span']:.2f})")
    kinds = aggregated.get("kinds", {})
    print(f"🏷️  记忆类型: {kinds}")
    print(f"🎞️  模态分布: {aggregated.get('modalities', {})}")

    print("\n📂 按查询摘要:")
    for key, brief in list(aggregated.get("per_query", {}).items())[:15]:
        print(f"   - {key} => {brief['hits']} hits / {brief['elapsed']:.3f}s")
    if len(aggregated.get("per_query", {})) > 15:
        print(f"   ... 还有 {len(aggregated['per_query']) - 15} 条")

    # Evaluation
    print("\n" + "-" * 80)
    print("🧪 覆盖度评估")
    print("-" * 80)
    print(f"👥 人物覆盖: {evaluation['persons']['coverage']}% ({evaluation['persons']['covered']}/{evaluation['persons']['total']})")
    print(f"🧰 物品覆盖: {evaluation['objects']['coverage']}% ({evaluation['objects']['covered']}/{evaluation['objects']['total']})")
    print(f"🎬 交互覆盖: {evaluation['interactions']['coverage']}% ({evaluation['interactions']['covered']}/{evaluation['interactions']['total']})")
    print(f"⏳ 时空指标: episodic={evaluation['episodic_count']}, rel_ratio={evaluation['relations_to_node_ratio']}, span={evaluation['time_span']:.2f}")
    print(f"✅ 是否足够体现视频时空细节: {'是' if evaluation['overall_ok'] else '否'}")

    # Preview entries
    print("\n📄 样例记忆片段预览:")
    for e in aggregated.get("entries", [])[:max_preview]:
        content = (e.get("content") or "")
        preview = content[:200] + ("..." if len(content) > 200 else "")
        print(f"   - [{e.get('kind')}/{e.get('modality')}] score={e.get('score','?')} => {preview}")


def export_aggregated_json(
    aggregated: Dict[str, Any],
    evaluation: Dict[str, Any],
    path: str = "combined_memory_context.json",
) -> str:
    data = {
        "aggregated": aggregated,
        "evaluation": evaluation,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


# ----------------------------
# Minimal self-check (no runtime exec here)
# ----------------------------

__all__ = [
    "QueryRunResult",
    "collect_contexts_for_queries",
    "aggregate_contexts",
    "evaluate_spatiotemporal_coverage",
    "print_aggregate_report",
    "export_aggregated_json",
    "DEFAULT_SPEC",
]

