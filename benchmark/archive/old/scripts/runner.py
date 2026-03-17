"""
统一评测 runner：
- 读取配置，加载数据集与查询
- 调用各系统适配器执行 ingest/retrieve/answer
- 计算离线指标（无需外部 LLM），输出可复现的报告 JSON
- 可选：启用 LLM-as-Judge 计算 J-Score（需配置 judge）
"""

from __future__ import annotations

import argparse
import importlib
import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# 允许直接以脚本形式运行（python benchmark/scripts/runner.py）
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.shared.adapters.base import BenchmarkAdapter, Query
from benchmark.shared.evaluation import aggregate_metrics, compute_metrics
from benchmark.shared.evaluation.llm_judge import LLMJudge, JudgeConfig, create_judge_from_env


def load_adapter(name: str, options: Dict[str, Any]) -> BenchmarkAdapter:
    module = importlib.import_module(f"benchmark.shared.adapters.{name}")
    return module.build_adapter(options)


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def load_config(path: Path) -> Dict[str, Any]:
    if path.suffix in {".json"}:
        return json.loads(path.read_text())
    if path.suffix in {".yaml", ".yml"}:
        import yaml

        return yaml.safe_load(path.read_text())
    raise ValueError(f"Unsupported config format: {path.suffix}")


def build_queries(queries_path: Path) -> List[Query]:
    return [
        Query(
            query_id=q.get("id") or q.get("query_id") or f"q_{i}",
            text=q.get("text", ""),
            task=q.get("task", "L1"),
            metadata=q.get("metadata"),
            filters=q.get("filters"),
            top_k=q.get("top_k"),
        )
        for i, q in enumerate(load_jsonl(queries_path))
    ]


def run_benchmark(
    adapter: BenchmarkAdapter,
    dataset_path: Path,
    queries_path: Path,
    judge: Optional[LLMJudge] = None,
    skip_ingest: bool = False,
) -> Dict[str, Any]:
    """
    执行一次完整的 benchmark 评测。
    
    Args:
        adapter: 被测系统的适配器
        dataset_path: 事件数据集路径 (JSONL)
        queries_path: 查询集路径 (JSONL)
        judge: 可选的 LLM-as-Judge 实例，启用后会计算 J-Score
        skip_ingest: 是否跳过数据导入（适用于已导入数据的场景）
        
    Returns:
        包含 results, aggregate, 及可选 j_score_aggregate 的字典
    """
    if not skip_ingest:
        events = load_jsonl(dataset_path)
        adapter.ingest_events(events)
        time.sleep(2)  # Wait for indexing
    else:
        print("Skipping ingest (--skip-ingest flag)")
        time.sleep(0.5)

    queries = build_queries(queries_path)
    queries_raw = load_jsonl(queries_path)  # 保留原始数据以获取 ground_truth
    
    # 构建 ground_truth 映射（支持多种格式）
    query_ground_truth = {}
    for i, q in enumerate(queries_raw):
        qid = q.get("id") or q.get("query_id") or f"q_{i}"
        metadata = q.get("metadata") or {}
        # 尝试多种位置获取 ground_truth，并兼容 expected_answer/answer
        candidates = [
            q.get("ground_truth"),
            metadata.get("ground_truth"),
            metadata.get("expected_answer"),
            q.get("expected_answer"),
            metadata.get("answer"),
            q.get("answer"),
        ]
        gt = next((c for c in candidates if c not in (None, "")), "")
        if isinstance(gt, (list, tuple)):
            gt = "\n".join(str(item) for item in gt)
        elif not isinstance(gt, str):
            gt = str(gt) if gt is not None else ""
        query_ground_truth[qid] = gt

    results = []
    metric_records: List[Dict[str, float]] = []
    j_score_records: List[Dict[str, float]] = []
    
    for query in queries:
        # 计时
        t0 = time.perf_counter()
        retrieval = adapter.retrieve_raw(query)
        answer = adapter.answer(query)
        latency_ms = (time.perf_counter() - t0) * 1000
        
        # 离线指标
        metrics = compute_metrics(query, retrieval, answer)
        metrics["latency_ms"] = latency_ms
        metric_records.append(metrics)
        
        result_entry = {
            "query_id": query.query_id,
            "task": query.task,
            "retrieval": retrieval,
            "answer": answer,
            "metrics": metrics,
        }
        
        # J-Score（可选）
        if judge is not None:
            ground_truth = query_ground_truth.get(query.query_id, "")
            j_score = judge.evaluate(
                query=query.text,
                answer=answer.get("answer", ""),
                evidence=[str(e) for e in answer.get("evidence", [])],
                ground_truth=ground_truth,
                task=query.task,
            )
            # 兼容性处理：若缺少 to_dict，则用 dataclasses.asdict
            try:
                j_dict = j_score.to_dict()  # type: ignore[attr-defined]
            except AttributeError:
                from dataclasses import asdict
                j_dict = asdict(j_score)
            result_entry["j_score"] = j_dict
            j_score_records.append(j_dict)
        
        results.append(result_entry)
    
    output = {
        "adapter": adapter.name,
        "results": results,
        "aggregate": aggregate_metrics(metric_records),
    }
    
    # J-Score 聚合
    if j_score_records:
        j_agg: Dict[str, float] = {}
        # 自动聚合所有数值型字段
        numeric_keys = {k for r in j_score_records for k, v in r.items() if isinstance(v, (int, float))}
        for key in sorted(numeric_keys):
            values = [float(r[key]) for r in j_score_records if key in r]
            if values:
                j_agg[f"{key}_mean"] = sum(values) / len(values)
        output["j_score_aggregate"] = j_agg
    
    return output


