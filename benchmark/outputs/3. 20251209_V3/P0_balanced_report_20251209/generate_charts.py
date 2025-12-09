#!/usr/bin/env python3
"""
P0 Balanced Pipeline 横向竞品对比图表

生成:
1. 横向竞品对比 (J-Score)
2. 延迟 vs 准确率权衡图
3. 任务类型得分对比
4. 雷达图对比
"""

from __future__ import annotations

import os
import json
from dataclasses import dataclass
from typing import List, Optional
from collections import defaultdict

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
    j_overall: Optional[float] = None

    @property
    def j_mean(self) -> float:
        if self.j_overall:
            return self.j_overall
        return (self.j_single + self.j_multi + self.j_temporal) / 3.0


def load_moyan_scores() -> dict:
    """从 benchmark_results.json 加载 MOYAN 的分数"""
    results_path = os.path.join(OUTPUT_DIR, "benchmark_results.json")
    
    with open(results_path) as f:
        data = json.load(f)
    
    # 按 task 分组统计
    task_stats = defaultdict(list)
    
    for r in data["results"]:
        task = r.get("task", "unknown")
        j_score = r.get("j_score", {})
        if isinstance(j_score, dict):
            j = j_score.get("j_overall", 0)
        else:
            j = j_score
        if isinstance(j, (int, float)):
            task_stats[task].append(j * 10)
    
    avg = lambda lst: sum(lst)/len(lst) if lst else 0
    agg = data["summary"]["aggregated_metrics"]
    
    return {
        "L1": avg(task_stats["L1"]),
        "L2": avg(task_stats["L2"]),
        "L3": avg(task_stats["L3"]),
        "L4": avg(task_stats["L4"]),
        "L5": avg(task_stats["L5"]),
        "overall": agg["j_overall"] * 10,
        "latency": agg["latency_ms"] / 1000,
    }


def load_systems() -> List[SystemScores]:
    """构建对比数据（全部转换为 0-100 百分制）"""
    
    moyan_scores = load_moyan_scores()
    
    systems: List[SystemScores] = []

    # MOYAN Balanced（本次评测实测结果）
    systems.append(
        SystemScores(
            name="MOYAN",
            j_single=moyan_scores["L1"],
            j_multi=moyan_scores["L3"],
            j_temporal=moyan_scores["L2"],
            latency_p95=moyan_scores["latency"],
            j_overall=moyan_scores["overall"],
        )
    )

    # 竞品数据（来自 LoCoMo 公开报告）
    systems.append(
        SystemScores(
            name="Zep",
            j_single=74.1,
            j_multi=66.0,
            j_temporal=52.0,
            latency_p95=2.0,
            j_overall=64.0,
        )
    )

    systems.append(
        SystemScores(
            name="Mem0",
            j_single=67.1,
            j_multi=51.1,
            j_temporal=55.5,
            latency_p95=1.44,
            j_overall=57.9,
        )
    )

    systems.append(
        SystemScores(
            name="Mem0 Graph",
            j_single=65.7,
            j_multi=47.2,
            j_temporal=58.1,
            latency_p95=2.59,
            j_overall=57.0,
        )
    )

    systems.append(
        SystemScores(
            name="OpenAI",
            j_single=63.8,
            j_multi=42.9,
            j_temporal=46.0,
            latency_p95=0.89,
            j_overall=50.9,
        )
    )

    systems.append(
        SystemScores(
            name="LangMem",
            j_single=62.2,
            j_multi=47.9,
            j_temporal=48.0,
            latency_p95=59.82,
            j_overall=52.7,
        )
    )

    systems.append(
        SystemScores(
            name="MemGPT",
            j_single=48.0,
            j_multi=40.0,
            j_temporal=44.0,
            latency_p95=4.40,
            j_overall=44.0,
        )
    )

    return systems


