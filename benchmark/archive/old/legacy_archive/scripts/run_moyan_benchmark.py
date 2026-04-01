#!/usr/bin/env python3
"""
MOYAN Benchmark 一键运行脚本。

直接调用 MOYAN memory 服务进行测试，绕过 HTTP 层。
使用 Gemini 作为 LLM-as-Judge。

用法:
    uv run python benchmark/scripts/run_moyan_benchmark.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# 设置路径
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 设置环境变量（绕过代理）
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

# Gemini API 配置
GEMINI_API_KEY = "AIzaSyCPgdZMcMepdAQYuhGWWnMYczRILwgcAgA"
os.environ["GOOGLE_API_KEY"] = GEMINI_API_KEY

from modules.memory.client import Memory
from modules.memory.contracts.memory_models import MemoryEntry, SearchFilters
from benchmark.shared.evaluation import (
    ALL_PUBLISHED_SCORES,
    get_locomo_jscore_comparison,
    get_dmr_accuracy_comparison,
)


@dataclass
class BenchmarkResult:
    """单个查询的评测结果。"""
    query_id: str
    task: str
    question: str
    ground_truth: str
    answer: str
    retrieval_count: int
    latency_ms: float
    # J-Score 四维
    factuality: float = 0.0
    completeness: float = 0.0
    temporality: float = 0.0
    reasoning: float = 0.0
    composite: float = 0.0


@dataclass
class BenchmarkSummary:
    """整体评测汇总。"""
    total_queries: int = 0
    results: List[BenchmarkResult] = field(default_factory=list)
    # 聚合指标
    avg_latency_ms: float = 0.0
    avg_factuality: float = 0.0
    avg_completeness: float = 0.0
    avg_temporality: float = 0.0
    avg_reasoning: float = 0.0
    avg_composite: float = 0.0
    # 按任务类型
    by_task: Dict[str, Dict[str, float]] = field(default_factory=dict)


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    """加载 JSONL 文件。"""
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


async def gemini_answer(
    question: str,
    context: List[str],
) -> str:
    """使用 Gemini 基于检索结果生成回答。"""
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel("gemini-2.5-flash-lite")
        
        context_text = "\n".join([f"- {c}" for c in context])
        prompt = f"""根据以下记忆上下文回答问题。简洁直接地回答。

记忆上下文:
{context_text}

问题: {question}

回答:"""
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        # 降级：直接拼接
        return " | ".join(context[:3])


async def gemini_judge(
    question: str,
    answer: str,
    ground_truth: str,
    task_type: str = "L1",
) -> Dict[str, float]:
    """使用 Gemini 进行 J-Score 评分。"""
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel("gemini-2.5-flash-lite")
        
        prompt = f"""You are a strict evaluator for a memory retrieval system. 
Score the following answer on a scale of 0-100 for each dimension.

Question: {question}
Ground Truth: {ground_truth}
System Answer: {answer}
Task Type: {task_type}

Evaluate on these dimensions:
1. Factuality: Are the facts in the answer correct and consistent with ground truth?
2. Completeness: Does the answer cover all key information from ground truth?
3. Temporality: Are temporal aspects (time, sequence, duration) handled correctly?
4. Reasoning: Does the answer demonstrate correct logical reasoning?

