#!/usr/bin/env python3
"""
MOYAN Memory 纯内核评测图表生成脚本
生成 LoCoMo Benchmark 评测结果的可视化图表
"""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from pathlib import Path

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# 输出目录
OUTPUT_DIR = Path(__file__).parent / "images"
OUTPUT_DIR.mkdir(exist_ok=True)

# 评测数据
BENCHMARK_DATA = {
    "overall": {
        "support_recall": 0.31,
        "partial_recall": 0.03,
        "total_queries": 1986,
        "avg_latency_ms": 140,
        "evidence_hit_rate": 0.34,
    },
    "by_task": {
        "L1": {"recall": 0.0, "latency": 167, "count": 760, "desc": "事实查询"},
        "L2": {"recall": 0.417, "latency": 173, "count": 920, "desc": "时间推理"},
        "L3": {"recall": 0.143, "latency": 156, "count": 306, "desc": "多跳推理"},
    },
    "comparison": {
        "纯向量检索": {"recall": 0.10, "latency": 120},
        "向量+图扩展": {"recall": 0.31, "latency": 140},
    },
    "embedding_analysis": {
        "correct_answer_sim": 0.22,
        "wrong_top1_sim": 0.56,
        "gap": -0.34,
    }
}


def create_task_recall_chart():
    """任务类型召回率对比图"""
    fig, ax = plt.subplots(figsize=(10, 6))
    
    tasks = list(BENCHMARK_DATA["by_task"].keys())
    recalls = [BENCHMARK_DATA["by_task"][t]["recall"] * 100 for t in tasks]
    counts = [BENCHMARK_DATA["by_task"][t]["count"] for t in tasks]
    descs = [BENCHMARK_DATA["by_task"][t]["desc"] for t in tasks]
    
    colors = ['#FF6B6B', '#4ECDC4', '#45B7D1']
    bars = ax.bar(tasks, recalls, color=colors, edgecolor='white', linewidth=2)
    
    # 添加数值标签
    for bar, recall, count, desc in zip(bars, recalls, counts, descs):
        height = bar.get_height()
        ax.annotate(f'{recall:.1f}%\n(n={count})',
                    xy=(bar.get_x() + bar.get_width() / 2, height),
                    xytext=(0, 5), textcoords="offset points",
                    ha='center', va='bottom', fontsize=12, fontweight='bold')
        # 添加描述
        ax.annotate(desc,
                    xy=(bar.get_x() + bar.get_width() / 2, -5),
                    ha='center', va='top', fontsize=10, color='gray')
    
    ax.set_ylabel('Evidence 召回率 (%)', fontsize=12)
    ax.set_xlabel('任务类型', fontsize=12)
    ax.set_title('MOYAN Memory 纯内核评测 - 按任务类型召回率', fontsize=14, fontweight='bold')
    ax.set_ylim(0, 60)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.axhline(y=BENCHMARK_DATA["overall"]["support_recall"]*100, 
               color='#666', linestyle='--', alpha=0.7, label=f'整体平均: {BENCHMARK_DATA["overall"]["support_recall"]*100:.1f}%')
    ax.legend(loc='upper right')
    
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "task_recall_comparison.png", dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ 生成: task_recall_comparison.png")


