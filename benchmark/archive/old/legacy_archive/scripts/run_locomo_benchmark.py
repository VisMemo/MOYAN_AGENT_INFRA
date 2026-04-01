#!/usr/bin/env python3
"""
LoCoMo Benchmark Runner - 测试 MOYAN 在 LoCoMo 数据集上的表现

使用已导入的数据通过 HTTP API 进行测试。

用法:
-----
cd benchmark && unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY && \
uv run python scripts/run_locomo_benchmark.py \
    --base-url http://localhost:8000 \
    --user-id locomo \
    --memory-domain benchmark \
    --topk 10 \
    --limit 100 \
    --llm-judge
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

# 禁用代理
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"


@dataclass
class QueryResult:
    query_id: str
    query_text: str
    ground_truth: str
    task: str
    retrieved_texts: list[str] = field(default_factory=list)
    retrieved_scores: list[float] = field(default_factory=list)
    hit_evidence: bool = False
    latency_ms: float = 0.0
    # J-Score 维度
    factuality: float = 0.0
    completeness: float = 0.0
    temporality: float = 0.0
    reasoning: float = 0.0
    composite: float = 0.0
    llm_reasoning: str = ""


def load_queries(queries_path: Path) -> list[dict[str, Any]]:
    """加载JSONL格式的查询数据"""
    queries = []
    with open(queries_path) as f:
        for line in f:
            if line.strip():
                queries.append(json.loads(line))
    return queries


def search_moyan(
    client: httpx.Client,
    base_url: str,
    query: str,
    user_id: str,
    memory_domain: str,
    topk: int = 10,
) -> tuple[list[dict[str, Any]], float]:
    """调用 MOYAN 搜索 API"""
    start = time.time()
    
    payload = {
        "query": query,
        "user_id": user_id,
        "memory_domain": memory_domain,
        "topk": topk,
    }
    
    resp = client.post(f"{base_url}/search", json=payload)
    latency_ms = (time.time() - start) * 1000
    
    if resp.status_code != 200:
        return [], latency_ms
    
    data = resp.json()
    hits = data.get("hits", data.get("results", []))
    
    return hits, latency_ms


def check_evidence_hit(
    hits: list[dict[str, Any]],
    evidence_ids: list[str],
) -> bool:
    """检查检索结果是否命中证据
    
    优先检查 original_event_id，如果不存在则回退到 event_id
    """
    if not evidence_ids:
        return False
    
    for hit in hits:
        entry = hit.get("entry", hit)
        metadata = entry.get("metadata", {})
        # 优先使用 original_event_id，回退到 event_id
        original_id = metadata.get("original_event_id") or metadata.get("event_id", "")
        
        if original_id in evidence_ids:
            return True
    
    return False


def score_with_gemini(
    query: str,
    ground_truth: str,
    retrieved_texts: list[str],
    task_type: str,
    api_key: str,
) -> dict[str, Any]:
    """使用 Gemini 作为 LLM Judge 进行 J-Score 评分"""
    import google.generativeai as genai
    
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel("gemini-2.5-flash-lite")
    
    context = "\n\n".join([f"[{i+1}] {t[:500]}" for i, t in enumerate(retrieved_texts[:5])])
    
    prompt = f"""You are an expert evaluator for a memory retrieval system.

Given a question, the ground truth answer, and retrieved memory contexts, score the retrieval quality on four dimensions (0-100 each).

**Task Type**: {task_type}
**Question**: {query}
**Ground Truth Answer**: {ground_truth}

**Retrieved Memory Contexts**:
{context if context else "(No results retrieved)"}

**Scoring Criteria**:

1. **Factuality** (0-100): Are the retrieved memories factually correct and consistent with the ground truth?
   - 100: Perfect factual alignment
   - 0: Completely contradictory or irrelevant facts

2. **Completeness** (0-100): Do the retrieved memories cover all key information needed to answer?
   - 100: All necessary information present
   - 0: Critical information missing

3. **Temporality** (0-100): Are temporal aspects (time, sequence, duration) correctly captured?
   - 100: Perfect temporal accuracy
   - 0: Temporal information wrong or missing

4. **Reasoning** (0-100): Do the retrieved memories support correct logical reasoning?
   - 100: Clear logical chain to answer
   - 0: No logical connection

