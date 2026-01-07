#!/usr/bin/env python3
"""
LoCoMo 基准测试横向对比分析（重构版）

目标：
- 只使用两类可信来源的数据：
  1) 本仓库中 LoCoMo_System_QA 的实测结果（MOYAN）
  2) 公开文档中的已发布竞品分数（通过 benchmark.evaluation.ALL_PUBLISHED_SCORES）
- 避免对 Zep / Mem0 Graph 等未直接在 LoCoMo 上公布的数值做过度推断
- 提供简洁、可审计的对比图表和文本总结
"""

from __future__ import annotations

import csv
import json
import os
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np

# 中文字体
plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from benchmark.evaluation import ALL_PUBLISHED_SCORES  # type: ignore  # noqa: E402

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)

LOCOMO_JSON = os.path.join(OUTPUT_DIR, "LoCoMo_System_QA__moyan_memory_qa.json")
SUMMARY_CSV = os.path.join(OUTPUT_DIR, "summary.csv")


@dataclass
class SystemLoCoMoScores:
    name: str
    j_single: Optional[float] = None
    j_multi: Optional[float] = None
    j_temporal: Optional[float] = None
    latency_p95: Optional[float] = None
    tokens_per_query: Optional[float] = None


def _get_published_score(
    system_key: str,
    benchmark: str,
    metric: str,
) -> Optional[float]:
    scores = ALL_PUBLISHED_SCORES.get(system_key)
    if not scores:
        return None
    for s in scores.scores:
        if s.benchmark == benchmark and s.metric == metric:
            return float(s.value)
    return None


