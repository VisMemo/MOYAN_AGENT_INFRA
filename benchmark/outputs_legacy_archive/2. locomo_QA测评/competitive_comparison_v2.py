#!/usr/bin/env python3
"""
LoCoMo 基准测试横向对比分析（基于最新调研数据的扩展版）

数据来源：
- MOYAN：本仓库实际跑出的 LoCoMo_System_QA 结果（J-Score 0–10 → 0–100）
- 竞品：你最新整理并核查过的 LoCoMo J-Score / P95 Latency / Token 数据

注意：
- 本脚本不会覆盖旧版图片，而是生成带 `_v2` 后缀的新图。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List, Optional

import matplotlib.pyplot as plt
import numpy as np

# 字体设置
plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)


@dataclass
class SystemScores:
    name: str
    j_single: float          # L1
    j_multi: float           # L3
    j_temporal: float        # L2
    latency_p95: float       # seconds
    tokens_per_query: Optional[float] = None

    @property
    def j_mean(self) -> float:
        return (self.j_single + self.j_multi + self.j_temporal) / 3.0


def load_systems() -> List[SystemScores]:
    """按照你提供的最新表格，构建对比数据（全部转换为 0–100 百分制）。"""

    systems: List[SystemScores] = []

    # MOYAN（来自当前 repo 实测结果）
    systems.append(
        SystemScores(
            name="MOYAN",
            j_single=78.1,
            j_multi=72.7,
            j_temporal=67.8,
            latency_p95=2.79,
            tokens_per_query=2000.0,
        )
    )

    # 以下基于你最新调研的 J-Score（0–1 → ×100）

    systems.append(
        SystemScores(
            name="Mem0",
            j_single=0.6713 * 100,
            j_multi=0.5115 * 100,
            j_temporal=0.5551 * 100,
            latency_p95=1.40,
            tokens_per_query=2000.0,
        )
    )

    systems.append(
        SystemScores(
            name="Mem0g",
            j_single=0.6571 * 100,
            j_multi=0.4719 * 100,
            j_temporal=0.5810 * 100,
            latency_p95=2.59,  # est.
            tokens_per_query=4000.0,
        )
    )

    systems.append(
        SystemScores(
            name="Zep",
            j_single=0.7411 * 100,
            j_multi=0.6604 * 100,
            j_temporal=0.5200 * 100,  # est.
            latency_p95=2.0,  # overall est.
            tokens_per_query=5000.0,
        )
    )

    systems.append(
        SystemScores(
            name="LangMem",
            j_single=0.6223 * 100,
            j_multi=0.4792 * 100,
            j_temporal=0.4800 * 100,
            latency_p95=59.82,
            tokens_per_query=130.0,
        )
    )

    systems.append(
        SystemScores(
            name="OpenAI",
            j_single=0.6379 * 100,
            j_multi=0.4292 * 100,
            j_temporal=0.4600 * 100,
            latency_p95=0.90,
            tokens_per_query=5000.0,
        )
    )

    systems.append(
        SystemScores(
            name="MemGPT",
            j_single=0.48 * 100,
            j_multi=0.40 * 100,
            j_temporal=0.44 * 100,
            latency_p95=4.40,
            tokens_per_query=2500.0,
        )
    )

    return systems


def plot_jscore_grouped(systems: List[SystemScores]) -> None:
    """按系统画 L1/L3/L2 分组柱状图。"""
    names = [s.name for s in systems]
    x = np.arange(len(systems))
    width = 0.22

    fig, ax = plt.subplots(figsize=(12, 7))

    l1_vals = [s.j_single for s in systems]
    l3_vals = [s.j_multi for s in systems]
    l2_vals = [s.j_temporal for s in systems]

    bars1 = ax.bar(x - width, l1_vals, width, label="L1 Single-hop", color="#3498db")
    bars2 = ax.bar(x, l3_vals, width, label="L3 Multi-hop", color="#9b59b6")
    bars3 = ax.bar(x + width, l2_vals, width, label="L2 Temporal", color="#e67e22")

    for bars in (bars1, bars2, bars3):
        for bar in bars:
            val = bar.get_height()
            ax.annotate(
                f"{val:.1f}",
                xy=(bar.get_x() + bar.get_width() / 2, val),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
                rotation=45,
            )

    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=20)
    ax.set_ylabel("J-Score (0–100)")
    ax.set_title("LoCoMo: 系统级 J-Score 在 L1/L3/L2 维度的比较（更新版）")
    ax.set_ylim(0, 100)
    ax.axhline(70, color="gray", linestyle="--", alpha=0.4)
    ax.legend()
    ax.grid(axis="y", alpha=0.2)

    out_path = os.path.join(IMAGES_DIR, "competitive_jscore_v2.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")


def plot_latency_accuracy_tradeoff(systems: List[SystemScores]) -> None:
    """延迟 vs 平均 J-Score 权衡图（含新系统）。"""
    fig, ax = plt.subplots(figsize=(10, 7))

    colors = {
        "MOYAN": "#2ecc71",
        "Mem0": "#3498db",
        "Mem0g": "#1abc9c",
        "Zep": "#9b59b6",
        "LangMem": "#f1c40f",
        "OpenAI": "#e74c3c",
        "MemGPT": "#e67e22",
    }

    for s in systems:
        avg = s.j_mean
        lat = s.latency_p95
        ax.scatter(
            lat,
            avg,
            s=260 if s.name == "MOYAN" else 180,
            c=colors.get(s.name, "#95a5a6"),
            alpha=0.85,
            edgecolors="white",
            linewidth=2,
        )
        ax.annotate(
            s.name,
            (lat, avg),
            textcoords="offset points",
            xytext=(8, 5),
            fontsize=9,
        )

    ax.set_xlabel("P95 Latency (seconds)")
    ax.set_ylabel("Average J-Score (0–100)")
    ax.set_title("LoCoMo: 延迟 vs 平均 J-Score（含最新调研系统）")
    ax.set_xlim(0, max(s.latency_p95 for s in systems) * 1.1)
    ax.set_ylim(40, 100)
    ax.grid(True, alpha=0.3)

    # 标注“理想区域”：<3s 且 >70 分
    ax.axhline(70, color="green", linestyle="--", alpha=0.4)
    ax.axvline(3, color="green", linestyle="--", alpha=0.4)
    ax.fill_between([0, 3], 70, 100, alpha=0.08, color="green")

    out_path = os.path.join(IMAGES_DIR, "latency_accuracy_tradeoff_v2.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")


def plot_ranked_dimension_bars(systems: List[SystemScores]) -> None:
    """按维度排序的水平条形图：L1 / L3 / L2。"""
    metrics = [
        ("ranked_L1_single_v2.png", "L1 Single-hop", "j_single"),
        ("ranked_L3_multi_v2.png", "L3 Multi-hop", "j_multi"),
        ("ranked_L2_temporal_v2.png", "L2 Temporal", "j_temporal"),
    ]

    for filename, title, attr in metrics:
        ordered = sorted(systems, key=lambda s: getattr(s, attr), reverse=True)
        names = [s.name for s in ordered]
        vals = [getattr(s, attr) for s in ordered]

        fig, ax = plt.subplots(figsize=(8, 5))
        y = np.arange(len(ordered))
        bars = ax.barh(y, vals, color="#3498db", edgecolor="white")

        for bar, val in zip(bars, vals):
            ax.annotate(
                f"{val:.1f}",
                xy=(val, bar.get_y() + bar.get_height() / 2),
                xytext=(5, 0),
                textcoords="offset points",
                va="center",
                fontsize=9,
            )

        ax.set_yticks(y)
        ax.set_yticklabels(names)
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.set_xlabel("J-Score (0–100)")
        ax.set_title(f"LoCoMo: {title} 排名（MOYAN vs 竞品）")
        ax.axvline(70, color="gray", linestyle="--", alpha=0.4)
        ax.grid(axis="x", alpha=0.2)

        out_path = os.path.join(IMAGES_DIR, filename)
        plt.tight_layout()
        plt.savefig(out_path, dpi=150, bbox_inches="tight")
        print(f"saved {out_path}")


def plot_tokens_vs_accuracy(systems: List[SystemScores]) -> None:
    """Token 消耗 vs 平均 J-Score 散点图。"""
    fig, ax = plt.subplots(figsize=(10, 7))

    colors = {
        "MOYAN": "#2ecc71",
        "Mem0": "#3498db",
        "Mem0g": "#1abc9c",
        "Zep": "#9b59b6",
        "LangMem": "#f1c40f",
        "OpenAI": "#e74c3c",
        "MemGPT": "#e67e22",
    }

    for s in systems:
        if s.tokens_per_query is None:
            continue
        avg = s.j_mean
        ax.scatter(
            s.tokens_per_query,
            avg,
            s=260 if s.name == "MOYAN" else 180,
            c=colors.get(s.name, "#95a5a6"),
            alpha=0.85,
            edgecolors="white",
            linewidth=2,
        )
        ax.annotate(
            s.name,
            (s.tokens_per_query, avg),
            textcoords="offset points",
            xytext=(8, 5),
            fontsize=9,
        )

    ax.set_xlabel("Tokens per query (approx.)")
    ax.set_ylabel("Average J-Score (0–100)")
    ax.set_title("LoCoMo: Token 消耗 vs 平均 J-Score（效率对比）")
    ax.grid(True, alpha=0.3)

    out_path = os.path.join(IMAGES_DIR, "tokens_vs_accuracy_v2.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")


def main() -> None:
    systems = load_systems()
    plot_jscore_grouped(systems)
    plot_latency_accuracy_tradeoff(systems)
    plot_ranked_dimension_bars(systems)
    plot_tokens_vs_accuracy(systems)


if __name__ == "__main__":
    main()
