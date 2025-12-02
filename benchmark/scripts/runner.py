"""
统一评测 runner（增强版）：
- 读取配置，加载数据集与查询
- 调用各系统适配器执行 ingest/retrieve/answer
- （可选）调用 LLM 裁判，按“事实性/时序一致性/完整性”返回打分
- 汇总检索结果与答案，生成易对比的 CSV 与可视化
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import importlib.util
import yaml
from litellm import completion

from benchmark.adapters.base import BenchmarkAdapter, Query


MATPLOTLIB_AVAILABLE = importlib.util.find_spec("matplotlib") is not None
if MATPLOTLIB_AVAILABLE:
    import matplotlib.pyplot as plt


def load_adapter(name: str, options: Dict[str, Any]) -> BenchmarkAdapter:
    module = importlib.import_module(f"benchmark.adapters.{name}")
    return module.build_adapter(options)


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _extract_answer_text(answer: Dict[str, Any]) -> str:
    if not answer:
        return ""
    for key in ("answer", "text", "response", "content"):
        if isinstance(answer, dict) and key in answer:
            return str(answer[key])
    return str(answer)


def _judge_answer(
    query: Query,
    answer: Dict[str, Any],
    ground_truth: Any,
    retrieval: Dict[str, Any],
    judge_cfg: Dict[str, Any],
) -> Optional[Dict[str, float]]:
    if not judge_cfg or ground_truth is None:
        return None

    answer_text = _extract_answer_text(answer)
    if not answer_text:
        return None

    retrieval_texts: List[str] = []
    for key in ("contexts", "documents", "evidence"):
        if isinstance(retrieval, dict) and key in retrieval and isinstance(retrieval[key], list):
            retrieval_texts.extend([str(item) for item in retrieval[key]])
    retrieval_excerpt = "\n".join(retrieval_texts[:4])

    prompt = f"""
你是 MOYAN 评测裁判，请按照“MOYAN_测评标准与方案”对答案进行 0~1 评分：
- factuality: 是否与给定参考答案一致，不编造事实。
- temporality: 是否遵守时间/顺序约束。
- completeness: 是否覆盖参考答案的关键信息。

返回 JSON，字段为 factuality, temporality, completeness，值在 [0,1]。

