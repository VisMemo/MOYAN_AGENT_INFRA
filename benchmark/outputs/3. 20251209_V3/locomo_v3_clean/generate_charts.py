#!/usr/bin/env python3
"""
V3 Pipeline 评测图表生成脚本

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
        return (self.j_single + self.j_multi + self.j_temporal) / 3.0


def load_moyan_v3_scores() -> dict:
    """从 benchmark_results.json 加载 MOYAN V3 的分数"""
    results_path = os.path.join(OUTPUT_DIR, "benchmark_results.json")
    
    with open(results_path) as f:
        data = json.load(f)
    
    # 按 task 分组统计
    task_stats = defaultdict(lambda: {"j_overall": []})
    
    for r in data["results"]:
        task = r.get("task", "unknown")
        metrics = r.get("metrics", {})
        if metrics.get("j_overall") is not None:
            task_stats[task]["j_overall"].append(metrics["j_overall"])
    
    # 原始数据范围是 0-10，乘以 10 转换为 0-100
    avg = lambda lst: sum(lst)/len(lst)*10 if lst else 0
    
    agg = data["summary"]["aggregated_metrics"]
    return {
        "L1": avg(task_stats["L1"]["j_overall"]),
        "L2": avg(task_stats["L2"]["j_overall"]),
        "L3": avg(task_stats["L3"]["j_overall"]),
        "L4": avg(task_stats["L4"]["j_overall"]),
        "L5": avg(task_stats["L5"]["j_overall"]),
        "overall": agg["j_overall"] * 10,
        "latency": agg["latency_ms"] / 1000,
    }


def load_systems() -> List[SystemScores]:
    """构建对比数据（全部转换为 0-100 百分制）"""
    
    # 加载 MOYAN V3 实测数据
    v3_scores = load_moyan_v3_scores()
    
    systems: List[SystemScores] = []

    # MOYAN V3（本次评测实测结果）
    systems.append(
        SystemScores(
            name="MOYAN V3",
            j_single=v3_scores["L1"],
            j_multi=v3_scores["L3"],
            j_temporal=v3_scores["L2"],
            latency_p95=v3_scores["latency"],
            j_overall=v3_scores["overall"],
        )
    )

    # 竞品数据（来自 LoCoMo 公开报告）
    systems.append(
        SystemScores(
            name="Mem0",
            j_single=67.1,
            j_multi=51.1,
            j_temporal=55.5,
            latency_p95=1.44,
        )
    )

    systems.append(
        SystemScores(
            name="Mem0 Graph",
            j_single=65.7,
            j_multi=47.2,
            j_temporal=58.1,
            latency_p95=2.59,
        )
    )

    systems.append(
        SystemScores(
            name="Zep",
            j_single=74.1,
            j_multi=66.0,
            j_temporal=52.0,
            latency_p95=2.0,
        )
    )

    systems.append(
        SystemScores(
            name="LangMem",
            j_single=62.2,
            j_multi=47.9,
            j_temporal=48.0,
            latency_p95=59.82,
        )
    )

    systems.append(
        SystemScores(
            name="OpenAI",
            j_single=63.8,
            j_multi=42.9,
            j_temporal=46.0,
            latency_p95=0.89,
        )
    )

    systems.append(
        SystemScores(
            name="MemGPT",
            j_single=48.0,
            j_multi=40.0,
            j_temporal=44.0,
            latency_p95=4.40,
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
    ax.set_title("LoCoMo Benchmark: MOYAN V3 vs 竞品 J-Score 对比")
    ax.set_ylim(0, 100)
    ax.axhline(70, color="gray", linestyle="--", alpha=0.4, label="70分基准线")
    ax.legend(loc="upper right")
    ax.grid(axis="y", alpha=0.2)

    out_path = os.path.join(IMAGES_DIR, "competitive_jscore.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_latency_accuracy_tradeoff(systems: List[SystemScores]) -> None:
    """延迟 vs 平均 J-Score 权衡图"""
    fig, ax = plt.subplots(figsize=(10, 7))

    colors = {
        "MOYAN V3": "#2ecc71",
        "Mem0": "#3498db",
        "Mem0 Graph": "#1abc9c",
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
            s=300 if s.name == "MOYAN V3" else 180,
            c=colors.get(s.name, "#95a5a6"),
            alpha=0.85,
            edgecolors="white",
            linewidth=2,
            marker="*" if s.name == "MOYAN V3" else "o",
        )
        ax.annotate(
            s.name,
            (lat, avg),
            textcoords="offset points",
            xytext=(8, 5),
            fontsize=10,
            fontweight="bold" if s.name == "MOYAN V3" else "normal",
        )

    ax.set_xlabel("P95 Latency (seconds)", fontsize=11)
    ax.set_ylabel("Average J-Score (0-100)", fontsize=11)
    ax.set_title("LoCoMo: 延迟 vs 准确率权衡分析", fontsize=13)
    ax.set_xlim(0, 10)
    ax.set_ylim(40, 85)
    ax.grid(True, alpha=0.3)

    # 标注"理想区域"
    ax.axhline(60, color="green", linestyle="--", alpha=0.4)
    ax.axvline(6, color="green", linestyle="--", alpha=0.4)
    ax.fill_between([0, 6], 60, 85, alpha=0.08, color="green", label="理想区域")

    out_path = os.path.join(IMAGES_DIR, "latency_accuracy_tradeoff.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_radar_chart(systems: List[SystemScores]) -> None:
    """雷达图对比 MOYAN V3 vs Mem0 vs Zep"""
    
    # 选择要对比的系统
    selected = ["MOYAN V3", "Mem0", "Zep"]
    selected_systems = [s for s in systems if s.name in selected]
    
    categories = ["L1 Single-hop", "L2 Temporal", "L3 Multi-hop"]
    N = len(categories)
    
    angles = [n / float(N) * 2 * np.pi for n in range(N)]
    angles += angles[:1]  # 闭合
    
    fig, ax = plt.subplots(figsize=(8, 8), subplot_kw=dict(polar=True))
    
    colors = {"MOYAN V3": "#2ecc71", "Mem0": "#3498db", "Zep": "#9b59b6"}
    
    for s in selected_systems:
        values = [s.j_single, s.j_temporal, s.j_multi]
        values += values[:1]  # 闭合
        
        ax.plot(angles, values, 'o-', linewidth=2, label=s.name, color=colors[s.name])
        ax.fill(angles, values, alpha=0.15, color=colors[s.name])
    
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(categories, fontsize=11)
    ax.set_ylim(0, 100)
    ax.set_title("MOYAN V3 vs 竞品: 能力雷达图", fontsize=13, pad=20)
    ax.legend(loc="upper right", bbox_to_anchor=(1.2, 1.0))
    
    out_path = os.path.join(IMAGES_DIR, "competitive_radar.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_task_level_scores() -> None:
    """任务类型得分条形图"""
    v3_scores = load_moyan_v3_scores()
    
    tasks = ["L1", "L2", "L3", "L4", "L5"]
    scores = [v3_scores[t] for t in tasks]
    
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
    ax.set_title("MOYAN V3: 各任务类型得分", fontsize=13)
    ax.set_ylim(0, 100)
    ax.axhline(70, color="gray", linestyle="--", alpha=0.5, label="70分基准线")
    ax.axhline(50, color="red", linestyle="--", alpha=0.3, label="50分警戒线")
    ax.legend()
    ax.grid(axis="y", alpha=0.2)
    
    # 添加任务说明
    task_labels = {
        "L1": "事实查询",
        "L2": "时序推理", 
        "L3": "多跳推理",
        "L4": "否定逻辑",
        "L5": "综合推理",
    }
    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim())
    ax2.set_xticks(range(len(tasks)))
    ax2.set_xticklabels([task_labels[t] for t in tasks], fontsize=9)
    
    out_path = os.path.join(IMAGES_DIR, "task_level_scores.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def plot_version_comparison() -> None:
    """版本对比图：V11 vs V3"""
    
    versions = ["V11 (Baseline)", "V3 (Few-Shot)"]
    
    # 历史数据 vs 当前数据
    v11_scores = {
        "J-Overall": 50.4,
        "J-Factuality": 54.0,
        "J-Completeness": 42.0,
        "J-Temporality": 58.0,
        "J-Reasoning": 46.0,
    }
    
    # 从 benchmark_results.json 获取实际数据
    results_path = os.path.join(OUTPUT_DIR, "benchmark_results.json")
    with open(results_path) as f:
        data = json.load(f)
    agg = data["summary"]["aggregated_metrics"]
    
    v3_data = {
        "J-Overall": agg["j_overall"] * 10,
        "J-Factuality": agg["j_factuality"] * 10,
        "J-Completeness": agg["j_completeness"] * 10,
        "J-Temporality": agg["j_temporality"] * 10,
        "J-Reasoning": agg["j_reasoning"] * 10,
    }
    
    metrics = list(v11_scores.keys())
    x = np.arange(len(metrics))
    width = 0.35
    
    fig, ax = plt.subplots(figsize=(12, 6))
    
    bars1 = ax.bar(x - width/2, [v11_scores[m] for m in metrics], width, 
                   label="V11 (Baseline)", color="#95a5a6", edgecolor="white")
    bars2 = ax.bar(x + width/2, [v3_data[m] for m in metrics], width,
                   label="V3 (Few-Shot)", color="#2ecc71", edgecolor="white")
    
    # 标注数值和提升百分比
    for i, (b1, b2) in enumerate(zip(bars1, bars2)):
        v1, v2 = b1.get_height(), b2.get_height()
        improvement = (v2 - v1) / v1 * 100
        
        ax.annotate(f"{v1:.1f}", xy=(b1.get_x() + b1.get_width()/2, v1),
                   xytext=(0, 3), textcoords="offset points", ha="center", fontsize=9)
        ax.annotate(f"{v2:.1f}", xy=(b2.get_x() + b2.get_width()/2, v2),
                   xytext=(0, 3), textcoords="offset points", ha="center", fontsize=9, fontweight="bold")
        
        # 提升百分比
        ax.annotate(f"+{improvement:.1f}%", 
                   xy=(x[i], max(v1, v2) + 5),
                   ha="center", fontsize=9, color="#27ae60", fontweight="bold")
    
    ax.set_xticks(x)
    ax.set_xticklabels(metrics, rotation=15)
    ax.set_ylabel("Score (0-100)")
    ax.set_title("MOYAN Memory: V11 vs V3 版本对比")
    ax.set_ylim(0, 100)
    ax.legend()
    ax.grid(axis="y", alpha=0.2)
    
    out_path = os.path.join(IMAGES_DIR, "version_comparison.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"saved {out_path}")
    plt.close()


def main() -> None:
    print("Generating charts for V3 Pipeline evaluation...")
    print(f"Output directory: {IMAGES_DIR}")
    print("-" * 50)
    
    systems = load_systems()
    
    plot_jscore_grouped(systems)
    plot_latency_accuracy_tradeoff(systems)
    plot_radar_chart(systems)
    plot_task_level_scores()
    plot_version_comparison()
    
    print("-" * 50)
    print("All charts generated successfully!")


if __name__ == "__main__":
    main()
