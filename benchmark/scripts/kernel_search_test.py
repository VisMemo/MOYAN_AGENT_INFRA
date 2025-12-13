#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
"""
[Step 5-Kernel: 纯内核检索测试] 绕过 Planner/QA，直接测试 /search API 的召回能力

**职责**:
- 直接用 query.text 调用 /search API
- 计算 Evidence Recall（命中率）
- 不涉及任何 LLM 调用

**输入**: queries.jsonl
**输出**: kernel_search_results.json

**用法**:
    python scripts/step5_kernel_search_test.py \\
        --queries data/step1_events/conv26/queries.jsonl \\
        --output-dir outputs/kernel_test_v1 \\
        --topk 30

**对比**:
- step5_run_benchmark.py: [Planner LLM] → API → [QA LLM] → Answer
- step5_kernel_search_test.py: Query → /search → Evidence Recall (无 LLM)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import statistics

# 禁用代理
for key in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY']:
    os.environ.pop(key, None)

# 添加 benchmark 根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

import requests
from adapters.base import Query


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
        import random
        random.seed(42)
        queries = random.sample(queries, limit)
    
    return queries


class KernelSearchTester:
    """纯内核检索测试器 - 3 路并行检索
    
    基础内核架构（与 QA adapter 的基础层对齐）：
    1. search_facts: 检索 Fact 节点（semantic）- 独占
    2. trace_references: 从 Fact 回溯原始 Event - 独占
    3. search_events: 直接检索 Event 节点（episodic）- 补充
    
    仅测试「内核检索」能力，不调用高阶 API（timeline_summary / entity_event_anchor / speech_search），
    避免在 Recall 无收益的前提下放大延迟。
    """
    
    # 来源加权（Fact > 回溯 > Event）
    SOURCE_BOOST = {
        "fact_search": 2.0,           # 语义匹配度高，优先展示
        "reference_trace": 1.8,       # 通过 Fact 关联，相关性高
        "event_search": 1.0,          # 直接搜索 Event，可能有噪声
    }
    
    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        tenant_id: str = "locomo_bench",
        timeout: float = 30.0,
    ):
        self._base_url = base_url.rstrip("/")
        self._tenant_id = tenant_id
        self._timeout = timeout
    
    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json; charset=utf-8",
            "X-Tenant-ID": self._tenant_id,
        }
    
    def search_all(
        self,
        query: str,
        topk: int = 30,
        sample_id: str | None = None,
    ) -> tuple[list[dict], dict]:
        """3 路并行检索 + 加权融合（基础内核）
        
        1. search_facts: Fact（语义记忆）- 独占
        2. trace_references: Fact→Event 回溯 - 独占
        3. search_events: 直接搜索 Event - 补充
        
        Returns:
            tuple: (merged_results, stats)
        """
        stats = {
            "fact_count": 0,
            "reference_count": 0,
            "event_count": 0,
            "total_before_dedup": 0,
            "total_after_dedup": 0,
        }
        
        # 1) 搜 Fact（semantic, locomo_text_pipeline）- 独占
        fact_results = self.search_facts(query, topk, sample_id)
        stats["fact_count"] = len(fact_results)
        
        # 2) 从 Fact 回溯 Event - 独占
        ref_results = self.trace_references(fact_results, sample_id)
        stats["reference_count"] = len(ref_results)
        
        # 3) 直接搜索 Event（episodic）- 补充
        event_results = self.search_events(query, topk, sample_id)
        stats["event_count"] = len(event_results)
        
        # === 合并并加权 ===
        all_evidence = []
        
        for e in fact_results:
            e["_boost"] = self.SOURCE_BOOST.get("fact_search", 1.0)
            e["_final_score"] = (e.get("score") or 0) * e["_boost"]
            all_evidence.append(e)
        
        for e in ref_results:
            e["_boost"] = self.SOURCE_BOOST.get("reference_trace", 1.0)
            e["_final_score"] = (e.get("score") or 0) * e["_boost"]
            all_evidence.append(e)
        
        for e in event_results:
            e["_boost"] = self.SOURCE_BOOST.get("event_search", 1.0)
            e["_final_score"] = (e.get("score") or 0) * e["_boost"]
            all_evidence.append(e)
        
        stats["total_before_dedup"] = len(all_evidence)
        
        # === 去重（按 event_id）===
        seen = set()
        deduped = []
        for e in all_evidence:
            for eid in e.get("event_ids", []):
                if eid and eid not in seen:
                    deduped.append(e)
                    seen.add(eid)
                    break  # 只添加一次
        
        # 按加权分数排序
        deduped.sort(key=lambda x: x.get("_final_score", 0), reverse=True)
        
        stats["total_after_dedup"] = len(deduped)
        
        return deduped[:topk], stats
    
    def search_facts(
        self,
        query: str,
        topk: int = 30,
        sample_id: str | None = None,
    ) -> list[dict]:
        """检索 Fact 节点（semantic, locomo_text_pipeline）"""
        payload = {
            "query": query,
            "topk": topk,
            "expand_graph": False,
            "filters": {
                "memory_type": ["semantic"],
                "memory_domain": "dialog",
                "source": ["locomo_text_pipeline"],
            }
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"]["user_id"] = [user_id]
            payload["filters"]["user_match"] = "all"
        
        try:
            resp = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return self._extract_fact_hits(data.get("hits", []))
        except Exception as e:
            log(f"Search facts failed: {e}", "ERROR")
            return []
    
    def search_events(
        self,
        query: str,
        topk: int = 30,
        sample_id: str | None = None,
    ) -> list[dict]:
        """检索 Event 节点（episodic）"""
        payload = {
            "query": query,
            "topk": topk,
            "expand_graph": True,
            "filters": {
                "memory_type": ["episodic"],
                "memory_domain": "dialog",
            }
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"]["user_id"] = [user_id]
            payload["filters"]["user_match"] = "all"
        
        try:
            resp = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return self._extract_event_hits(data.get("hits", []))
        except Exception as e:
            log(f"Search events failed: {e}", "ERROR")
            return []
    
    def trace_references(
        self,
        fact_results: list[dict],
        sample_id: str | None = None,
    ) -> list[dict]:
        """从 Fact 的 source_turn_ids 回溯原始 Event
        
        与 adapter 一致：不依赖图边，直接使用 fact_results 中的 turn_ids
        """
        results = []
        seen = set()
        
        for f in fact_results:
            for eid in f.get("event_ids", []):
                if eid and eid not in seen:
                    results.append({
                        "event_ids": [eid],
                        "fact_id": f.get("fact_id", ""),
                        "fact_type": f.get("fact_type", ""),
                        "text": f.get("text", ""),
                        "score": f.get("score", 0) * 0.9,  # 回溯略降权
                        "source": "reference_trace",
                    })
                    seen.add(eid)
        
        return results
    
    def _extract_fact_hits(self, hits: list[dict]) -> list[dict]:
        """从 Fact 检索结果中提取 evidence（与 adapter 一致）"""
        results = []
        for hit in hits:
            entry = hit.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            
            sample_id = metadata.get("source_sample_id", "")
            turn_ids = metadata.get("source_turn_ids", [])
            
            # 从 source_turn_ids 生成 event_ids
            event_ids = []
            for tid in turn_ids:
                tid_normalized = tid.replace(":", "_")
                eid = f"{sample_id}_{tid_normalized}" if sample_id else tid_normalized
                event_ids.append(eid)
            
            if event_ids:
                results.append({
                    "event_ids": event_ids,
                    "fact_id": hit.get("id", ""),
                    "fact_type": metadata.get("fact_type", ""),
                    "text": contents[0] if contents else "",
                    "score": hit.get("score", 0),
                    "source": "fact_search",
                })
        
        return results
    
    def _extract_event_hits(self, hits: list[dict]) -> list[dict]:
        """从 Event 检索结果中提取 evidence"""
        results = []
        for hit in hits:
            entry = hit.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            
            # Event 节点的 ID 可能在 metadata.event_id 或 metadata.dia_id
            event_id = metadata.get("event_id") or metadata.get("dia_id") or hit.get("id", "")
            
            if event_id:
                results.append({
                    "event_ids": [event_id],
                    "text": contents[0] if contents else "",
                    "score": hit.get("score", 0),
                    "source": "event_search",
                })
        
        return results

    # ============ 高阶 API ============
    
    def call_timeline_summary(
        self,
        query: str,
        topk: int = 60,
        sample_id: str | None = None,
    ) -> list[dict]:
        """调用 /timeline_summary API（替代 search_events）"""
        payload = {
            "query": query,
            "topk_search": topk,
            "topk_per_segment": 3,
            "max_segments": 20,
            "include_semantic": True,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/timeline_summary",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            # 从时间线中提取 events
            results = []
            for event in data.get("events", []):
                for anchor in event.get("anchors", []):
                    entry_id = anchor.get("entry_id", "")
                    if entry_id:
                        results.append({
                            "event_ids": [entry_id],
                            "text": event.get("description", ""),
                            "score": anchor.get("score", 0),
                            "source": "timeline_summary",
                        })
            return results
        except Exception as e:
            log(f"Timeline summary failed: {e}", "ERROR")
            return []
    
    def call_entity_event_anchor(
        self,
        query: str,
        topk: int = 20,
        sample_id: str | None = None,
    ) -> list[dict]:
        """调用 /entity_event_anchor API"""
        # 从 query 中提取实体和动作
        entity = self._extract_entity(query)
        action = self._extract_action(query)
        
        if not entity:
            return []  # 没有实体，跳过
        
        payload = {
            "entity": entity,
            "action": action,
            "topk": topk,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/entity_event_anchor",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            # 从 triples 中提取 evidence
            results = []
            for triple in data.get("triples", []):
                for ev in triple.get("evidence", []):
                    entry_id = ev.get("entry_id", "")
                    if entry_id:
                        results.append({
                            "event_ids": [entry_id],
                            "text": "",
                            "score": ev.get("score", 0),
                            "source": "entity_anchor",
                        })
            return results
        except Exception as e:
            log(f"Entity anchor failed: {e}", "ERROR")
            return []
    
    def call_speech_search(
        self,
        query: str,
        topk: int = 20,
        sample_id: str | None = None,
    ) -> list[dict]:
        """调用 /speech_search API"""
        keywords = self._extract_keywords(query)
        
        if not keywords:
            return []  # 没有关键词，跳过
        
        payload = {
            "keywords": keywords,
            "topk": topk,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/speech_search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            # 从 utterances 中提取
            results = []
            for utt in data.get("utterances", []):
                entry_id = utt.get("entry_id", "")
                if entry_id:
                    results.append({
                        "event_ids": [entry_id],
                        "text": utt.get("text", ""),
                        "score": utt.get("score", 0),
                        "source": "speech_search",
                    })
            return results
        except Exception as e:
            log(f"Speech search failed: {e}", "ERROR")
            return []
    
    def _extract_entity(self, query: str) -> str:
        """从 query 中提取主要实体（简单规则）"""
        # 查找大写开头的词（人名等）
        words = query.split()
        stopwords = {"what", "when", "where", "who", "how", "which", "is", "was", "did", "does", "has", "have", "the", "a", "an", "to", "of"}
        for word in words:
            clean = word.strip("?,.'\"!").lower()
            if clean and clean not in stopwords:
                original = word.strip("?,.'\"!")
                if original and original[0].isupper():
                    return original
        return ""
    
    def _extract_action(self, query: str) -> str:
        """从 query 中提取动作（简单规则）"""
        # 查找常见动词
        action_words = ["go", "went", "read", "paint", "visit", "attend", "buy", "meet", "see", "take", "make", "do", "did"]
        query_lower = query.lower()
        for action in action_words:
            if action in query_lower:
                return action
        return ""
    
    def _extract_keywords(self, query: str) -> list[str]:
        """从 query 中提取关键词"""
        stopwords = {"what", "when", "where", "who", "how", "which", "is", "was", "did", "does", "has", "have", "the", "a", "an", "to", "of", "in", "for", "on", "with", "at", "by", "from", "that", "this", "it"}
        words = query.lower().replace("?", "").replace(".", "").split()
        return [w for w in words if w not in stopwords and len(w) > 2][:5]

    
    def compute_evidence_metrics(
        self,
        retrieved: list[dict],
        gold_evidence_ids: list[str],
    ) -> dict:
        """计算 evidence 级别的 recall 和 precision
        
        与 evaluation/metrics.py 保持相同的匹配逻辑：
        - Evidence Recall = gold_hits / gold_total
        - Evidence Precision = gold_hits / retrieved_total
        """
        if not gold_evidence_ids:
            return {
                "evidence_recall": 1.0,
                "evidence_precision": 1.0 if not retrieved else 0.0,
                "evidence_hits": 0,
                "evidence_expected": 0,
                "retrieved_count": len(retrieved),
                "hit_details": [],
            }
        
        # 收集所有检索到的 event_id（展平）
        retrieved_ids = []
        for r in retrieved:
            for eid in r.get("event_ids", []):
                retrieved_ids.append(eid)
        
        # 计算命中（与 metrics.py 相同的匹配逻辑）
        hit_details = []
        for gid in gold_evidence_ids:
            gid_normalized = gid.replace(":", "_")
            hit = False
            for rid in retrieved_ids:
                if not rid:
                    continue
                # 直接匹配或包含匹配（与 metrics.py 一致）
                if gid == rid or gid_normalized == rid or gid in rid or gid_normalized in rid:
                    hit = True
                    break
            hit_details.append({"expected": gid, "found": hit})
        
        hits = sum(1 for h in hit_details if h["found"])
        
        # Evidence Recall: 召回率
        evidence_recall = hits / len(gold_evidence_ids)
        
        # Evidence Precision: 检索精度（命中数 / 检索到的总数）
        evidence_precision = hits / len(retrieved_ids) if retrieved_ids else 0.0
        
        return {
            "evidence_recall": evidence_recall,
            "evidence_precision": evidence_precision,
            "evidence_hits": hits,
            "evidence_expected": len(gold_evidence_ids),
            "retrieved_count": len(retrieved_ids),
            "hit_details": hit_details,
        }


def run_kernel_test(
    tester: KernelSearchTester,
    queries: list[dict],
    topk: int = 30,
    output_dir: Path = None,
    verbose: bool = True,
) -> dict:
    """运行纯内核检索测试"""
    
    log("=" * 70)
    log("纯内核检索测试开始")
    log("=" * 70)
    log(f"查询数量: {len(queries)}")
    log(f"TopK: {topk}")
    
    results = []
    task_metrics = defaultdict(lambda: {"recalls": [], "precisions": [], "count": 0})
    all_recalls = []
    all_precisions = []
    total_hits = 0
    total_expected = 0
    total_retrieved = 0
    
    for idx, q_data in enumerate(queries):
        query_id = q_data.get("query_id", f"q_{idx}")
        query_text = q_data.get("text", "")
        task = q_data.get("task", "Unknown")
        evidence_ids = q_data.get("evidence_ids", [])
        sample_id = q_data.get("metadata", {}).get("sample_id")
        
        if verbose and idx % 10 == 0:
            log(f"[{idx+1}/{len(queries)}] Processing: {query_id} (Task: {task})", "DEBUG")
        
        # 3 路检索（Fact + Event + 回溯）
        t0 = time.perf_counter()
        retrieved, search_stats = tester.search_all(query_text, topk=topk, sample_id=sample_id)
        latency_ms = (time.perf_counter() - t0) * 1000
        
        # 计算 evidence 指标（recall + precision）
        metrics = tester.compute_evidence_metrics(retrieved, evidence_ids)
        
        # 统计
        task_metrics[task]["recalls"].append(metrics["evidence_recall"])
        task_metrics[task]["precisions"].append(metrics["evidence_precision"])
        task_metrics[task]["count"] += 1
        all_recalls.append(metrics["evidence_recall"])
        all_precisions.append(metrics["evidence_precision"])
        total_hits += metrics["evidence_hits"]
        total_expected += metrics["evidence_expected"]
        total_retrieved += metrics["retrieved_count"]
        
        results.append({
            "query_id": query_id,
            "task": task,
            "question": query_text,
            "evidence_ids": evidence_ids,
            "retrieved_count": metrics["retrieved_count"],
            "evidence_recall": metrics["evidence_recall"],
            "evidence_precision": metrics["evidence_precision"],
            "evidence_hits": metrics["evidence_hits"],
            "evidence_expected": metrics["evidence_expected"],
            "latency_ms": latency_ms,
            "search_stats": search_stats,  # 5 路检索统计
            "top3_retrieved": [
                {"text": r["text"][:100], "event_ids": r["event_ids"], "score": r.get("score", 0), "source": r.get("source", "")}
                for r in retrieved[:3]
            ],
        })
    
    # 汇总统计
    summary = {
        "total_queries": len(queries),
        "topk": topk,
        # Evidence Recall: 命中数 / 期望数
        "evidence_recall": total_hits / max(1, total_expected),
        # Evidence Precision: 命中数 / 检索数
        "evidence_precision": total_hits / max(1, total_retrieved),
        "evidence_hits": total_hits,
        "evidence_expected": total_expected,
        "evidence_retrieved": total_retrieved,
        "avg_recall": statistics.mean(all_recalls) if all_recalls else 0,
        "avg_precision": statistics.mean(all_precisions) if all_precisions else 0,
        "avg_latency_ms": statistics.mean([r["latency_ms"] for r in results]),
        "by_task": {},
    }
    
    for task, task_data in sorted(task_metrics.items()):
        summary["by_task"][task] = {
            "count": task_data["count"],
            "avg_recall": statistics.mean(task_data["recalls"]) if task_data["recalls"] else 0,
            "avg_precision": statistics.mean(task_data["precisions"]) if task_data["precisions"] else 0,
        }
    
    # 打印结果
    log("=" * 70)
    log("纯内核检索测试结果（3 路并行：Fact + 回溯 + Event）")
    log("=" * 70)
    log(f"Evidence Recall: {summary['evidence_recall']:.2%} ({summary['evidence_hits']}/{summary['evidence_expected']})")
    log(f"Evidence Precision: {summary['evidence_precision']:.2%} ({summary['evidence_hits']}/{summary['evidence_retrieved']})")
    log(f"Avg Latency: {summary['avg_latency_ms']:.1f}ms")
    log("-" * 50)
    log("By Task:")
    for task, task_summary in summary["by_task"].items():
        log(f"  {task}: Recall={task_summary['avg_recall']:.2%}, Precision={task_summary['avg_precision']:.2%} (n={task_summary['count']})")
    
    # 保存结果
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        
        results_path = output_dir / "kernel_search_results.json"
        with results_path.open("w") as f:
            json.dump({
                "timestamp": datetime.now().isoformat(),
                "config": {
                    "topk": topk,
                    "total_queries": len(queries),
                },
                "summary": summary,
                "results": results,
            }, f, indent=2, ensure_ascii=False)
        log(f"结果已保存: {results_path}", "OK")
    
    return {"summary": summary, "results": results}


def main():
    parser = argparse.ArgumentParser(description="Kernel Search Test - 纯内核检索测试")
    parser.add_argument("--count", type=int, default=50, help="Number of queries to test")
    parser.add_argument("--topk", type=int, default=30, help="Number of candidates to retrieve")
    parser.add_argument("--output-dir", type=str, default="benchmark/outputs/kernel_search_test", help="Output directory")
    parser.add_argument("--queries", type=str, default="benchmark/datasets/converted/unified/queries_unified.jsonl",
                        help="Path to queries file")
    parser.add_argument("--base-url", type=str, default="http://localhost:8000", help="MOYAN API base URL")
    parser.add_argument("--tenant-id", type=str, default="locomo_bench", help="Tenant ID")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")
    
    args = parser.parse_args()
    
    log("=" * 70)
    log("纯内核检索测试 - 绕过 Planner/QA LLM")
    log("=" * 70)
    
    # 1. 加载查询
    queries_path = Path(args.queries)
    log(f"加载查询: {queries_path}")
    queries = load_queries(queries_path, limit=args.count)
    log(f"已加载 {len(queries)} 条查询", "OK")
    
    # 2. 创建测试器
    tester = KernelSearchTester(
        base_url=args.base_url,
        tenant_id=args.tenant_id,
    )
    log(f"API Base URL: {args.base_url}", "OK")
    
    # 3. 运行测试
    output_dir = Path(args.output_dir)
    result = run_kernel_test(
        tester,
        queries,
        topk=args.topk,
        output_dir=output_dir,
        verbose=args.verbose,
    )
    
    log("=" * 70)
    log("测试完成", "OK")
    log("=" * 70)
    
    return 0


if __name__ == "__main__":
    exit(main())