def write_summary_csv(output_dir: Path, rows: list[dict[str, Any]]) -> Path:
    summary_path = output_dir / "summary.csv"
    if not rows:
        summary_path.write_text("")
        return summary_path

    fieldnames = ["benchmark", "adapter", "metric", "value"]
    with summary_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return summary_path


def plot_metrics(output_dir: Path, rows: list[dict[str, Any]], metrics: list[str] | None) -> None:
    if not metrics:
        return
    try:
        import matplotlib.pyplot as plt
    except Exception:
        return

    by_metric: dict[str, dict[str, list[tuple[str, float]]]] = {}
    for row in rows:
        metric = row.get("metric")
        if metric not in metrics:
            continue
        bench = row.get("benchmark", "")
        adapter = row.get("adapter", "")
        value = float(row.get("value", 0.0))
        by_metric.setdefault(metric, {}).setdefault(bench, []).append((adapter, value))

    for metric, bench_map in by_metric.items():
        for bench, pairs in bench_map.items():
            adapters, values = zip(*sorted(pairs, key=lambda p: p[0])) if pairs else ([], [])
            fig, ax = plt.subplots(figsize=(6, 4))
            ax.bar(adapters, values, color="#4C6EF5")
            ax.set_title(f"{metric} — {bench}")
            ax.set_ylim(0, 1)
            ax.set_ylabel(metric)
            ax.set_xlabel("Adapter")
            plt.xticks(rotation=20)
            fig.tight_layout()
            fig_path = output_dir / f"{bench}__{metric}.png"
            fig.savefig(fig_path)
            plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run unified benchmark")
    parser.add_argument("--config", required=True, help="Path to config yaml/json")
    parser.add_argument("--enable-judge", action="store_true", help="Enable LLM-as-Judge (J-Score)")
    parser.add_argument("--skip-ingest", action="store_true", help="Skip data ingestion (use when data is already loaded)")
    args = parser.parse_args()

    cfg = load_config(Path(args.config))

    output_dir = Path(cfg.get("output", {}).get("dir", "benchmark_outputs"))
    output_dir.mkdir(parents=True, exist_ok=True)

    adapters_cfg = {s["name"]: s for s in cfg.get("systems", [])}
    
    # 初始化 LLM Judge（可选）
    judge: Optional[LLMJudge] = None
    judge_cfg = cfg.get("judge")
    if args.enable_judge or judge_cfg:
        if judge_cfg:
            # 从配置文件加载
            judge = LLMJudge(JudgeConfig(
                backend=judge_cfg.get("provider", "openai"),
                model=judge_cfg.get("model", "gpt-4o-mini"),
                api_key=judge_cfg.get("api_key") or os.environ.get("OPENAI_API_KEY", ""),
                base_url=judge_cfg.get("base_url"),
                temperature=judge_cfg.get("temperature", 0.0),
            ))
        else:
            # 从环境变量自动检测
            judge = create_judge_from_env()
        if judge:
            print(f"✓ LLM-as-Judge enabled: {judge.config.backend}/{judge.config.model}")

    summary_rows: list[dict[str, Any]] = []

    for bench in cfg.get("benchmarks", []):
        dataset_path = Path(bench["dataset_path"])
        queries_path = Path(bench["queries_path"])
        bench_name = bench.get("name", dataset_path.stem)

        for system_name in adapters_cfg:
            adapter_cfg = adapters_cfg[system_name]
            adapter = load_adapter(adapter_cfg["adapter"], adapter_cfg.get("options", {}))
            
            print(f"Running {bench_name} on {system_name}...")
            result = run_benchmark(adapter, dataset_path, queries_path, judge=judge, skip_ingest=args.skip_ingest)
            
            out_file = output_dir / f"{bench_name}__{system_name}.json"
            with out_file.open("w") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            # 离线指标
            for metric, value in result.get("aggregate", {}).items():
                summary_rows.append(
                    {
                        "benchmark": bench_name,
                        "adapter": system_name,
                        "metric": metric,
                        "value": value,
                    }
                )
            
            # J-Score 指标
            for metric, value in result.get("j_score_aggregate", {}).items():
                summary_rows.append(
                    {
                        "benchmark": bench_name,
                        "adapter": system_name,
                        "metric": metric,
                        "value": value,
                    }
                )

    summary_path = write_summary_csv(output_dir, summary_rows)
    plot_metrics(output_dir, summary_rows, cfg.get("output", {}).get("plot_metrics"))
    print(f"✓ Wrote summary metrics to {summary_path}")


if __name__ == "__main__":
    main()