Query: {query.text}
Reference: {ground_truth}
Answer: {answer_text}
Evidence: {retrieval_excerpt}
"""

    messages = [
        {"role": "system", "content": "You are an impartial evaluation judge."},
        {"role": "user", "content": prompt},
    ]
    try:
        response = completion(
            model=judge_cfg.get("model", "gpt-4o"),
            messages=messages,
            max_tokens=judge_cfg.get("max_tokens", 512),
            temperature=judge_cfg.get("temperature", 0.0),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[judge] failed: {exc}")
        return None

    content = response.choices[0].message["content"] if response.choices else ""
    try:
        parsed = json.loads(content)
        return {
            "factuality": float(parsed.get("factuality", 0.0)),
            "temporality": float(parsed.get("temporality", 0.0)),
            "completeness": float(parsed.get("completeness", 0.0)),
        }
    except Exception as exc:  # noqa: BLE001
        print(f"[judge] parse error: {exc}; raw={content}")
    return None


def run_benchmark(
    adapter: BenchmarkAdapter,
    dataset_path: Path,
    queries_path: Path,
    judge_cfg: Optional[Dict[str, Any]] = None,
    benchmark_name: str | None = None,
) -> Dict[str, Any]:
    events = load_jsonl(dataset_path)
    adapter.ingest_events(events)

    queries_raw = load_jsonl(queries_path)
    queries = [
        Query(
            query_id=q.get("id") or q.get("query_id") or f"q_{i}",
            text=q.get("text", ""),
            task=q.get("task", "L1"),
            metadata=q.get("metadata") or {},
        )
        for i, q in enumerate(queries_raw)
    ]

    results = []
    for q, raw in zip(queries, queries_raw):
        retrieval = adapter.retrieve_raw(q)
        answer = adapter.answer(q)
        judgment = _judge_answer(
            query=q,
            answer=answer,
            ground_truth=raw.get("metadata", {}).get("ground_truth") if isinstance(raw, dict) else None,
            retrieval=retrieval,
            judge_cfg=judge_cfg or {},
        )
        results.append(
            {
                "benchmark": benchmark_name,
                "query_id": q.query_id,
                "task": q.task,
                "retrieval": retrieval,
                "answer": answer,
                "judgment": judgment,
            }
        )
    return {"adapter": adapter.name, "results": results}


def _write_json(output_dir: Path, filename: str, payload: Dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / filename).open("w") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _write_metrics_csv(rows: List[Dict[str, Any]], output_path: Path) -> None:
    if not rows:
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    headers = list(rows[0].keys())
    with output_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _plot_metrics(summary: List[Dict[str, Any]], output_path: Path) -> None:
    if not MATPLOTLIB_AVAILABLE or not summary:
        print("[plot] matplotlib not available; skipping plot generation")
        return

    systems = [row["system"] for row in summary]
    factuality = [row["factuality"] for row in summary]
    temporality = [row["temporality"] for row in summary]
    completeness = [row["completeness"] for row in summary]

    bar_width = 0.2
    indices = range(len(systems))

    plt.figure(figsize=(10, 5))
    plt.bar([i - bar_width for i in indices], factuality, width=bar_width, label="Factuality")
    plt.bar(indices, temporality, width=bar_width, label="Temporality")
    plt.bar([i + bar_width for i in indices], completeness, width=bar_width, label="Completeness")
    plt.xticks(list(indices), systems, rotation=15)
    plt.ylabel("Score (0-1)")
    plt.title("LLM Judge Scores")
    plt.legend()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()


def _summarize_judgments(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        system = row["system"]
        for key in ("factuality", "temporality", "completeness"):
            if row[key] is not None:
                grouped[system][key].append(row[key])

    summary: List[Dict[str, Any]] = []
    for system, metrics in grouped.items():
        summary.append(
            {
                "system": system,
                "factuality": statistics.mean(metrics.get("factuality", [0.0])),
                "temporality": statistics.mean(metrics.get("temporality", [0.0])),
                "completeness": statistics.mean(metrics.get("completeness", [0.0])),
            }
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run unified benchmark")
    parser.add_argument("--config", required=True, help="Path to config yaml")
    parser.add_argument("--override-output-dir", help="覆盖配置中的 output.dir，用于一键脚本")
    parser.add_argument("--skip-judge", action="store_true", help="跳过 LLM 裁判阶段")
    args = parser.parse_args()

    with Path(args.config).open() as f:
        cfg = yaml.safe_load(f)

    output_dir = Path(args.override_output_dir or cfg.get("output", {}).get("dir", "benchmark_outputs"))
    output_dir.mkdir(parents=True, exist_ok=True)

    adapters_cfg = {s["name"]: s for s in cfg.get("systems", [])}
    judge_cfg = None if args.skip_judge else cfg.get("judge")

    metrics_rows: List[Dict[str, Any]] = []

    for bench in cfg.get("benchmarks", []):
        dataset_path = Path(bench["dataset_path"])
        queries_path = Path(bench["queries_path"])

        for system_name in adapters_cfg:
            adapter_cfg = adapters_cfg[system_name]
            adapter = load_adapter(adapter_cfg["adapter"], adapter_cfg.get("options", {}))
            result = run_benchmark(
                adapter,
                dataset_path,
                queries_path,
                judge_cfg=judge_cfg,
                benchmark_name=bench.get("name"),
            )
            out_file = output_dir / f"{bench['name']}__{system_name}.json"
            _write_json(output_dir, out_file.name, result)

            for item in result["results"]:
                judgment = item.get("judgment") or {}
                metrics_rows.append(
                    {
                        "benchmark": bench.get("name"),
                        "system": system_name,
                        "query_id": item["query_id"],
                        "task": item.get("task"),
                        "factuality": judgment.get("factuality"),
                        "temporality": judgment.get("temporality"),
                        "completeness": judgment.get("completeness"),
                    }
                )

    if metrics_rows:
        metrics_path = output_dir / "metrics.csv"
        _write_metrics_csv(metrics_rows, metrics_path)
        summary = _summarize_judgments(metrics_rows)
        _write_metrics_csv(summary, output_dir / "summary.csv")
        _plot_metrics(summary, output_dir / "judge_scores.png")


if __name__ == "__main__":
    main()