def plot_jscore_grouped(systems: List[SystemScores]) -> None:
    """按系统画 L1/L3/L2 分组柱状图"""
    names = [s.name for s in systems]
    x = np.arange(len(systems))
    width = 0.22

    fig, ax = plt.subplots(figsize=(14, 7))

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
                fontsize=9,
                rotation=45,
            )

    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=15)
    ax.set_ylabel("J-Score (0-100)")
    ax.set_title("LoCoMo Benchmark: MOYAN vs 竞品 J-Score 对比")
    ax.set_ylim(0, 100)
    ax.axhline(70, color="gray", linestyle="--", alpha=0.4, label="70分基准线")
    ax.legend(loc="upper right")
    ax.grid(axis="y", alpha=0.2)

    out_path = os.path.join(IMAGES_DIR, "competitive_jscore.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_overall_comparison(systems: List[SystemScores]) -> None:
    """整体 J-Score 对比条形图"""
    
    # 按 overall 排序
    sorted_systems = sorted(systems, key=lambda s: s.j_overall or s.j_mean, reverse=True)
    
    fig, ax = plt.subplots(figsize=(10, 6))
    
    names = [s.name for s in sorted_systems]
    scores = [s.j_overall or s.j_mean for s in sorted_systems]
    colors = ["#2ecc71" if s.name == "MOYAN" else "#3498db" for s in sorted_systems]
    
    bars = ax.barh(names, scores, color=colors, edgecolor="white", linewidth=2)
    
    for bar, score in zip(bars, scores):
        ax.annotate(
            f"{score:.1f}",
            xy=(score + 1, bar.get_y() + bar.get_height() / 2),
            va="center",
            fontsize=11,
            fontweight="bold",
        )
    
    ax.set_xlabel("J-Overall Score (0-100)")
    ax.set_title("LoCoMo Benchmark: 整体得分排名")
    ax.set_xlim(0, 100)
    ax.axvline(70, color="gray", linestyle="--", alpha=0.4)
    ax.grid(axis="x", alpha=0.2)
    
    # 标注 MOYAN 领先
    moyan_score = next(s.j_overall for s in sorted_systems if s.name == "MOYAN")
    second_score = sorted([s.j_overall or s.j_mean for s in sorted_systems], reverse=True)[1]
    ax.annotate(
        f"领先第二名 {moyan_score - second_score:.1f} 分",
        xy=(moyan_score, 0),
        xytext=(moyan_score - 15, -0.8),
        fontsize=10,
        color="#27ae60",
        fontweight="bold",
    )
    
    out_path = os.path.join(IMAGES_DIR, "overall_ranking.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_latency_accuracy_tradeoff(systems: List[SystemScores]) -> None:
    """延迟 vs 平均 J-Score 权衡图"""
    fig, ax = plt.subplots(figsize=(10, 7))

    colors = {
        "MOYAN": "#2ecc71",
        "Mem0": "#3498db",
        "Mem0 Graph": "#1abc9c",
        "Zep": "#9b59b6",
        "LangMem": "#f1c40f",
        "OpenAI": "#e74c3c",
        "MemGPT": "#e67e22",
    }

    for s in systems:
        avg = s.j_overall or s.j_mean
        lat = s.latency_p95
        if lat > 10:  # LangMem 太慢，截断显示
            lat = 10
        ax.scatter(
            lat,
            avg,
            s=350 if s.name == "MOYAN" else 180,
            c=colors.get(s.name, "#95a5a6"),
            alpha=0.85,
            edgecolors="white",
            linewidth=2,
            marker="*" if s.name == "MOYAN" else "o",
        )
        offset = (8, 5) if s.name != "LangMem" else (8, -15)
        ax.annotate(
            s.name + (" (截断)" if s.name == "LangMem" else ""),
            (lat, avg),
            textcoords="offset points",
            xytext=offset,
            fontsize=10,
            fontweight="bold" if s.name == "MOYAN" else "normal",
        )

    ax.set_xlabel("P95 Latency (seconds)", fontsize=11)
    ax.set_ylabel("J-Overall Score (0-100)", fontsize=11)
    ax.set_title("LoCoMo: 延迟 vs 准确率权衡分析", fontsize=13)
    ax.set_xlim(0, 12)
    ax.set_ylim(35, 85)
    ax.grid(True, alpha=0.3)

    # 标注"理想区域"
    ax.axhline(60, color="green", linestyle="--", alpha=0.4)
    ax.axvline(5, color="green", linestyle="--", alpha=0.4)
    ax.fill_between([0, 5], 60, 85, alpha=0.08, color="green")
    ax.annotate("理想区域", xy=(2, 80), fontsize=10, color="green", alpha=0.7)

    out_path = os.path.join(IMAGES_DIR, "latency_accuracy_tradeoff.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_radar_chart(systems: List[SystemScores]) -> None:
    """雷达图对比 MOYAN vs Zep vs Mem0"""
    
    selected = ["MOYAN", "Zep", "Mem0"]
    selected_systems = [s for s in systems if s.name in selected]
    
    categories = ["L1 Single-hop", "L2 Temporal", "L3 Multi-hop"]
    N = len(categories)
    
    angles = [n / float(N) * 2 * np.pi for n in range(N)]
    angles += angles[:1]
    
    fig, ax = plt.subplots(figsize=(8, 8), subplot_kw=dict(polar=True))
    
    colors = {"MOYAN": "#2ecc71", "Zep": "#9b59b6", "Mem0": "#3498db"}
    
    for s in selected_systems:
        values = [s.j_single, s.j_temporal, s.j_multi]
        values += values[:1]
        
        ax.plot(angles, values, 'o-', linewidth=2, label=s.name, color=colors[s.name])
        ax.fill(angles, values, alpha=0.15, color=colors[s.name])
    
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(categories, fontsize=11)
    ax.set_ylim(0, 100)
    ax.set_title("MOYAN vs 竞品: 能力雷达图", fontsize=13, pad=20)
    ax.legend(loc="upper right", bbox_to_anchor=(1.2, 1.0))
    
    out_path = os.path.join(IMAGES_DIR, "competitive_radar.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_task_level_scores() -> None:
    """MOYAN 各任务类型得分条形图"""
    moyan_scores = load_moyan_scores()
    
    tasks = ["L1", "L2", "L3", "L4", "L5"]
    task_labels = {
        "L1": "事实查询",
        "L2": "时序推理", 
        "L3": "多跳推理",
        "L4": "偏好推理",
        "L5": "综合推理",
    }
    scores = [moyan_scores[t] for t in tasks]
    
    fig, ax = plt.subplots(figsize=(10, 6))
    
    colors = ["#3498db", "#e67e22", "#9b59b6", "#2ecc71", "#e74c3c"]
    bars = ax.bar(tasks, scores, color=colors, edgecolor="white", linewidth=2)
    
    for bar, score in zip(bars, scores):
        ax.annotate(
            f"{score:.1f}",
            xy=(bar.get_x() + bar.get_width() / 2, score),
            xytext=(0, 5),
            textcoords="offset points",
            ha="center",
            fontsize=12,
            fontweight="bold",
        )
    
    ax.set_ylabel("J-Score (0-100)", fontsize=11)
    ax.set_xlabel("Task Type", fontsize=11)
    ax.set_title("MOYAN: 各任务类型得分", fontsize=13)
    ax.set_ylim(0, 100)
    ax.axhline(70, color="gray", linestyle="--", alpha=0.5, label="70分基准线")
    ax.legend()
    ax.grid(axis="y", alpha=0.2)
    
    # 添加任务说明
    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim())
    ax2.set_xticks(range(len(tasks)))
    ax2.set_xticklabels([task_labels[t] for t in tasks], fontsize=9)
    
    out_path = os.path.join(IMAGES_DIR, "task_level_scores.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def main() -> None:
    print("Generating charts for MOYAN Balanced evaluation...")
    print(f"Output directory: {IMAGES_DIR}")
    print("-" * 50)
    
    systems = load_systems()
    
    plot_jscore_grouped(systems)
    plot_overall_comparison(systems)
    plot_latency_accuracy_tradeoff(systems)
    plot_radar_chart(systems)
    plot_task_level_scores()
    
    print("-" * 50)
    print("All charts generated successfully!")


if __name__ == "__main__":
    main()
