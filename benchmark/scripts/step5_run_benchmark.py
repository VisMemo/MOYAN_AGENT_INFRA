#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
"""
[Step 5: 运行 Benchmark - No Planner / 3-Way Search]

在不使用 Planner LLM 的前提下评测系统：
- 检索层：使用 moyan_memory_qa_adapter 的固定 3 路检索
  (search_facts + trace_references + search_events)
- 回答层：由 LLM QA 生成自然语言答案
- 评估层：使用同一套 LLM Judge 计算 J-Score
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

# 添加 repo 根目录到路径
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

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


def _collect_tkg_explain_utterance_ids(answer: dict | None) -> list[str]:
    """Collect IDs from answer.evidence_details[*].tkg_explain.utterances.

    These IDs are used as an auxiliary hit pool for evidence matching to avoid
    under-counting cases where retrieval explains a hit via utterance chain.
    """
    if not isinstance(answer, dict):
        return []

    out: list[str] = []
    seen: set[str] = set()

    def _add(v: object) -> None:
        s = str(v or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)

    details = answer.get("evidence_details") or []
    if not isinstance(details, list):
        return out

    for d in details:
        if not isinstance(d, dict):
            continue
        ex = d.get("tkg_explain")
        if not isinstance(ex, dict):
            continue
        utterances = ex.get("utterances") or []
        if not isinstance(utterances, list):
            continue
        for utt in utterances:
            if not isinstance(utt, dict):
                continue
            for key in ("id", "event_id", "tkg_event_id", "entry_id", "utterance_id"):
                _add(utt.get(key))
            md = utt.get("metadata")
            if isinstance(md, dict):
                for key in ("event_id", "tkg_event_id", "entry_id", "tkg_utterance_id"):
                    _add(md.get(key))
                ev_ids = md.get("tkg_event_ids")
                if isinstance(ev_ids, list):
                    for ev_id in ev_ids:
                        _add(ev_id)

    return out


def audit_retrieval(query: Query, retrieval: dict, q_data: dict, answer: dict = None) -> dict:
    """审计检索结果（与 V1 一致）
    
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
    
    # 检查 evidence 召回（命中池 = event_id + tkg_explain.utterances[*].id）
    retrieved_event_ids = [str(c.get("event_id", "") or "").strip() for c in candidates if str(c.get("event_id", "") or "").strip()]
    retrieved_hit_pool_ids = list(retrieved_event_ids)
    pool_seen = set(retrieved_hit_pool_ids)
    for extra_id in _collect_tkg_explain_utterance_ids(answer):
        if extra_id not in pool_seen:
            pool_seen.add(extra_id)
            retrieved_hit_pool_ids.append(extra_id)

    evidence_hits = []
    for eid in evidence_ids:
        hit = any(eid in rid for rid in retrieved_hit_pool_ids if rid)
        evidence_hits.append({"expected": eid, "found": hit})
    
    hit_count = sum(1 for h in evidence_hits if h["found"])
    hit_rate = hit_count / len(evidence_ids) if evidence_ids else 1.0
    
    # === Fact 诊断指标 ===
    fact_count = 0
    event_count = 0
    fact_types: dict[str, int] = {}
    fact_sources: dict[str, int] = {}
    fact_derived_event_ids = set()
    
    for ed in evidence_details_list:
        source = ed.get("source", "")
        fact_type = ed.get("fact_type")
        fact_id = ed.get("fact_id")
        event_id = ed.get("event_id", "")
        
        if source:
            fact_sources[source] = fact_sources.get(source, 0) + 1
        
        if fact_id or source == "fact_search":
            fact_count += 1
            if fact_type:
                fact_types[fact_type] = fact_types.get(fact_type, 0) + 1
            if event_id:
                fact_derived_event_ids.add(event_id)
        elif source in ("event_search", "trace_references"):
            event_count += 1
    
    fact_derived_hits = 0
    for eid in evidence_ids:
        if any(eid in feid for feid in fact_derived_event_ids):
            fact_derived_hits += 1
    
    return {
        "candidates_count": len(candidates),
        "evidence_ids_expected": len(evidence_ids),
        "evidence_hits": hit_count,
        "evidence_hit_rate": hit_rate,
        "top3_event_ids": retrieved_event_ids[:3],
        "evidence_details": evidence_hits,
        "fact_count": fact_count,
        "event_count": event_count,
        "fact_types": fact_types,
        "fact_sources": fact_sources,
        "fact_derived_hits": fact_derived_hits,
        "fact_derived_event_ids": list(fact_derived_event_ids)[:10],
    }