Please respond in JSON format only:
{{"factuality": <0-100>, "completeness": <0-100>, "temporality": <0-100>, "reasoning": <0-100>, "brief_reasoning": "<one sentence explanation>"}}
"""
    
    try:
        response = model.generate_content(prompt)
        text = response.text.strip()
        
        # 提取 JSON
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        
        result = json.loads(text)
        
        # 计算综合分 (加权平均)
        result["composite"] = (
            result.get("factuality", 0) * 0.35 +
            result.get("completeness", 0) * 0.25 +
            result.get("temporality", 0) * 0.25 +
            result.get("reasoning", 0) * 0.15
        )
        
        return result
    
    except Exception as e:
        return {
            "factuality": 0,
            "completeness": 0,
            "temporality": 0,
            "reasoning": 0,
            "composite": 0,
            "brief_reasoning": f"LLM scoring failed: {str(e)}",
        }


def run_benchmark(
    queries_path: Path,
    base_url: str,
    user_id: str,
    memory_domain: str,
    topk: int = 10,
    limit: int | None = None,
    use_llm_judge: bool = False,
    gemini_api_key: str | None = None,
    rate_limit_delay: float = 0.5,
) -> dict[str, Any]:
    """运行 benchmark"""
    
    queries = load_queries(queries_path)
    
    if limit:
        queries = queries[:limit]
    
    print(f"\n🚀 LoCoMo Benchmark Runner")
    print(f"   Base URL: {base_url}")
    print(f"   User ID: {user_id}")
    print(f"   Memory Domain: {memory_domain}")
    print(f"   Queries: {len(queries)}")
    print(f"   TopK: {topk}")
    print(f"   LLM Judge: {'Enabled' if use_llm_judge else 'Disabled'}")
    print("-" * 60)
    
    client = httpx.Client(timeout=30.0)
    results: list[QueryResult] = []
    
    # 按任务类型分组统计
    task_stats: dict[str, dict[str, Any]] = {}
    
    start_time = time.time()
    
    for idx, q in enumerate(queries):
        query_id = q.get("query_id", f"q_{idx}")
        query_text = q.get("text", "")
        ground_truth = str(q.get("ground_truth", ""))
        task = q.get("task", "unknown")
        evidence_ids = q.get("evidence_ids", [])
        
        # 搜索
        hits, latency_ms = search_moyan(
            client, base_url, query_text, user_id, memory_domain, topk
        )
        
        # 提取检索文本
        retrieved_texts = []
        retrieved_scores = []
        for hit in hits:
            entry = hit.get("entry", hit)
            contents = entry.get("contents", "")
            if isinstance(contents, list):
                contents = " ".join(contents)
            retrieved_texts.append(contents)
            retrieved_scores.append(hit.get("score", 0.0))
        
        # 检查证据命中
        hit_evidence = check_evidence_hit(hits, evidence_ids)
        
        # LLM Judge 评分
        scores = {}
        if use_llm_judge and gemini_api_key:
            scores = score_with_gemini(
                query_text, ground_truth, retrieved_texts, task, gemini_api_key
            )
            time.sleep(rate_limit_delay)  # Rate limit
        
        result = QueryResult(
            query_id=query_id,
            query_text=query_text,
            ground_truth=ground_truth,
            task=task,
            retrieved_texts=retrieved_texts,
            retrieved_scores=retrieved_scores,
            hit_evidence=hit_evidence,
            latency_ms=latency_ms,
            factuality=scores.get("factuality", 0),
            completeness=scores.get("completeness", 0),
            temporality=scores.get("temporality", 0),
            reasoning=scores.get("reasoning", 0),
            composite=scores.get("composite", 0),
            llm_reasoning=scores.get("brief_reasoning", ""),
        )
        results.append(result)
        
        # 更新任务统计
        if task not in task_stats:
            task_stats[task] = {
                "total": 0, "hits": 0, "latencies": [],
                "factuality": [], "completeness": [], "temporality": [], "reasoning": [], "composite": []
            }
        task_stats[task]["total"] += 1
        if hit_evidence:
            task_stats[task]["hits"] += 1
        task_stats[task]["latencies"].append(latency_ms)
        if use_llm_judge:
            for dim in ["factuality", "completeness", "temporality", "reasoning", "composite"]:
                task_stats[task][dim].append(scores.get(dim, 0))
        
        # 进度
        progress = (idx + 1) / len(queries) * 100
        hit_rate = sum(1 for r in results if r.hit_evidence) / len(results) * 100
        avg_latency = sum(r.latency_ms for r in results) / len(results)
        avg_composite = sum(r.composite for r in results) / len(results) if use_llm_judge else 0
        
        status = f"[{idx+1}/{len(queries)}] {progress:5.1f}% | Hit: {hit_rate:5.1f}% | Lat: {avg_latency:.0f}ms"
        if use_llm_judge:
            status += f" | J-Score: {avg_composite:.1f}"
        print(f"\r   {status}", end="", flush=True)
    
    elapsed = time.time() - start_time
    client.close()
    
    # 汇总结果
    total = len(results)
    total_hits = sum(1 for r in results if r.hit_evidence)
    avg_latency = sum(r.latency_ms for r in results) / total if total > 0 else 0
    
    # 计算各维度平均分
    dim_avgs = {}
    if use_llm_judge:
        for dim in ["factuality", "completeness", "temporality", "reasoning", "composite"]:
            dim_avgs[dim] = sum(getattr(r, dim) for r in results) / total if total > 0 else 0
    
    print(f"\n\n{'=' * 70}")
    print(f"📊 LoCoMo Benchmark Results")
    print(f"{'=' * 70}")
    print(f"   Total Queries: {total}")
    print(f"   Evidence Hit Rate: {total_hits}/{total} ({total_hits/total*100:.1f}%)")
    print(f"   Avg Latency: {avg_latency:.1f}ms")
    
    if use_llm_judge:
        print(f"\n📈 J-Score (LLM Judge):")
        print(f"   Factuality:   {dim_avgs.get('factuality', 0):.1f}")
        print(f"   Completeness: {dim_avgs.get('completeness', 0):.1f}")
        print(f"   Temporality:  {dim_avgs.get('temporality', 0):.1f}")
        print(f"   Reasoning:    {dim_avgs.get('reasoning', 0):.1f}")
        print(f"   ─────────────────────")
        print(f"   Composite:    {dim_avgs.get('composite', 0):.1f}")
    
    print(f"\n📊 By Task Type:")
    for task in sorted(task_stats.keys()):
        stats = task_stats[task]
        hit_rate = stats["hits"] / stats["total"] * 100 if stats["total"] > 0 else 0
        avg_lat = sum(stats["latencies"]) / len(stats["latencies"]) if stats["latencies"] else 0
        
        line = f"   {task}: {stats['hits']}/{stats['total']} ({hit_rate:.1f}%), Lat: {avg_lat:.0f}ms"
        if use_llm_judge and stats["composite"]:
            avg_comp = sum(stats["composite"]) / len(stats["composite"])
            avg_temp = sum(stats["temporality"]) / len(stats["temporality"])
            line += f", J-Score: {avg_comp:.1f}, Temporal: {avg_temp:.1f}"
        print(line)
    
    print(f"\n⏱  Total Time: {elapsed:.1f}s")
    
    # 构建报告
    report = {
        "timestamp": datetime.now().isoformat(),
        "dataset": "LoCoMo",
        "config": {
            "base_url": base_url,
            "user_id": user_id,
            "memory_domain": memory_domain,
            "topk": topk,
            "total_queries": total,
            "llm_judge": use_llm_judge,
        },
        "summary": {
            "evidence_hit_rate": total_hits / total * 100 if total > 0 else 0,
            "avg_latency_ms": avg_latency,
            "total_elapsed_seconds": elapsed,
        },
        "by_task": {},
    }
    
    if use_llm_judge:
        report["summary"]["j_score"] = dim_avgs
    
    for task, stats in task_stats.items():
        report["by_task"][task] = {
            "total": stats["total"],
            "hits": stats["hits"],
            "hit_rate": stats["hits"] / stats["total"] * 100 if stats["total"] > 0 else 0,
            "avg_latency_ms": sum(stats["latencies"]) / len(stats["latencies"]) if stats["latencies"] else 0,
        }
        if use_llm_judge and stats["composite"]:
            report["by_task"][task]["j_score"] = {
                dim: sum(stats[dim]) / len(stats[dim]) if stats[dim] else 0
                for dim in ["factuality", "completeness", "temporality", "reasoning", "composite"]
            }
    
    report["details"] = [
        {
            "query_id": r.query_id,
            "query": r.query_text[:200],
            "task": r.task,
            "ground_truth": r.ground_truth[:200],
            "hit_evidence": r.hit_evidence,
            "latency_ms": r.latency_ms,
            "j_score": {
                "factuality": r.factuality,
                "completeness": r.completeness,
                "temporality": r.temporality,
                "reasoning": r.reasoning,
                "composite": r.composite,
            } if use_llm_judge else None,
            "llm_reasoning": r.llm_reasoning,
            "top_results": [
                {"score": s, "text": t[:150]}
                for t, s in zip(r.retrieved_texts[:3], r.retrieved_scores[:3])
            ],
        }
        for r in results
    ]
    
    return report


def print_competitor_comparison(report: dict[str, Any]) -> None:
    """打印与竞品的对比"""
    # 竞品分数 (来自论文和官方数据)
    competitors = {
        "Mem0": {
            "j_single": 71.2,
            "j_multi": 58.4,
            "j_temporal": 55.5,
        },
        "OpenAI Memory": {
            "j_single": 75.3,
            "j_multi": 12.1,
            "j_temporal": 21.7,
        },
        "Zep": {
            "j_single": 72.8,
            "j_multi": 54.2,
            "j_temporal": 48.9,
        },
        "MemGPT": {
            "j_single": 68.5,
            "j_multi": 62.1,
            "j_temporal": 52.3,
        },
    }
    
    # MOYAN 分数
    by_task = report.get("by_task", {})
    moyan_single = by_task.get("L1", {}).get("j_score", {}).get("composite", 0)
    moyan_multi = by_task.get("L3", {}).get("j_score", {}).get("composite", 0)
    moyan_temporal = by_task.get("L2", {}).get("j_score", {}).get("temporality", 0)
    
    if not (moyan_single or moyan_multi or moyan_temporal):
        # 使用总体分数
        summary = report.get("summary", {}).get("j_score", {})
        moyan_single = summary.get("composite", 0)
        moyan_multi = summary.get("composite", 0)
        moyan_temporal = summary.get("temporality", 0)
    
    print("\n" + "=" * 70)
    print("📊 MOYAN vs 竞品对比 (LoCoMo J-Score)")
    print("=" * 70)
    print(f"{'System':<20} {'Single-hop':>12} {'Multi-hop':>12} {'Temporal':>12}")
    print("-" * 70)
    print(f"{'MOYAN (ours)':<20} {moyan_single:>12.1f} {moyan_multi:>12.1f} {moyan_temporal:>12.1f}")
    
    for sys, scores in competitors.items():
        print(f"{sys:<20} {scores['j_single']:>12.1f} {scores['j_multi']:>12.1f} {scores['j_temporal']:>12.1f}")
    
    print("-" * 70)
    
    # 计算相对优势
    if moyan_temporal > 0:
        mem0_temp = competitors["Mem0"]["j_temporal"]
        openai_temp = competitors["OpenAI Memory"]["j_temporal"]
        
        if moyan_temporal > mem0_temp:
            print(f"\n🏆 时序推理 vs Mem0: +{((moyan_temporal - mem0_temp) / mem0_temp * 100):.1f}%")
        if moyan_temporal > openai_temp:
            print(f"🏆 时序推理 vs OpenAI Memory: +{((moyan_temporal - openai_temp) / openai_temp * 100):.1f}%")


def main():
    parser = argparse.ArgumentParser(description="Run LoCoMo Benchmark on MOYAN")
    parser.add_argument("--base-url", default="http://localhost:8000", help="MOYAN API base URL")
    parser.add_argument("--user-id", default="locomo", help="User ID for memory scoping")
    parser.add_argument("--memory-domain", default="benchmark", help="Memory domain for scoping")
    parser.add_argument("--topk", type=int, default=10, help="Number of results to retrieve")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of queries")
    parser.add_argument("--llm-judge", action="store_true", help="Enable LLM-as-Judge scoring")
    parser.add_argument("--output", type=str, default=None, help="Output file for report")
    parser.add_argument("--rate-limit", type=float, default=0.5, help="Delay between LLM calls (seconds)")
    
    args = parser.parse_args()
    
    # 数据集路径
    root = Path(__file__).resolve().parents[1]
    queries_path = root / "datasets" / "converted" / "locomo" / "queries.jsonl"
    
    if not queries_path.exists():
        print(f"❌ Queries file not found: {queries_path}")
        print("   Please run convert_datasets.py first")
        return
    
    # 获取 Gemini API Key
    gemini_api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    use_llm_judge = args.llm_judge and gemini_api_key
    
    if args.llm_judge and not gemini_api_key:
        print("⚠️ LLM Judge requested but GEMINI_API_KEY not set. Skipping LLM scoring.")
    
    # 运行 benchmark
    report = run_benchmark(
        queries_path=queries_path,
        base_url=args.base_url,
        user_id=args.user_id,
        memory_domain=args.memory_domain,
        topk=args.topk,
        limit=args.limit,
        use_llm_judge=use_llm_judge,
        gemini_api_key=gemini_api_key,
        rate_limit_delay=args.rate_limit,
    )
    
    # 打印竞品对比
    if use_llm_judge:
        print_competitor_comparison(report)
    
    # 保存报告
    output_path = Path(args.output) if args.output else queries_path.parent / "benchmark_report.json"
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"\n📄 Report saved to: {output_path}")


if __name__ == "__main__":
    main()
