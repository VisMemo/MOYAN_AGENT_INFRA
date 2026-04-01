#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
"""
Benchmark 运行脚本 - 带完整审计日志

本脚本在运行 benchmark 的同时，输出详细的审计日志，用于验证：
1. 检索系统是否正常工作
2. Evidence 召回率
3. LLM Judge 评分合理性
4. 整体系统可靠性

用法:
    python scripts/run_benchmark_with_audit.py --count 50 --enable-judge
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

# 禁用代理
for key in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY']:
    os.environ.pop(key, None)

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from benchmark.shared.adapters.base import Query
from benchmark.shared.adapters.moyan_memory_qa_adapter import build_adapter
from benchmark.shared.evaluation.llm_judge import JudgeConfig, LLMJudge
from benchmark.shared.evaluation.metrics import aggregate_metrics, compute_metrics


def log(msg: str, level: str = "INFO"):
    """带时间戳的日志输出"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    prefix = {"INFO": "ℹ️", "WARN": "⚠️", "ERROR": "❌", "OK": "✅", "DEBUG": "🔍"}.get(level, "")
    print(f"[{timestamp}] {prefix} {msg}")


def load_queries(queries_path: Path, limit: int = None) -> list[dict]:
    """加载查询数据"""
    queries = []
    with queries_path.open() as f:
        for line in f:
            if line.strip():
                queries.append(json.loads(line))
    
    if limit and len(queries) > limit:
        random.seed(42)  # 固定种子保证可复现
        queries = random.sample(queries, limit)
    
    return queries


def create_query_object(q: dict) -> Query:
    """从字典创建 Query 对象"""
    return Query(
        query_id=q.get("query_id", ""),
        text=q.get("text", ""),
        task=q.get("task", "L1"),
        metadata={
            "ground_truth": q.get("ground_truth", ""),
            "evidence_ids": q.get("evidence_ids", []),
            "raw_evidence": q.get("metadata", {}).get("raw_evidence", []),
            "sample_id": q.get("metadata", {}).get("sample_id", ""),
        },
        top_k=10,
    )


def audit_retrieval(query: Query, retrieval: dict, q_data: dict, answer: dict = None) -> dict:
    """审计检索结果
    
    新增 Fact 命中诊断：
    - fact_count: 检索到的 Fact 数量
    - event_count: 检索到的 Event 数量  
    - fact_types: Fact 类型分布
    - fact_derived_hits: 通过 Fact 的 source_turn_ids 命中 evidence 的数量
    """
    candidates = retrieval.get("candidates", [])
    evidence_ids = q_data.get("evidence_ids", [])
    
    # 获取详细的 evidence 信息（如果有）
    evidence_details_list = []
    if answer:
        evidence_details_list = answer.get("evidence_details", [])
    
    # 检查 evidence 召回（基于 event_id）
    retrieved_event_ids = [c.get("event_id", "") for c in candidates]
    evidence_hits = []
    for eid in evidence_ids:
        hit = any(eid in rid for rid in retrieved_event_ids if rid)
        evidence_hits.append({"expected": eid, "found": hit})
    
    hit_count = sum(1 for h in evidence_hits if h["found"])
    hit_rate = hit_count / len(evidence_ids) if evidence_ids else 1.0
    
    # === 新增：Fact 诊断指标 ===
    fact_count = 0
    event_count = 0
    fact_types = {}
    fact_sources = {}
    fact_derived_event_ids = set()  # Fact 关联的所有 event_id
    
    for ed in evidence_details_list:
        source = ed.get("source", "")
        fact_type = ed.get("fact_type")
        fact_id = ed.get("fact_id")
        event_id = ed.get("event_id", "")
        
        # 统计来源
        if source:
            fact_sources[source] = fact_sources.get(source, 0) + 1
        
        # 区分 Fact 和 Event
        if fact_id or source == "fact_search":
            fact_count += 1
            if fact_type:
                fact_types[fact_type] = fact_types.get(fact_type, 0) + 1
            # 记录 Fact 关联的 event_id
            if event_id:
                fact_derived_event_ids.add(event_id)
        elif source in ("event_search", "trace_references"):
            event_count += 1
    
    # 计算 Fact 派生的 evidence 命中
    fact_derived_hits = 0
    for eid in evidence_ids:
        if any(eid in feid for feid in fact_derived_event_ids):
            fact_derived_hits += 1
    
    return {
        # 原有指标
        "candidates_count": len(candidates),
        "evidence_ids_expected": len(evidence_ids),
        "evidence_hits": hit_count,
        "evidence_hit_rate": hit_rate,
        "top3_event_ids": retrieved_event_ids[:3],
        "evidence_details": evidence_hits,
        # 新增 Fact 诊断指标
        "fact_count": fact_count,
        "event_count": event_count,
        "fact_types": fact_types,
        "fact_sources": fact_sources,
        "fact_derived_hits": fact_derived_hits,
        "fact_derived_event_ids": list(fact_derived_event_ids)[:10],  # 限制数量
    }


