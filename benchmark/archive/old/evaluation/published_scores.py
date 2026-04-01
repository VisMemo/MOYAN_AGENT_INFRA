"""
竞品已发布的基准跑分数据（用于生成对比报告）。

数据来源：
- Mem0: https://github.com/mem0ai/mem0 README, evaluation/ docs, LoCoMo benchmark
- Zep: https://github.com/getzep/zep benchmarks/, LongMemEval, DMR experiments
- MemGPT/Letta: Original MemGPT paper, DMR benchmark
- GraphRAG: Microsoft GraphRAG paper, FalkorDB benchmarks

注意：这些数据来自各竞品的官方发布或论文，用于对比展示。
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class BenchmarkScore:
    """单个基准测试的得分记录。"""
    benchmark: str       # 基准名称：LoCoMo, LongMemEval, DMR, etc.
    metric: str          # 指标名称：accuracy, j_score, latency_p95, token_efficiency, etc.
    value: float         # 数值
    unit: str = ""       # 单位：%, ms, x (倍数), etc.
    task: str = ""       # 任务类型：single_hop, multi_hop, temporal, etc.
    notes: str = ""      # 备注


@dataclass
class SystemScores:
    """某个系统的所有基准得分。"""
    system: str
    version: str = ""
    source: str = ""     # 数据来源：paper, github, official_docs
    scores: List[BenchmarkScore] = field(default_factory=list)


# ============================================================
# Mem0 发布数据（来源：mem0 GitHub README + evaluation docs）
# ============================================================
MEM0_SCORES = SystemScores(
    system="Mem0",
    version="v0.1.x",
    source="https://github.com/mem0ai/mem0",
    scores=[
        # LoCoMo Benchmark
        BenchmarkScore("LoCoMo", "accuracy_vs_openai", 26.0, "%", "overall", "+26% vs OpenAI Memory"),
        BenchmarkScore("LoCoMo", "latency_improvement", 91.0, "%", "overall", "91% faster than full-context"),
        BenchmarkScore("LoCoMo", "token_reduction", 90.0, "%", "overall", "90% fewer tokens vs full-context"),
        
        # J-Score breakdown (from Mem0 docs: MOYAN_测评标准与方案.md 引用)
        BenchmarkScore("LoCoMo", "j_score_single_hop", 67.1, "", "single_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_multi_hop", 51.1, "", "multi_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_temporal", 55.5, "", "temporal", ""),
        
        # Latency
        BenchmarkScore("LoCoMo", "latency_p95", 1.44, "s", "overall", ""),
        BenchmarkScore("LoCoMo", "tokens_per_query", 2000, "tokens", "overall", "approx"),
        
        # Mem0g (Graph variant)
        BenchmarkScore("LoCoMo", "j_score_temporal_graph", 58.1, "", "temporal", "Mem0 Graph variant"),
        BenchmarkScore("LoCoMo", "latency_p95_graph", 2.59, "s", "overall", "Mem0 Graph variant"),
    ]
)

# ============================================================
# OpenAI Memory 发布数据（来源：Mem0 对比报告）
# ============================================================
OPENAI_MEMORY_SCORES = SystemScores(
    system="OpenAI Memory",
    version="2024",
    source="https://github.com/mem0ai/mem0 (comparison)",
    scores=[
        BenchmarkScore("LoCoMo", "j_score_single_hop", 63.8, "", "single_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_multi_hop", 42.9, "", "multi_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_temporal", 21.7, "", "temporal", "Very weak temporal reasoning"),
        BenchmarkScore("LoCoMo", "latency_p95", 0.89, "s", "overall", "Fast but weak temporality"),
        BenchmarkScore("LoCoMo", "tokens_per_query", 5000, "tokens", "overall", "approx"),
    ]
)

# ============================================================
# Zep 发布数据（来源：getzep/zep benchmarks/）
# ============================================================
ZEP_SCORES = SystemScores(
    system="Zep",
    version="v2.x (Graphiti)",
    source="https://github.com/getzep/zep",
    scores=[
        # DMR Benchmark
        BenchmarkScore("DMR", "accuracy", 94.8, "%", "overall", "Full Context with Graphiti"),
        
        # LongMemEval
        BenchmarkScore("LongMemEval", "accuracy_improvement", 18.5, "%", "overall", "vs baseline"),
        BenchmarkScore("LongMemEval", "latency_reduction", 90.0, "%", "overall", "vs full-context"),
        
        # Bi-temporal knowledge graph advantages
        BenchmarkScore("LongMemEval", "knowledge_update_accuracy", 85.0, "%", "knowledge_update", "estimated from docs"),
        BenchmarkScore("LongMemEval", "temporal_reasoning", 78.0, "%", "temporal", "estimated from docs"),
    ]
)

# ============================================================
# MemGPT/Letta 发布数据（来源：MemGPT paper）
# ============================================================
MEMGPT_SCORES = SystemScores(
    system="MemGPT",
    version="v1.0 (paper)",
    source="MemGPT: Towards LLMs as Operating Systems (2023)",
    scores=[
        # DMR Benchmark
        BenchmarkScore("DMR", "accuracy", 93.4, "%", "overall", "GPT-4-Turbo backend"),
        
        # Comparison baselines
        BenchmarkScore("DMR", "accuracy_recursive_summary", 35.3, "%", "overall", "Recursive summarization baseline"),
        BenchmarkScore("DMR", "accuracy_conversation_summary", 78.6, "%", "overall", "Conversation summary baseline"),
    ]
)

# ============================================================
# Full Context Baseline（来源：各对比报告）
# ============================================================
FULL_CONTEXT_SCORES = SystemScores(
    system="Full Context",
    version="baseline",
    source="Various benchmarks",
    scores=[
        BenchmarkScore("LoCoMo", "j_score_single_hop", 72.9, "", "single_hop", "Best accuracy but highest cost"),
        BenchmarkScore("LoCoMo", "latency_p95", 17.12, "s", "overall", "Very slow"),
        BenchmarkScore("LoCoMo", "tokens_per_query", 26000, "tokens", "overall", "Very expensive"),
    ]
)

# ============================================================
# GraphRAG 发布数据（来源：Microsoft GraphRAG, FalkorDB）
# ============================================================
GRAPHRAG_SCORES = SystemScores(
    system="GraphRAG",
    version="Microsoft",
    source="Microsoft GraphRAG paper + FalkorDB benchmarks",
    scores=[
        # Multi-hop reasoning
        BenchmarkScore("HotPotQA", "accuracy_multi_hop", 64.0, "%", "multi_hop", "64-90% range reported"),
        
        # Strict schema queries (FalkorDB benchmark)
        BenchmarkScore("Enterprise", "accuracy_strict_schema", 56.2, "%", "structured", "vs 0% for vector RAG"),
        
        # Vector RAG comparison
        BenchmarkScore("Enterprise", "accuracy_vector_rag", 0.0, "%", "structured", "Cannot handle structured queries"),
    ]
)

# ============================================================
# LangMem 发布数据（来源：Mem0 对比）
# ============================================================
LANGMEM_SCORES = SystemScores(
    system="LangMem",
    version="v0.x",
    source="Mem0 comparison",
    scores=[
        BenchmarkScore("LoCoMo", "j_score_single_hop", 62.2, "", "single_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_multi_hop", 47.9, "", "multi_hop", ""),
        BenchmarkScore("LoCoMo", "j_score_temporal", 23.4, "", "temporal", ""),
        BenchmarkScore("LoCoMo", "latency_p95", 60.0, "s", "overall", "Very slow due to multiple LLM calls"),
        BenchmarkScore("LoCoMo", "tokens_per_query", 130, "tokens", "overall", "Very efficient retrieval but slow"),
    ]
)


# ============================================================
# 汇总所有系统
# ============================================================
ALL_PUBLISHED_SCORES: Dict[str, SystemScores] = {
    "mem0": MEM0_SCORES,
    "openai_memory": OPENAI_MEMORY_SCORES,
    "zep": ZEP_SCORES,
    "memgpt": MEMGPT_SCORES,
    "full_context": FULL_CONTEXT_SCORES,
    "graphrag": GRAPHRAG_SCORES,
    "langmem": LANGMEM_SCORES,
}


def get_comparison_table(benchmark: str, metric: str) -> Dict[str, Optional[float]]:
    """获取特定基准+指标下各系统的得分，用于绘图。"""
    result: Dict[str, Optional[float]] = {}
    for system_key, system_scores in ALL_PUBLISHED_SCORES.items():
        found = None
        for score in system_scores.scores:
            if score.benchmark == benchmark and score.metric == metric:
                found = score.value
                break
        result[system_scores.system] = found
    return result


def get_locomo_jscore_comparison() -> Dict[str, Dict[str, float]]:
    """获取 LoCoMo J-Score 对比表（单跳/多跳/时序）。"""
    systems = ["mem0", "openai_memory", "langmem", "full_context"]
    metrics = ["j_score_single_hop", "j_score_multi_hop", "j_score_temporal"]
    
    result: Dict[str, Dict[str, float]] = {}
    for sys_key in systems:
        sys_scores = ALL_PUBLISHED_SCORES.get(sys_key)
        if not sys_scores:
            continue
        row: Dict[str, float] = {}
        for score in sys_scores.scores:
            if score.benchmark == "LoCoMo" and score.metric in metrics:
                row[score.metric] = score.value
        if row:
            result[sys_scores.system] = row
    return result


def get_dmr_accuracy_comparison() -> Dict[str, float]:
    """获取 DMR 基准准确率对比。"""
    result: Dict[str, float] = {}
    for sys_key, sys_scores in ALL_PUBLISHED_SCORES.items():
        for score in sys_scores.scores:
            if score.benchmark == "DMR" and score.metric == "accuracy":
                result[sys_scores.system] = score.value
    return result
