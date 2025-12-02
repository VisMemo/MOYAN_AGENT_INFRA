"""
统一评测 runner（骨架版）：
- 读取配置，加载数据集与查询
- 调用各系统适配器执行 ingest/retrieve/answer
- 汇总检索结果与答案，后续可扩展裁判与指标计算
"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
from typing import Any, Dict, List

import yaml

from benchmark.adapters.base import BenchmarkAdapter, Query


def load_adapter(name: str, options: Dict[str, Any]) -> BenchmarkAdapter:
    module = importlib.import_module(f"benchmark.adapters.{name}")
    return module.build_adapter(options)


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def run_benchmark(adapter: BenchmarkAdapter, dataset_path: Path, queries_path: Path) -> Dict[str, Any]:
    events = load_jsonl(dataset_path)
    adapter.ingest_events(events)

    queries = [
        Query(
            query_id=q.get("id") or q.get("query_id") or f"q_{i}",
            text=q.get("text", ""),
            task=q.get("task", "L1"),
            metadata=q.get("metadata"),
        )
        for i, q in enumerate(load_jsonl(queries_path))
    ]

    results = []
    for q in queries:
        retrieval = adapter.retrieve_raw(q)
        answer = adapter.answer(q)
        results.append({"query_id": q.query_id, "retrieval": retrieval, "answer": answer})
    return {"adapter": adapter.name, "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run unified benchmark (skeleton)")
    parser.add_argument("--config", required=True, help="Path to config yaml")
    args = parser.parse_args()

    with Path(args.config).open() as f:
        cfg = yaml.safe_load(f)

    output_dir = Path(cfg.get("output", {}).get("dir", "benchmark_outputs"))
    output_dir.mkdir(parents=True, exist_ok=True)

    adapters_cfg = {s["name"]: s for s in cfg.get("systems", [])}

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


if __name__ == "__main__":
    main()