def audit_answer(answer: dict, q_data: dict) -> dict:
    """审计回答结果"""
    answer_text = answer.get("answer", "")
    ground_truth = q_data.get("ground_truth", "")
    
    # 检查是否是"信息不足"类回答
    insufficient_patterns = [
        "insufficient information", "cannot answer", "unable to answer",
        "no relevant", "cannot determine", "no evidence",
    ]
    is_insufficient = any(p in answer_text.lower() for p in insufficient_patterns)
    
    return {
        "answer_length": len(answer_text),
        "is_insufficient_response": is_insufficient,
        "has_ground_truth": bool(ground_truth),
        "answer_preview": answer_text[:100] + "..." if len(answer_text) > 100 else answer_text,
    }


def audit_judge_score(j_score: dict, retrieval_audit: dict, answer_audit: dict) -> dict:
    """审计 Judge 评分合理性"""
    issues = []
    
    j_overall = j_score.get("j_overall", 0)
    is_insufficient = answer_audit.get("is_insufficient_response", False)
    has_ground_truth = answer_audit.get("has_ground_truth", False)
    evidence_hit_rate = retrieval_audit.get("evidence_hit_rate", 0)
    
    # 规则1: 回答"信息不足"且有标准答案，但得高分
    if is_insufficient and has_ground_truth and j_overall > 5:
        issues.append(f"HIGH_SCORE_FOR_INSUFFICIENT: 回答'信息不足'但得分 {j_overall}/10")
    
    # 规则2: Evidence 召回率为 0，但 factuality 高分
    if evidence_hit_rate == 0 and j_score.get("j_factuality", 0) > 7:
        issues.append(f"HIGH_FACTUALITY_NO_EVIDENCE: 没有命中 evidence 但 factuality={j_score.get('j_factuality')}")
    
    # 规则3: 回答"信息不足"但 completeness 高分
    if is_insufficient and j_score.get("j_completeness", 0) > 5:
        issues.append(f"HIGH_COMPLETENESS_FOR_INSUFFICIENT: 回答'信息不足'但 completeness={j_score.get('j_completeness')}")
    
    return {
        "score_reasonable": len(issues) == 0,
        "issues": issues,
    }