def load_moyan_locomo_scores() -> SystemLoCoMoScores:
    """从 LoCoMo_System_QA__moyan_memory_qa.json 和 summary.csv 解析 MOYAN 的 J-Score。"""

    with open(LOCOMO_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    per_task: Dict[str, List[float]] = {"L1": [], "L2": [], "L3": []}
    for r in data.get("results", []):
        task = r.get("task")
        js = r.get("j_score")
        if task in per_task and isinstance(js, dict):
            j_overall = js.get("j_overall")
            if isinstance(j_overall, (int, float)):
                per_task[task].append(float(j_overall))

    def _avg(task: str) -> Optional[float]:
        vals = per_task.get(task) or []
        if not vals:
            return None
        return 10.0 * sum(vals) / len(vals)  # 0–10 → 0–100

    # 从 summary.csv 读取整体 latency_ms
    latency_ms = None
    with open(SUMMARY_CSV, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if (
                row.get("benchmark") == "LoCoMo_System_QA"
                and row.get("adapter") == "moyan_memory_qa"
                and row.get("metric") == "latency_ms"
            ):
                latency_ms = float(row["value"])
                break

    return SystemLoCoMoScores(
        name="MOYAN Memory QA",
        j_single=_avg("L1"),
        j_multi=_avg("L3"),
        j_temporal=_avg("L2"),
        latency_p95=(latency_ms / 1000.0) if latency_ms is not None else None,
        # tokens_per_query 暂时留空，如后续有测量数据可补充
        tokens_per_query=None,
    )


def load_competitors() -> List[SystemLoCoMoScores]:
    """从 ALL_PUBLISHED_SCORES 构建竞品 LoCoMo 分数。"""

    systems: List[SystemLoCoMoScores] = []

    # Mem0
    systems.append(
        SystemLoCoMoScores(
            name="Mem0",
            j_single=_get_published_score("mem0", "LoCoMo", "j_score_single_hop"),
            j_multi=_get_published_score("mem0", "LoCoMo", "j_score_multi_hop"),
            j_temporal=_get_published_score("mem0", "LoCoMo", "j_score_temporal"),
            latency_p95=_get_published_score("mem0", "LoCoMo", "latency_p95"),
            tokens_per_query=_get_published_score("mem0", "LoCoMo", "tokens_per_query"),
        )
    )

    # OpenAI Memory
    systems.append(
        SystemLoCoMoScores(
            name="OpenAI Memory",
            j_single=_get_published_score("openai_memory", "LoCoMo", "j_score_single_hop"),
            j_multi=_get_published_score("openai_memory", "LoCoMo", "j_score_multi_hop"),
            j_temporal=_get_published_score("openai_memory", "LoCoMo", "j_score_temporal"),
            latency_p95=_get_published_score("openai_memory", "LoCoMo", "latency_p95"),
            tokens_per_query=_get_published_score(
                "openai_memory", "LoCoMo", "tokens_per_query"
            ),
        )
    )

    # LangMem
    systems.append(
        SystemLoCoMoScores(
            name="LangMem",
            j_single=_get_published_score("langmem", "LoCoMo", "j_score_single_hop"),
            j_multi=_get_published_score("langmem", "LoCoMo", "j_score_multi_hop"),
            j_temporal=_get_published_score("langmem", "LoCoMo", "j_score_temporal"),
            latency_p95=_get_published_score("langmem", "LoCoMo", "latency_p95"),
            tokens_per_query=_get_published_score("langmem", "LoCoMo", "tokens_per_query"),
        )
    )

    # Full Context baseline
    systems.append(
        SystemLoCoMoScores(
            name="Full Context",
            j_single=_get_published_score("full_context", "LoCoMo", "j_score_single_hop"),
            j_multi=None,
            j_temporal=None,
            latency_p95=_get_published_score("full_context", "LoCoMo", "latency_p95"),
            tokens_per_query=_get_published_score(
                "full_context", "LoCoMo", "tokens_per_query"
            ),
        )
    )

    return systems


def plot_jscore_comparison(moyan: SystemLoCoMoScores, competitors: List[SystemLoCoMoScores]) -> None:
    """按 L1/L3/L2 三个维度画柱状图。"""
    fig, axes = plt.subplots(1, 3, figsize=(15, 6))

    all_systems = [moyan] + competitors
    names = [s.name for s in all_systems]

    metrics = [
        ("Single-hop (L1)", "j_single"),
        ("Multi-hop (L3)", "j_multi"),
        ("Temporal (L2)", "j_temporal"),
    ]
    colors = ["#2ecc71", "#3498db", "#e74c3c", "#f39c12", "#95a5a6"]

    for idx, (title, attr) in enumerate(metrics):
        ax = axes[idx]
        values: List[float] = []
        labels: List[str] = []
        bar_colors: List[str] = []

        for i, s in enumerate(all_systems):
            v = getattr(s, attr)
            if v is None:
                continue
            labels.append(s.name)
            values.append(v)
            bar_colors.append(colors[i % len(colors)])

        x = np.arange(len(labels))
        bars = ax.bar(x, values, color=bar_colors, edgecolor="white", linewidth=1.5)

        for bar, val in zip(bars, values):
            ax.annotate(
                f"{val:.1f}",
                xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=10,
            )

        ax.set_title(title, fontsize=14, fontweight="bold")
        ax.set_ylabel("J-Score (0-100)", fontsize=12)
        ax.set_ylim(0, 100)
        ax.axhline(y=70, color="gray", linestyle="--", alpha=0.5)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=15)

    plt.suptitle("LoCoMo: MOYAN vs 已发布 LoCoMo 结果的系统级对比", fontsize=16, fontweight="bold", y=1.02)
    plt.tight_layout()
    out_path = os.path.join(IMAGES_DIR, "competitive_jscore.png")
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")


def plot_latency_accuracy_tradeoff(moyan: SystemLoCoMoScores, competitors: List[SystemLoCoMoScores]) -> None:
    """延迟 vs 平均 J-Score 权衡图。"""
    fig, ax = plt.subplots(figsize=(10, 7))

    def avg_j(s: SystemLoCoMoScores) -> Optional[float]:
        vals = [v for v in [s.j_single, s.j_multi, s.j_temporal] if v is not None]
        if not vals:
            return None
        return sum(vals) / len(vals)

    systems = [moyan] + competitors
    colors = ["#2ecc71", "#3498db", "#e74c3c", "#f39c12", "#95a5a6"]

    for i, s in enumerate(systems):
        if s.latency_p95 is None:
            continue
        acc = avg_j(s)
        if acc is None:
            continue
        ax.scatter(
            s.latency_p95,
            acc,
            s=220 if i == 0 else 160,
            c=colors[i % len(colors)],
            alpha=0.85,
            edgecolors="white",
            linewidth=2,
        )
        ax.annotate(
            s.name,
            (s.latency_p95, acc),
            textcoords="offset points",
            xytext=(8, 5),
            fontsize=10,
        )

    ax.set_xlabel("P95 Latency (seconds)", fontsize=12)
    ax.set_ylabel("Average J-Score (0-100)", fontsize=12)
    ax.set_title("LoCoMo: Accuracy–Latency Tradeoff", fontsize=14, fontweight="bold")
    ax.set_xlim(-0.5, 20)
    ax.set_ylim(30, 90)
    ax.grid(True, alpha=0.3)

    # 简单“理想区域”标记：< 3s 且 > 70 分
    ax.axhline(y=70, color="green", linestyle="--", alpha=0.4)
    ax.axvline(x=3, color="green", linestyle="--", alpha=0.4)
    ax.fill_between([0, 3], 70, 100, alpha=0.08, color="green")

    out_path = os.path.join(IMAGES_DIR, "latency_accuracy_tradeoff.png")
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")


def print_text_summary(moyan: SystemLoCoMoScores, competitors: List[SystemLoCoMoScores]) -> None:
    """在终端打印简洁的对比表。"""
    print("\n" + "=" * 60)
    print("LoCoMo System-Level QA — MOYAN vs Published Baselines")
    print("=" * 60)

    header = f"{'System':<18} {'L1':>8} {'L3':>8} {'L2':>8} {'P95 Lat(s)':>10}"
    print(header)
    print("-" * len(header))

    def row(s: SystemLoCoMoScores) -> str:
        def fmt(v: Optional[float]) -> str:
            return f"{v:5.1f}" if v is not None else "  N/A"

        return f"{s.name:<18} {fmt(s.j_single):>8} {fmt(s.j_multi):>8} {fmt(s.j_temporal):>8} {fmt(s.latency_p95):>10}"

    print(row(moyan))
    for s in competitors:
        print(row(s))

    print("\nNotes:")
    print("- MOYAN scores are computed from LoCoMo_System_QA__moyan_memory_qa.json (this repo).")
    print("- Competitor scores are taken from published LoCoMo benchmark results (see benchmark.evaluation.ALL_PUBLISHED_SCORES).")


def main() -> None:
    moyan = load_moyan_locomo_scores()
    competitors = load_competitors()

    plot_jscore_comparison(moyan, competitors)
    plot_latency_accuracy_tradeoff(moyan, competitors)
    print_text_summary(moyan, competitors)


if __name__ == "__main__":
    main()