def audit_answer(answer: dict, q_data: dict) -> dict:
    """审计回答结果（与 V1 一致）"""
    answer_text = answer.get("answer", "")
    ground_truth = q_data.get("ground_truth", "")
    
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
    """审计 Judge 评分合理性（与 V1 一致）"""
    issues: list[str] = []
    
    j_overall = j_score.get("j_overall", 0)
    is_insufficient = answer_audit.get("is_insufficient_response", False)
    has_ground_truth = answer_audit.get("has_ground_truth", False)
    evidence_hit_rate = retrieval_audit.get("evidence_hit_rate", 0)
    
    if is_insufficient and has_ground_truth and j_overall > 5:
        issues.append(f"HIGH_SCORE_FOR_INSUFFICIENT: 回答'信息不足'但得分 {j_overall}/10")
    
    if evidence_hit_rate == 0 and j_score.get("j_factuality", 0) > 7:
        issues.append(f"HIGH_FACTUALITY_NO_EVIDENCE: 没有命中 evidence 但 factuality={j_score.get('j_factuality')}")
    
    if is_insufficient and j_score.get("j_completeness", 0) > 5:
        issues.append(f"HIGH_COMPLETENESS_FOR_INSUFFICIENT: 回答'信息不足'但 completeness={j_score.get('j_completeness')}")
    
    return {
        "score_reasonable": len(issues) == 0,
        "issues": issues,
    }