def run_benchmark(
    adapter,
    queries: list[dict],
    judge: LLMJudge = None,
    output_dir: Path = None,
    verbose: bool = True,
    concurrency: int = 1,
) -> dict:
    """运行 benchmark 并输出详细审计日志（支持并发 QA+Judge）。"""

    from concurrent.futures import ThreadPoolExecutor, as_completed

    log("=" * 70)
    log("Benchmark 运行开始")
    log("=" * 70)
    log(f"查询数量: {len(queries)}")
    log(f"LLM Judge: {'启用' if judge else '禁用'}")
    log(f"详细日志: {'启用' if verbose else '禁用'}")
    log(f"并发度: {max(1, int(concurrency))}")

    results: list[dict] = []
    all_metrics: list[dict] = []

    def _process_one(idx_q: tuple[int, dict]) -> tuple[int, dict, dict, dict]:
        idx, q_data = idx_q
        query = create_query_object(q_data)

        if verbose:
            log("-" * 50, "DEBUG")
            log(f"[{idx+1}/{len(queries)}] Query: {query.query_id} (Task: {query.task})", "DEBUG")
            log(f"  Question: {query.text[:80]}...", "DEBUG")
            log(f"  Ground Truth: {str(q_data.get('ground_truth', 'N/A'))[:60]}...", "DEBUG")
            log(f"  Evidence IDs: {q_data.get('evidence_ids', [])}", "DEBUG")

        local_audit = {
            "retrieval_success": 0,
            "evidence_hit_total": 0,
            "evidence_expected_total": 0,
            "has_answer": 0,
            "insufficient_responses": 0,
            "judge_issues": [],
            # 新增 Fact 诊断指标
            "fact_count_total": 0,
            "event_count_total": 0,
            "fact_derived_hits_total": 0,
            "fact_types": {},
            "fact_sources": {},
        }

        # 1. 回答（内部会做检索）
        t0 = time.perf_counter()
        try:
            answer = adapter.answer(query)
        except Exception as e:
            log(f"  回答失败: {e}", "ERROR")
            answer = {"answer": "", "evidence": []}

        # 2. 从 answer 的 evidence 构建 retrieval（实际使用的检索结果）
        evidence_ids = answer.get("evidence", [])
        evidence_details = answer.get("evidence_details", [])
        
        # 构建 map 以便快速查找 text
        detail_map = {}
        for d in evidence_details:
            # 优先使用 fact_id 作为键 (如果 adapter 返回的是 fact details)
            # 但 evidence list 里通常是 event_id (或 fact_id 当作 event_id)
            # MOYAN adapter 返回的 evidence_details 里包含 event_id 和 text
            if d.get("event_id"):
                detail_map[d["event_id"]] = d
        
        candidates = []
        for eid in evidence_ids:
            cand = {"event_id": eid}
            if eid in detail_map:
                cand["text"] = detail_map[eid].get("text", "")
                cand["score"] = detail_map[eid].get("score", 0)
                cand["fact_type"] = detail_map[eid].get("fact_type", "")
            candidates.append(cand)

        retrieval = {
            "query_id": query.query_id,
            "candidates": candidates,
        }

        # 3. 审计检索（基于实际使用的 evidence，传入 answer 获取详细信息）
        retrieval_audit = audit_retrieval(query, retrieval, q_data, answer=answer)
        if retrieval_audit["candidates_count"] > 0:
            local_audit["retrieval_success"] += 1
        local_audit["evidence_hit_total"] += retrieval_audit["evidence_hits"]
        local_audit["evidence_expected_total"] += retrieval_audit["evidence_ids_expected"]
        
        # 汇总 Fact 诊断指标
        local_audit["fact_count_total"] += retrieval_audit.get("fact_count", 0)
        local_audit["event_count_total"] += retrieval_audit.get("event_count", 0)
        local_audit["fact_derived_hits_total"] += retrieval_audit.get("fact_derived_hits", 0)
        for ft, cnt in retrieval_audit.get("fact_types", {}).items():
            local_audit["fact_types"][ft] = local_audit["fact_types"].get(ft, 0) + cnt
        for src, cnt in retrieval_audit.get("fact_sources", {}).items():
            local_audit["fact_sources"][src] = local_audit["fact_sources"].get(src, 0) + cnt

        if verbose:
            log(f"  检索: {retrieval_audit['candidates_count']} 候选, Evidence 命中: {retrieval_audit['evidence_hits']}/{retrieval_audit['evidence_ids_expected']}", "DEBUG")
            log(f"  检索到 Top3: {retrieval_audit['top3_event_ids']}", "DEBUG")

        latency_ms = (time.perf_counter() - t0) * 1000

        # 4. 审计回答
        answer_audit = audit_answer(answer, q_data)
        if answer_audit["is_insufficient_response"]:
            local_audit["insufficient_responses"] += 1

        if verbose:
            log(f"  回答: {'信息不足' if answer_audit['is_insufficient_response'] else '有内容'} ({answer_audit['answer_length']} chars)", "DEBUG")
            debug_info = answer.get("debug", {})
            executed_calls = debug_info.get("executed_calls", [])
            if executed_calls:
                apis_used = [c.get("api", "unknown") for c in executed_calls]
                log(f"  使用的 API: {apis_used}", "DEBUG")

        # 5. 计算指标
        metrics = compute_metrics(query, retrieval, answer)
        metrics["latency_ms"] = latency_ms

        if metrics.get("has_answer", 0) > 0:
            local_audit["has_answer"] += 1

        # 6. LLM Judge 评分
        j_score: dict = {}
        judge_audit: dict = {}
        if judge:
            try:
                evidence_texts = [c.get("text", "")[:200] for c in retrieval.get("candidates", [])[:5]]
                j_result = judge.evaluate(
                    query=query.text,
                    answer=answer.get("answer", ""),
                    evidence=evidence_texts,
                    task=query.task,
                    ground_truth=q_data.get("ground_truth", ""),
                )
                j_score = j_result.to_dict()

                judge_audit = audit_judge_score(j_score, retrieval_audit, answer_audit)
                if judge_audit["issues"]:
                    local_audit["judge_issues"].extend(judge_audit["issues"])

                if verbose:
                    for issue in judge_audit["issues"]:
                        log(f"  Judge 问题: {issue}", "WARN")
                    log(f"  Judge: overall={j_score.get('j_overall', 'N/A')}, factuality={j_score.get('j_factuality', 'N/A')}", "DEBUG")
            except Exception as e:
                log(f"  Judge 评分失败: {e}", "ERROR")
                j_score = {}

        result = {
            "query_id": query.query_id,
            "task": query.task,
            "question": query.text,
            "ground_truth": q_data.get("ground_truth", ""),
            "evidence_ids": q_data.get("evidence_ids", []),
            "retrieval": retrieval,
            "answer": answer,
            "metrics": metrics,
            "j_score": j_score,
            "audit": {
                "retrieval": retrieval_audit,
                "answer": answer_audit,
                "judge": judge_audit,
            },
        }

        for k, v in j_score.items():
            if k.startswith("j_"):
                metrics[k] = v

        return idx, result, metrics, local_audit

    tasks = list(enumerate(queries))
    audit_summary = {
        "total": len(queries),
        "retrieval_success": 0,
        "evidence_hit_total": 0,
        "evidence_expected_total": 0,
        "has_answer": 0,
        "insufficient_responses": 0,
        "judge_issues": [],
        # 新增 Fact 诊断指标
        "fact_count_total": 0,
        "event_count_total": 0,
        "fact_derived_hits_total": 0,
        "fact_types": {},
        "fact_sources": {},
    }

    def _merge_audit(audit_summary: dict, local_audit: dict):
        """合并 local_audit 到 audit_summary"""
        audit_summary["retrieval_success"] += local_audit["retrieval_success"]
        audit_summary["evidence_hit_total"] += local_audit["evidence_hit_total"]
        audit_summary["evidence_expected_total"] += local_audit["evidence_expected_total"]
        audit_summary["has_answer"] += local_audit["has_answer"]
        audit_summary["insufficient_responses"] += local_audit["insufficient_responses"]
        audit_summary["judge_issues"].extend(local_audit["judge_issues"])
        # Fact 诊断指标
        audit_summary["fact_count_total"] += local_audit.get("fact_count_total", 0)
        audit_summary["event_count_total"] += local_audit.get("event_count_total", 0)
        audit_summary["fact_derived_hits_total"] += local_audit.get("fact_derived_hits_total", 0)
        for ft, cnt in local_audit.get("fact_types", {}).items():
            audit_summary["fact_types"][ft] = audit_summary["fact_types"].get(ft, 0) + cnt
        for src, cnt in local_audit.get("fact_sources", {}).items():
            audit_summary["fact_sources"][src] = audit_summary["fact_sources"].get(src, 0) + cnt

    if max(1, int(concurrency)) == 1 or len(tasks) <= 1:
        for t in tasks:
            idx, result, metrics, local_audit = _process_one(t)
            results.append(result)
            all_metrics.append(metrics)
            _merge_audit(audit_summary, local_audit)
    else:
        max_workers = max(1, int(concurrency))
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            fut_map = {ex.submit(_process_one, t): t[0] for t in tasks}
            for fut in as_completed(fut_map):
                idx, result, metrics, local_audit = fut.result()
                results.append(result)
                all_metrics.append(metrics)
                _merge_audit(audit_summary, local_audit)
    
    # 聚合指标
    aggregated = aggregate_metrics(all_metrics)
    
    # 输出审计摘要
    log("=" * 70)
    log("Benchmark 审计摘要")
    log("=" * 70)
    
    log(f"总查询数: {audit_summary['total']}")
    log(f"检索成功: {audit_summary['retrieval_success']}/{audit_summary['total']} ({audit_summary['retrieval_success']/audit_summary['total']*100:.1f}%)")
    
    evidence_rate = audit_summary['evidence_hit_total'] / max(1, audit_summary['evidence_expected_total']) * 100
    log(f"Evidence 命中: {audit_summary['evidence_hit_total']}/{audit_summary['evidence_expected_total']} ({evidence_rate:.1f}%)")
    
    log(f"有效回答: {audit_summary['has_answer']}/{audit_summary['total']} ({audit_summary['has_answer']/audit_summary['total']*100:.1f}%)")
    log(f"信息不足回答: {audit_summary['insufficient_responses']}/{audit_summary['total']} ({audit_summary['insufficient_responses']/audit_summary['total']*100:.1f}%)")
    
    # 新增：Fact 诊断信息
    log("-" * 50)
    log("Fact 诊断信息:")
    log(f"  检索到 Fact: {audit_summary['fact_count_total']} 条")
    log(f"  检索到 Event: {audit_summary['event_count_total']} 条")
    fact_derived_rate = audit_summary['fact_derived_hits_total'] / max(1, audit_summary['evidence_expected_total']) * 100
    log(f"  Fact 派生命中: {audit_summary['fact_derived_hits_total']}/{audit_summary['evidence_expected_total']} ({fact_derived_rate:.1f}%)")
    if audit_summary['fact_types']:
        log(f"  Fact 类型分布: {audit_summary['fact_types']}")
    if audit_summary['fact_sources']:
        log(f"  Evidence 来源: {audit_summary['fact_sources']}")
    
    if audit_summary["judge_issues"]:
        log(f"Judge 评分问题: {len(audit_summary['judge_issues'])} 个", "WARN")
        for issue in audit_summary["judge_issues"][:5]:
            log(f"  - {issue}", "WARN")
    else:
        log("Judge 评分问题: 0 个", "OK")
    
    log("-" * 50)
    log("聚合指标:")
    for k, v in sorted(aggregated.items()):
        if isinstance(v, float):
            log(f"  {k}: {v:.4f}")
        else:
            log(f"  {k}: {v}")
    
    # 保存结果
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        
        results_path = output_dir / "benchmark_results.json"
        with results_path.open("w") as f:
            json.dump({
                "timestamp": datetime.now().isoformat(),
                "summary": {
                    "total_queries": len(queries),
                    "audit_summary": audit_summary,
                    "aggregated_metrics": aggregated,
                },
                "results": results,
            }, f, indent=2, ensure_ascii=False, default=str)
        log(f"结果已保存: {results_path}", "OK")
        
        # 保存 CSV 摘要
        csv_path = output_dir / "summary.csv"
        with csv_path.open("w") as f:
            f.write("metric,value\n")
            for k, v in sorted(aggregated.items()):
                f.write(f"{k},{v}\n")
        log(f"摘要已保存: {csv_path}", "OK")
    
    return {
        "results": results,
        "aggregated": aggregated,
        "audit_summary": audit_summary,
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark with audit logging")
    parser.add_argument("--count", type=int, default=50, help="Number of queries to test")
    parser.add_argument("--enable-judge", action="store_true", help="Enable LLM Judge")
    parser.add_argument("--output-dir", type=str, default="benchmark/outputs/audit_run", help="Output directory")
    parser.add_argument("--concurrency", type=int, default=4, help="Number of concurrent queries to run")
    parser.add_argument("--queries", type=str, default="benchmark/datasets/converted/unified/queries_unified.jsonl",
                        help="Path to queries file")
    parser.add_argument("--enable-rerank", action="store_true", help="Enable LLM rerank for candidates")
    parser.add_argument("--rerank-top-n", type=int, default=15, help="Number of candidates to rerank")
    
    args = parser.parse_args()
    
    log("=" * 70)
    log("Benchmark 系统审计运行")
    log("=" * 70)
    
    # 1. 加载查询
    queries_path = Path(args.queries)
    log(f"加载查询: {queries_path}")
    queries = load_queries(queries_path, limit=args.count)
    log(f"已加载 {len(queries)} 条查询 (从 1986 条中采样)", "OK")
    
    # 2. 创建 Adapter
    log("创建 Adapter...")
    adapter_options = {
        "base_url": "http://localhost:8000",
        "tenant_id": "locomo_bench",
        "timeout": 30.0,
        "max_rounds": 2,
        "planner": {
            "backend": "dashscope",
            "api_key": "sk-9cf87146700641cb80564612af7b1733",
            "model": "qwen-turbo",
            "temperature": 0.0,
            "max_tokens": 1024,
        },
        "qa": {
            "backend": "dashscope",
            "api_key": "sk-9cf87146700641cb80564612af7b1733",
            "model": "qwen-turbo",
            "temperature": 0.0,
            "max_tokens": 1024,
        },
    }
    
    # Rerank 配置（默认不启用，保持向后兼容）
    if args.enable_rerank:
        adapter_options["rerank"] = {
            "enabled": True,
            "model": "llm",
            "top_n": args.rerank_top_n,
            "weight_base": 0.3,
            "weight_rerank": 0.6,
            "weight_type": 0.1,
        }
        log(f"启用 LLM Rerank (top_n={args.rerank_top_n})")
    
    adapter = build_adapter(adapter_options)
    log("Adapter 创建完成", "OK")
    
    # 3. 创建 Judge（使用 OpenRouter，API Key 从 memory.config.yaml 或环境变量读取）
    judge = None
    if args.enable_judge:
        log("创建 LLM Judge...")
        or_key = ""
        try:
            from modules.memory.application.config import load_memory_config

            mem_cfg = load_memory_config()
            emb_cfg = (
                (mem_cfg.get("memory", {}) or {})
                .get("vector_store", {})
                .get("embedding", {})
            ) or {}
            or_key = emb_cfg.get("api_key") or os.environ.get("OPENROUTER_API_KEY", "")
        except Exception:
            or_key = os.environ.get("OPENROUTER_API_KEY", "")

        judge_model = os.environ.get("OPENROUTER_JUDGE_MODEL") or os.environ.get("OPENROUTER_MODEL") or "openai/gpt-4o-mini"

        judge_config = JudgeConfig(
            backend="openrouter",
            model=judge_model,
            api_key=or_key,
            temperature=0.0,
        )
        judge = LLMJudge(judge_config)
        log("LLM Judge 创建完成", "OK")
    
    # 4. 运行 Benchmark
    output_dir = Path(args.output_dir)
    result = run_benchmark(adapter, queries, judge, output_dir, concurrency=args.concurrency)
    
    log("=" * 70)
    log("Benchmark 运行完成", "OK")
    log("=" * 70)
    
    return 0


if __name__ == "__main__":
    exit(main())
