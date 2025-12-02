"""
统一评测 runner：
- 读取配置，加载数据集与查询
- 调用各系统适配器执行 ingest/retrieve/answer
- 计算离线指标（无需外部 LLM），输出可复现的报告 JSON
"""

from __future__ import annotations

import argparse
import importlib
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

# 允许直接以脚本形式运行（python benchmark/scripts/runner.py）
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.adapters.base import BenchmarkAdapter, Query
from benchmark.evaluation import aggregate_metrics, compute_metrics


def load_adapter(name: str, options: Dict[str, Any]) -> BenchmarkAdapter:
    module = importlib.import_module(f"benchmark.adapters.{name}")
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
        )
        for i, q in enumerate(load_jsonl(queries_path))
    ]


def run_benchmark(adapter: BenchmarkAdapter, dataset_path: Path, queries_path: Path) -> Dict[str, Any]:
    events = load_jsonl(dataset_path)
    adapter.ingest_events(events)

    queries = build_queries(queries_path)

    results = []
    metric_records: List[Dict[str, float]] = []
    for query in queries:
        retrieval = adapter.retrieve_raw(query)
        answer = adapter.answer(query)
        metrics = compute_metrics(query, retrieval, answer)
        metric_records.append(metrics)
        results.append(
            {
                "query_id": query.query_id,
                "retrieval": retrieval,
                "answer": answer,
                "metrics": metrics,
            }
        )
    return {
        "adapter": adapter.name,
        "results": results,
        "aggregate": aggregate_metrics(metric_records),
    }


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
    args = parser.parse_args()

    cfg = load_config(Path(args.config))

    output_dir = Path(cfg.get("output", {}).get("dir", "benchmark_outputs"))
    output_dir.mkdir(parents=True, exist_ok=True)

    adapters_cfg = {s["name"]: s for s in cfg.get("systems", [])}

    summary_rows: list[dict[str, Any]] = []

    for bench in cfg.get("benchmarks", []):
        dataset_path = Path(bench["dataset_path"])
        queries_path = Path(bench["queries_path"])

        for system_name in adapters_cfg:
            adapter_cfg = adapters_cfg[system_name]
            adapter = load_adapter(adapter_cfg["adapter"], adapter_cfg.get("options", {}))
            result = run_benchmark(adapter, dataset_path, queries_path)
            out_file = output_dir / f"{bench['name']}__{system_name}.json"
            with out_file.open("w") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            for metric, value in result.get("aggregate", {}).items():
                summary_rows.append(
                    {
                        "benchmark": bench.get("name", ""),
                        "adapter": system_name,
                        "metric": metric,
                        "value": value,
                    }
                )

    summary_path = write_summary_csv(output_dir, summary_rows)
    plot_metrics(output_dir, summary_rows, cfg.get("output", {}).get("plot_metrics"))
    print(f"Wrote summary metrics to {summary_path}")


if __name__ == "__main__":
    main()