def run_benchmark(
    adapter,
    queries: list[dict],
    judge: LLMJudge | None = None,
    output_dir: Path | None = None,
    verbose: bool = True,
    concurrency: int = 1,
) -> dict:
    """运行 benchmark（V2，无 Planner，仅 3 路检索），结构与 V1 保持一致。"""

    from concurrent.futures import ThreadPoolExecutor, as_completed

    log("=" * 70)
    log("Benchmark V2 (No Planner / 3-Way Search) 运行开始")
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
            "fact_count_total": 0,
            "event_count_total": 0,
            "fact_derived_hits_total": 0,
            "fact_types": {},
            "fact_sources": {},
            "binary_correct": 0,
        }

        # 1. 回答（内部会做 3 路检索）
        t0 = time.perf_counter()
        try:
            answer = adapter.answer(query)
        except Exception as e:
            log(f"  回答失败: {e}", "ERROR")
            answer = {"answer": "", "evidence": []}

        # 2. 从 answer 的 evidence 构建 retrieval（实际使用的检索结果）
        evidence_ids = answer.get("evidence", [])
        evidence_details = answer.get("evidence_details", [])
        
        detail_map: dict[str, dict] = {}
        for d in evidence_details:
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

        # 3. 审计检索
        retrieval_audit = audit_retrieval(query, retrieval, q_data, answer=answer)
        if retrieval_audit["candidates_count"] > 0:
            local_audit["retrieval_success"] += 1
        local_audit["evidence_hit_total"] += retrieval_audit["evidence_hits"]
        local_audit["evidence_expected_total"] += retrieval_audit["evidence_ids_expected"]
        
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

        # 分离延迟：从 adapter.debug.plan 读取（若存在），不破坏其它 adapter
        plan_debug = (answer.get("debug") or {}).get("plan") if isinstance(answer, dict) else None
        retrieval_latency_ms = None
        qa_latency_ms = None
        adapter_total_latency_ms = None
        if isinstance(plan_debug, dict):
            retrieval_latency_ms = plan_debug.get("retrieval_latency_ms")
            qa_latency_ms = plan_debug.get("qa_latency_ms")
            adapter_total_latency_ms = plan_debug.get("total_latency_ms")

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

        # 5. 计算离线指标
        metrics = compute_metrics(query, retrieval, answer)
        metrics["latency_ms"] = latency_ms

        if metrics.get("has_answer", 0) > 0:
            local_audit["has_answer"] += 1

        # 6. LLM Judge 评分（仅使用二元 CORRECT/WRONG 作为硬指标）
        j_score: dict = {}
        judge_audit: dict = {}
        binary_label: str | None = None
        judge_latency_ms = None
        if judge:
            try:
                # 独立二元 Judge（Backboard 风格），只看 Question / Gold / Answer
                gold_answer = q_data.get("ground_truth", "")
                try:
                    j0 = time.perf_counter()
                    binary_res = judge.evaluate_binary(
                        question=query.text,
                        generated_answer=answer.get("answer", ""),
                        gold_answer=gold_answer,
                    )
                    judge_latency_ms = (time.perf_counter() - j0) * 1000
                    binary_label = binary_res.label
                    metrics["binary_correct"] = binary_res.score
                    local_audit["binary_correct"] = int(binary_res.score)
                    if verbose:
                        log(f"  Binary Judge: {binary_res.label} ({binary_res.reasoning})", "DEBUG")
                except Exception as be:
                    log(f"  Binary Judge 评分失败: {be}", "ERROR")
            except Exception as e:
                log(f"  Judge 评分失败: {e}", "ERROR")

        # 不再写入 j_* 软评分，后续只统计二元正确率
        if retrieval_latency_ms is not None:
            metrics["retrieval_latency_ms"] = float(retrieval_latency_ms)
        if qa_latency_ms is not None:
            metrics["qa_latency_ms"] = float(qa_latency_ms)
        if adapter_total_latency_ms is not None:
            metrics["adapter_total_latency_ms"] = float(adapter_total_latency_ms)
        if judge_latency_ms is not None:
            metrics["judge_latency_ms"] = float(judge_latency_ms)
        return idx, answer, metrics, local_audit, {"binary_label": binary_label}

    # 并发执行
    with ThreadPoolExecutor(max_workers=max(1, int(concurrency))) as executor:
        futures = [executor.submit(_process_one, item) for item in enumerate(queries)]
        for future in as_completed(futures):
            idx, answer, metrics, local_audit, judge_res = future.result()
            all_metrics.append(metrics)
            results.append({
                "query_id": queries[idx].get("query_id", ""),
                "task": queries[idx].get("task", ""),
                "question": queries[idx].get("text", ""),
                "answer": answer.get("answer", ""),
                "metrics": metrics,
                "audit": local_audit,
                "judge": {},  # 软 J-Score 已停用，保留占位
                "judge_binary": {"label": judge_res.get("binary_label")},
            })

    # 先按题型统计二元正确率（L1-L5）
    per_task_stats: dict[str, dict[str, float]] = {}
    for r in results:
        task = r.get("task") or "UNKNOWN"
        stats = per_task_stats.setdefault(task, {"total": 0.0, "correct": 0.0})
        stats["total"] += 1.0
        stats["correct"] += float(r["audit"].get("binary_correct", 0))

    # 聚合全局数值指标（包含 binary_correct 的整体平均值）
    aggregated = aggregate_metrics(all_metrics)

    # 计算每个 task 的正确率
    per_task_accuracy: dict[str, float] = {}
    for task, stats in per_task_stats.items():
        total = stats["total"] or 1.0
        per_task_accuracy[task] = stats["correct"] / total

    # 映射到 LoCoMo 官方四大类别
    per_category_accuracy = {
        "Multi-Hop": per_task_accuracy.get("L1", 0.0),
        "Temporal": per_task_accuracy.get("L2", 0.0),
        "Open-Domain": per_task_accuracy.get("L3", 0.0),
        "Single-Hop": per_task_accuracy.get("L4", 0.0),
        "Adversarial": per_task_accuracy.get("L5", 0.0),
    }

    # Official-style J-Overall（二元正确率）：四大核心维度取平均
    j_overall_binary = (
        per_category_accuracy["Single-Hop"]
        + per_category_accuracy["Multi-Hop"]
        + per_category_accuracy["Temporal"]
        + per_category_accuracy["Open-Domain"]
    ) / 4.0

    # Question-level overall excluding L5 (Adversarial)
    core_results = [r for r in results if (r.get("task") or "") != "L5"]
    core_total = len(core_results)
    core_correct = sum(r["audit"].get("binary_correct", 0) for r in core_results)
    binary_correct_core = core_correct / core_total if core_total else 0.0

    audit_summary = {
        "total": len(queries),
        "retrieval_success": sum(1 for r in results if r["audit"]["retrieval_success"] > 0),
        "evidence_hit_total": sum(r["audit"]["evidence_hit_total"] for r in results),
        "evidence_expected_total": sum(r["audit"]["evidence_expected_total"] for r in results),
        "has_answer": sum(r["audit"]["has_answer"] for r in results),
        "insufficient_responses": sum(r["audit"]["insufficient_responses"] for r in results),
        "judge_issues": [issue for r in results for issue in r["audit"]["judge_issues"]],
        "fact_count_total": sum(r["audit"]["fact_count_total"] for r in results),
        "event_count_total": sum(r["audit"]["event_count_total"] for r in results),
        "fact_derived_hits_total": sum(r["audit"]["fact_derived_hits_total"] for r in results),
        "fact_types": {},
        "fact_sources": {},
        "binary_correct_count": sum(r["audit"].get("binary_correct", 0) for r in results),
        "binary_correct_core": binary_correct_core,
        "per_task_accuracy": per_task_accuracy,
        "per_category_accuracy": per_category_accuracy,
        "j_overall_binary": j_overall_binary,
    }

    for r in results:
        for ft, cnt in r["audit"]["fact_types"].items():
            audit_summary["fact_types"][ft] = audit_summary["fact_types"].get(ft, 0) + cnt
        for src, cnt in r["audit"]["fact_sources"].items():
            audit_summary["fact_sources"][src] = audit_summary["fact_sources"].get(src, 0) + cnt

    log("=" * 70)
    log("V2 Benchmark 总结（No Planner / 3-Way Search）")
    log("=" * 70)
    log(f"总查询数: {audit_summary['total']}")
    log(f"检索成功: {audit_summary['retrieval_success']}/{audit_summary['total']}")
    log(f"Evidence 命中: {audit_summary['evidence_hit_total']}/{audit_summary['evidence_expected_total']}")
    log(f"有回答: {audit_summary['has_answer']}/{audit_summary['total']}")
    log(f"信息不足回答: {audit_summary['insufficient_responses']}/{audit_summary['total']}")
    if audit_summary["total"] > 0:
        log(f"二元评估 - 正确: {audit_summary['binary_correct_count']}/{audit_summary['total']} "
            f"({audit_summary['binary_correct_count'] / audit_summary['total']:.2%})")
        log(f"二元评估（排除 L5）: {audit_summary['binary_correct_core'] * 100:.2f}%")
        log(f"J-Overall (binary, LoCoMo style): {audit_summary['j_overall_binary'] * 100:.2f}%")
    
    log("-" * 50)
    log("聚合指标:")
    for k, v in sorted(aggregated.items()):
        if isinstance(v, float):
            log(f"  {k}: {v:.4f}")
        else:
            log(f"  {k}: {v}")

    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        # JSON 结果（与 V1 对齐，只是文件名加上 v2 区分）
        results_path = output_dir / "benchmark_results_v2.json"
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
        
        # CSV 摘要：聚合指标 + 按任务/类别的二元正确率 + J-Overall（二元）
        csv_path = output_dir / "summary.csv"
        with csv_path.open("w") as f:
            f.write("metric,value\n")
            # 先写聚合数值指标（包含 binary_correct 全局平均）
            for k, v in sorted(aggregated.items()):
                f.write(f"{k},{v}\n")
            # 按任务（L1-L5）写入二元正确率
            for task in sorted(per_task_accuracy.keys()):
                f.write(f"binary_{task},{per_task_accuracy[task]}\n")
            # 按官方类别写入二元正确率
            for cat, acc in per_category_accuracy.items():
                f.write(f"binary_{cat},{acc}\n")
            # 整体 J-Overall（二元正确率）
            f.write(f"binary_correct_core,{binary_correct_core}\n")
            f.write(f"j_overall_binary,{j_overall_binary}\n")
        log(f"摘要已保存: {csv_path}", "OK")
    
    return {
        "results": results,
        "aggregated": aggregated,
        "audit_summary": audit_summary,
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark V2 (No Planner / 3-Way Search)")
    parser.add_argument("--count", type=int, default=50, help="Number of queries to test")
    parser.add_argument("--enable-judge", action="store_true", help="Enable LLM Judge")
    parser.add_argument("--output-dir", type=str, default="benchmark/outputs/audit_run_v2", help="Output directory")
    parser.add_argument("--concurrency", type=int, default=4, help="Number of concurrent queries to run")
    parser.add_argument("--queries", type=str, default="benchmark/datasets/converted/unified/queries_unified.jsonl",
                        help="Path to queries file")
    parser.add_argument("--enable-rerank", action="store_true", help="Enable LLM rerank for candidates")
    parser.add_argument("--rerank-top-n", type=int, default=15, help="Number of candidates to rerank")
    
    args = parser.parse_args()
    
    log("=" * 70)
    log("Benchmark V2 系统审计运行（No Planner / 3-Way Search）")
    log("=" * 70)
    
    # 1. 加载查询
    queries_path = Path(args.queries)
    log(f"加载查询: {queries_path}")
    queries = load_queries(queries_path, limit=args.count)
    log(f"已加载 {len(queries)} 条查询 (从 1986 条中采样)", "OK")
    
    # 2. 创建 Adapter（使用 V2 工厂）
    log("创建 Adapter（无 Planner，固定 3 路检索）...")
    adapter_options: dict[str, Any] = {
        "base_url": "http://localhost:8000",
        "tenant_id": "locomo_bench",
        "timeout": 30.0,
        "max_rounds": 1,
        "qa": {
            "backend": "dashscope",
            "api_key": "sk-9cf87146700641cb80564612af7b1733",
            "model": "qwen-plus",
            "temperature": 0.0,
            "max_tokens": 1024,
        },
    }
    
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
    
    # 3. 创建 Judge（与 V1 相同：默认使用 OpenRouter）
    judge = None
    if args.enable_judge:
        log("创建 LLM Judge...")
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
    run_benchmark(adapter, queries, judge, output_dir, concurrency=args.concurrency)
    
    log("=" * 70)
    log("Benchmark 运行完成", "OK")
    log("=" * 70)
    
    return 0


if __name__ == "__main__":
    exit(main())