def create_architecture_comparison_chart():
    """架构对比图：纯向量 vs 向量+图"""
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    
    # 左图：召回率对比
    ax1 = axes[0]
    methods = list(BENCHMARK_DATA["comparison"].keys())
    recalls = [BENCHMARK_DATA["comparison"][m]["recall"] * 100 for m in methods]
    colors = ['#95a5a6', '#2ecc71']
    
    bars = ax1.bar(methods, recalls, color=colors, edgecolor='white', linewidth=2)
    for bar, recall in zip(bars, recalls):
        ax1.annotate(f'{recall:.0f}%',
                     xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
                     xytext=(0, 5), textcoords="offset points",
                     ha='center', va='bottom', fontsize=14, fontweight='bold')
    
    ax1.set_ylabel('Evidence 召回率 (%)', fontsize=12)
    ax1.set_title('召回率提升 (+210%)', fontsize=13, fontweight='bold', color='#2ecc71')
    ax1.set_ylim(0, 45)
    ax1.spines['top'].set_visible(False)
    ax1.spines['right'].set_visible(False)
    
    # 添加提升箭头
    ax1.annotate('', xy=(1, 31), xytext=(0, 10),
                 arrowprops=dict(arrowstyle='->', color='#e74c3c', lw=2))
    ax1.text(0.5, 20, '+3x', ha='center', fontsize=16, fontweight='bold', color='#e74c3c')
    
    # 右图：延迟对比
    ax2 = axes[1]
    latencies = [BENCHMARK_DATA["comparison"][m]["latency"] for m in methods]
    
    bars = ax2.bar(methods, latencies, color=colors, edgecolor='white', linewidth=2)
    for bar, lat in zip(bars, latencies):
        ax2.annotate(f'{lat}ms',
                     xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
                     xytext=(0, 5), textcoords="offset points",
                     ha='center', va='bottom', fontsize=14, fontweight='bold')
    
    ax2.set_ylabel('平均延迟 (ms)', fontsize=12)
    ax2.set_title('延迟代价 (+17%)', fontsize=13, fontweight='bold', color='#e67e22')
    ax2.set_ylim(0, 180)
    ax2.spines['top'].set_visible(False)
    ax2.spines['right'].set_visible(False)
    
    plt.suptitle('MOYAN Memory 架构对比：纯向量 vs 向量+图扩展', fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "architecture_comparison.png", dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ 生成: architecture_comparison.png")


def create_embedding_analysis_chart():
    """Embedding 语义分析图"""
    fig, ax = plt.subplots(figsize=(10, 6))
    
    # 数据
    labels = ['正确答案\n"Researching adoption..."', '错误 Top1\n"What inspired it?"']
    similarities = [
        BENCHMARK_DATA["embedding_analysis"]["correct_answer_sim"],
        BENCHMARK_DATA["embedding_analysis"]["wrong_top1_sim"]
    ]
    colors = ['#e74c3c', '#2ecc71']
    
    bars = ax.barh(labels, similarities, color=colors, edgecolor='white', linewidth=2, height=0.5)
    
    for bar, sim in zip(bars, similarities):
        width = bar.get_width()
        ax.annotate(f'{sim:.2f}',
                    xy=(width, bar.get_y() + bar.get_height() / 2),
                    xytext=(5, 0), textcoords="offset points",
                    ha='left', va='center', fontsize=14, fontweight='bold')
    
    ax.set_xlabel('余弦相似度', fontsize=12)
    ax.set_title('L1 任务失败原因分析\n查询: "What did Caroline research?"', fontsize=13, fontweight='bold')
    ax.set_xlim(0, 0.8)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    
    # 添加说明文字
    ax.text(0.4, -0.5, '❌ Embedding 模型将问句与另一个问句匹配，而非与答案匹配\n这是 L1 召回率为 0% 的根本原因',
            transform=ax.transAxes, fontsize=11, color='#666',
            ha='center', va='top', style='italic')
    
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "embedding_analysis.png", dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ 生成: embedding_analysis.png")


def create_overall_dashboard():
    """总览仪表盘"""
    fig = plt.figure(figsize=(14, 8))
    
    # 创建网格布局
    gs = fig.add_gridspec(2, 3, hspace=0.3, wspace=0.3)
    
    # 1. 整体召回率（大数字）
    ax1 = fig.add_subplot(gs[0, 0])
    ax1.text(0.5, 0.6, f'{BENCHMARK_DATA["overall"]["support_recall"]*100:.0f}%', 
             ha='center', va='center', fontsize=48, fontweight='bold', color='#2ecc71')
    ax1.text(0.5, 0.25, 'Evidence 召回率', ha='center', va='center', fontsize=14, color='#666')
    ax1.text(0.5, 0.1, f'({BENCHMARK_DATA["overall"]["total_queries"]} queries)', 
             ha='center', va='center', fontsize=10, color='#999')
    ax1.set_xlim(0, 1)
    ax1.set_ylim(0, 1)
    ax1.axis('off')
    ax1.set_title('整体表现', fontsize=12, fontweight='bold')
    
    # 2. 平均延迟
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.text(0.5, 0.6, f'{BENCHMARK_DATA["overall"]["avg_latency_ms"]}ms', 
             ha='center', va='center', fontsize=42, fontweight='bold', color='#3498db')
    ax2.text(0.5, 0.25, '平均延迟', ha='center', va='center', fontsize=14, color='#666')
    ax2.text(0.5, 0.1, '(端到端)', ha='center', va='center', fontsize=10, color='#999')
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis('off')
    ax2.set_title('响应速度', fontsize=12, fontweight='bold')
    
    # 3. 架构提升
    ax3 = fig.add_subplot(gs[0, 2])
    ax3.text(0.5, 0.6, '+210%', 
             ha='center', va='center', fontsize=42, fontweight='bold', color='#e74c3c')
    ax3.text(0.5, 0.25, '图扩展提升', ha='center', va='center', fontsize=14, color='#666')
    ax3.text(0.5, 0.1, '(相比纯向量)', ha='center', va='center', fontsize=10, color='#999')
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    ax3.axis('off')
    ax3.set_title('架构价值', fontsize=12, fontweight='bold')
    
    # 4. 任务分布饼图
    ax4 = fig.add_subplot(gs[1, 0])
    task_counts = [BENCHMARK_DATA["by_task"][t]["count"] for t in ["L1", "L2", "L3"]]
    task_labels = ['L1 事实查询', 'L2 时间推理', 'L3 多跳推理']
    colors = ['#FF6B6B', '#4ECDC4', '#45B7D1']
    wedges, texts, autotexts = ax4.pie(task_counts, labels=task_labels, colors=colors,
                                        autopct='%1.0f%%', startangle=90,
                                        textprops={'fontsize': 9})
    ax4.set_title('任务分布', fontsize=12, fontweight='bold')
    
    # 5. 任务召回率条形图
    ax5 = fig.add_subplot(gs[1, 1:])
    tasks = ['L1\n事实查询', 'L2\n时间推理', 'L3\n多跳推理']
    recalls = [BENCHMARK_DATA["by_task"][t]["recall"] * 100 for t in ["L1", "L2", "L3"]]
    colors = ['#FF6B6B', '#4ECDC4', '#45B7D1']
    
    bars = ax5.bar(tasks, recalls, color=colors, edgecolor='white', linewidth=2)
    for bar, recall in zip(bars, recalls):
        height = bar.get_height()
        ax5.annotate(f'{recall:.1f}%',
                     xy=(bar.get_x() + bar.get_width() / 2, height),
                     xytext=(0, 3), textcoords="offset points",
                     ha='center', va='bottom', fontsize=12, fontweight='bold')
    
    ax5.set_ylabel('召回率 (%)', fontsize=11)
    ax5.set_title('各任务类型召回率', fontsize=12, fontweight='bold')
    ax5.set_ylim(0, 55)
    ax5.spines['top'].set_visible(False)
    ax5.spines['right'].set_visible(False)
    ax5.axhline(y=31, color='#666', linestyle='--', alpha=0.5, label='整体平均')
    
    plt.suptitle('MOYAN Memory 纯内核评测报告\nLoCoMo Benchmark · Bare-Metal Retrieval', 
                 fontsize=16, fontweight='bold', y=0.98)
    
    plt.savefig(OUTPUT_DIR / "overall_dashboard.png", dpi=150, bbox_inches='tight', 
                facecolor='white', edgecolor='none')
    plt.close()
    print(f"✅ 生成: overall_dashboard.png")


def create_pipeline_diagram():
    """评测流程图"""
    fig, ax = plt.subplots(figsize=(14, 4))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 4)
    ax.axis('off')
    
    # 流程节点
    nodes = [
        (1.5, 2, 'Query\n(问题)', '#3498db'),
        (4.5, 2, '/search API\n向量检索', '#9b59b6'),
        (7.5, 2, '图扩展\nGraph Expansion', '#e67e22'),
        (10.5, 2, 'Top-K\n候选结果', '#2ecc71'),
    ]
    
    for x, y, text, color in nodes:
        rect = mpatches.FancyBboxPatch((x-1, y-0.7), 2, 1.4,
                                        boxstyle="round,pad=0.05,rounding_size=0.2",
                                        facecolor=color, edgecolor='white', linewidth=2)
        ax.add_patch(rect)
        ax.text(x, y, text, ha='center', va='center', fontsize=11, 
                color='white', fontweight='bold')
    
    # 箭头
    arrow_style = dict(arrowstyle='->', color='#34495e', lw=2)
    for i in range(len(nodes) - 1):
        ax.annotate('', xy=(nodes[i+1][0]-1.2, nodes[i+1][1]),
                    xytext=(nodes[i][0]+1.2, nodes[i][1]),
                    arrowprops=arrow_style)
    
    # 标注
    ax.text(3, 0.8, 'text-embedding-v4\n2048d', ha='center', fontsize=9, color='#666')
    ax.text(6, 0.8, 'Neo4j\n时序+实体关系', ha='center', fontsize=9, color='#666')
    ax.text(9, 0.8, 'Qdrant\n余弦相似度', ha='center', fontsize=9, color='#666')
    
    # 标题
    ax.text(7, 3.5, 'MOYAN Memory 纯内核评测流程', ha='center', fontsize=14, fontweight='bold')
    ax.text(7, 3.1, 'No LLM · No Query Rewriting · Pure Retrieval', 
            ha='center', fontsize=11, color='#666', style='italic')
    
    # 底部说明
    ax.text(7, 0.2, '评测范围：仅评估 Memory 检索引擎能力，不包含上层 QA 问答能力',
            ha='center', fontsize=10, color='#e74c3c')
    
    plt.savefig(OUTPUT_DIR / "pipeline_diagram.png", dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print(f"✅ 生成: pipeline_diagram.png")


def main():
    print("🎨 生成 MOYAN Memory 纯内核评测图表...\n")
    
    create_overall_dashboard()
    create_task_recall_chart()
    create_architecture_comparison_chart()
    create_embedding_analysis_chart()
    create_pipeline_diagram()
    
    print(f"\n✅ 所有图表已生成到: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