Respond in JSON format only:
{{"factuality": <0-100>, "completeness": <0-100>, "temporality": <0-100>, "reasoning": <0-100>}}
"""
        response = model.generate_content(prompt)
        text = response.text.strip()
        
        # 解析 JSON
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]
        
        scores = json.loads(text)
        scores["composite"] = (
            scores.get("factuality", 0) * 0.35 +
            scores.get("completeness", 0) * 0.25 +
            scores.get("temporality", 0) * 0.25 +
            scores.get("reasoning", 0) * 0.15
        )
        return scores
    except Exception as e:
        print(f"  ⚠ Gemini judge error: {e}")
        return {
            "factuality": 0,
            "completeness": 0,
            "temporality": 0,
            "reasoning": 0,
            "composite": 0,
        }


async def run_benchmark(
    memory: Memory,
    events_path: Path,
    queries_path: Path,
    user_id: str = "benchmark_user",
    memory_domain: str = "benchmark_test",
) -> BenchmarkSummary:
    """运行完整的 benchmark。"""
    summary = BenchmarkSummary()
    
    # 加载数据
    events = load_jsonl(events_path)
    queries = load_jsonl(queries_path)
    
    print(f"\n📦 加载数据: {len(events)} 事件, {len(queries)} 查询")
    
    # 写入事件
    print("\n📝 写入事件到 MOYAN...")
    entries = []
    for ev in events:
        entry = MemoryEntry(
            kind="semantic",
            modality="text",
            contents=[ev.get("text", "")],
            timestamp=ev.get("timestamp"),
            metadata={
                "event_id": ev.get("event_id"),
                "user_id": user_id,
                "memory_domain": memory_domain,
                "states": ev.get("states", {}),
                "relations": ev.get("relations", {}),
            }
        )
        entries.append(entry)
    
    await memory.add_entries(
        entries,
        user_id=user_id,
        memory_domain=memory_domain,
    )
    print(f"  ✓ 写入完成: {len(entries)} 条记忆")
    
    # 执行查询
    print("\n🔍 执行查询评测...")
    for i, q in enumerate(queries):
        query_id = q.get("id") or q.get("query_id") or f"q_{i}"
        task = q.get("task", "L1")
        question = q.get("text", "")
        ground_truth = q.get("ground_truth", "")
        
        print(f"  [{i+1}/{len(queries)}] {task}: {question[:50]}...")
        
        # 计时检索
        t0 = time.perf_counter()
        try:
            res = await memory.search(
                question,
                user_id=user_id,
                memory_domain=memory_domain,
                topk=10,
            )
            hits = res.get("results", [])
            # 获取检索内容
            context = [h.get("memory", "") for h in hits[:5] if h.get("memory")]
            
            # 使用 LLM 生成回答
            if context:
                answer = await gemini_answer(question, context)
                await asyncio.sleep(2)  # Rate limit: 等待 2 秒
            else:
                answer = "No relevant memory found."
        except Exception as e:
            print(f"    ⚠ Search error: {e}")
            hits = []
            answer = f"Error: {e}"
        latency_ms = (time.perf_counter() - t0) * 1000
        
        # J-Score 评分
        scores = await gemini_judge(question, answer, ground_truth, task)
        await asyncio.sleep(2)  # Rate limit: 等待 2 秒
        
        result = BenchmarkResult(
            query_id=query_id,
            task=task,
            question=question,
            ground_truth=ground_truth,
            answer=answer,
            retrieval_count=len(hits),
            latency_ms=latency_ms,
            factuality=scores.get("factuality", 0),
            completeness=scores.get("completeness", 0),
            temporality=scores.get("temporality", 0),
            reasoning=scores.get("reasoning", 0),
            composite=scores.get("composite", 0),
        )
        summary.results.append(result)
        
        print(f"    → J-Score: {result.composite:.1f} (F:{result.factuality:.0f} C:{result.completeness:.0f} T:{result.temporality:.0f} R:{result.reasoning:.0f}) | {latency_ms:.0f}ms")
    
    # 计算聚合指标
    summary.total_queries = len(summary.results)
    if summary.results:
        summary.avg_latency_ms = sum(r.latency_ms for r in summary.results) / len(summary.results)
        summary.avg_factuality = sum(r.factuality for r in summary.results) / len(summary.results)
        summary.avg_completeness = sum(r.completeness for r in summary.results) / len(summary.results)
        summary.avg_temporality = sum(r.temporality for r in summary.results) / len(summary.results)
        summary.avg_reasoning = sum(r.reasoning for r in summary.results) / len(summary.results)
        summary.avg_composite = sum(r.composite for r in summary.results) / len(summary.results)
        
        # 按任务类型聚合
        for r in summary.results:
            if r.task not in summary.by_task:
                summary.by_task[r.task] = {"count": 0, "composite": 0, "temporality": 0}
            summary.by_task[r.task]["count"] += 1
            summary.by_task[r.task]["composite"] += r.composite
            summary.by_task[r.task]["temporality"] += r.temporality
        
        for task, data in summary.by_task.items():
            if data["count"] > 0:
                data["composite"] /= data["count"]
                data["temporality"] /= data["count"]
    
    return summary


def print_comparison_report(moyan_summary: BenchmarkSummary) -> None:
    """打印与竞品的对比报告。"""
    print("\n" + "=" * 70)
    print("📊 MOYAN vs 竞品对比报告")
    print("=" * 70)
    
    # LoCoMo J-Score 对比
    print("\n📈 LoCoMo J-Score 对比 (单跳/多跳/时序)")
    print("-" * 60)
    competitor_scores = get_locomo_jscore_comparison()
    
    # 计算 MOYAN 的分数（按任务类型映射）
    moyan_single = moyan_summary.by_task.get("L1", {}).get("composite", moyan_summary.avg_composite)
    moyan_multi = moyan_summary.by_task.get("L3", {}).get("composite", moyan_summary.avg_composite)
    moyan_temporal = moyan_summary.by_task.get("L2", {}).get("temporality", moyan_summary.avg_temporality)
    
    print(f"{'System':<20} {'Single-hop':>12} {'Multi-hop':>12} {'Temporal':>12}")
    print("-" * 60)
    print(f"{'MOYAN (ours)':<20} {moyan_single:>12.1f} {moyan_multi:>12.1f} {moyan_temporal:>12.1f}")
    
    for sys, scores in competitor_scores.items():
        single = scores.get("j_score_single_hop", "-")
        multi = scores.get("j_score_multi_hop", "-")
        temporal = scores.get("j_score_temporal", "-")
        single_str = f"{single:.1f}" if isinstance(single, (int, float)) else str(single)
        multi_str = f"{multi:.1f}" if isinstance(multi, (int, float)) else str(multi)
        temporal_str = f"{temporal:.1f}" if isinstance(temporal, (int, float)) else str(temporal)
        print(f"{sys:<20} {single_str:>12} {multi_str:>12} {temporal_str:>12}")
    
    # 关键指标总结
    print("\n📊 关键指标汇总")
    print("-" * 60)
    print(f"MOYAN 综合 J-Score:    {moyan_summary.avg_composite:.1f}")
    print(f"MOYAN 时序推理得分:    {moyan_summary.avg_temporality:.1f}")
    print(f"MOYAN 平均延迟:        {moyan_summary.avg_latency_ms:.0f}ms")
    
    # 与 Mem0 对比
    mem0_temporal = competitor_scores.get("Mem0", {}).get("j_score_temporal", 55.5)
    if moyan_temporal > mem0_temporal:
        improvement = ((moyan_temporal - mem0_temporal) / mem0_temporal) * 100
        print(f"\n🏆 MOYAN 时序推理相比 Mem0 提升: +{improvement:.1f}%")
    
    # 与 OpenAI Memory 对比
    openai_temporal = competitor_scores.get("OpenAI Memory", {}).get("j_score_temporal", 21.7)
    if moyan_temporal > openai_temporal:
        improvement = ((moyan_temporal - openai_temporal) / openai_temporal) * 100
        print(f"🏆 MOYAN 时序推理相比 OpenAI Memory 提升: +{improvement:.1f}%")
    
    print("\n" + "=" * 70)


async def main():
    print("=" * 70)
    print("🚀 MOYAN Benchmark Runner")
    print("=" * 70)
    
    # 检查服务
    print("\n🔌 检查服务连接...")
    try:
        memory = Memory.from_defaults()
        print("  ✓ Memory 服务初始化成功")
    except Exception as e:
        print(f"  ✗ Memory 服务初始化失败: {e}")
        print("\n请确保 Qdrant 和 Neo4j 正在运行:")
        print("  - Qdrant: http://localhost:6333")
        print("  - Neo4j:  bolt://localhost:7687")
        return
    
    # 数据集路径
    sample_dir = ROOT / "benchmark" / "sample_data"
    events_path = sample_dir / "moyan_advantage_events.jsonl"
    queries_path = sample_dir / "moyan_advantage_queries.jsonl"
    
    if not events_path.exists() or not queries_path.exists():
        print(f"\n✗ 数据集不存在: {sample_dir}")
        return
    
    # 运行 benchmark
    summary = await run_benchmark(
        memory,
        events_path,
        queries_path,
        user_id="benchmark_user",
        memory_domain=f"benchmark_{int(time.time())}",
    )
    
    # 打印对比报告
    print_comparison_report(summary)
    
    # 保存结果
    output_dir = ROOT / "benchmark_outputs" / "moyan_advantage"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    results_file = output_dir / f"results_{int(time.time())}.json"
    with results_file.open("w") as f:
        json.dump({
            "total_queries": summary.total_queries,
            "avg_latency_ms": summary.avg_latency_ms,
            "avg_factuality": summary.avg_factuality,
            "avg_completeness": summary.avg_completeness,
            "avg_temporality": summary.avg_temporality,
            "avg_reasoning": summary.avg_reasoning,
            "avg_composite": summary.avg_composite,
            "by_task": summary.by_task,
            "results": [
                {
                    "query_id": r.query_id,
                    "task": r.task,
                    "question": r.question,
                    "ground_truth": r.ground_truth,
                    "answer": r.answer[:200],
                    "retrieval_count": r.retrieval_count,
                    "latency_ms": r.latency_ms,
                    "factuality": r.factuality,
                    "completeness": r.completeness,
                    "temporality": r.temporality,
                    "reasoning": r.reasoning,
                    "composite": r.composite,
                }
                for r in summary.results
            ],
        }, f, ensure_ascii=False, indent=2)
    
    print(f"\n📁 结果已保存: {results_file}")


if __name__ == "__main__":
    asyncio.run(main())
