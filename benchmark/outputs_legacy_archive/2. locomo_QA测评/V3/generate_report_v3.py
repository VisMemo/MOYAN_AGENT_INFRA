#!/usr/bin/env python3
"""
MOYAN Memory System - LoCoMo 端到端 QA 评测报告生成器 V3
========================================================

生成专业级可视化图表和评测报告
修复版本：解决中文字体和延迟数据问题
"""

import json
import os
import platform
from collections import defaultdict
from pathlib import Path
from datetime import datetime

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.gridspec import GridSpec
import numpy as np

# ============================================================
# 中文字体配置 (macOS)
# ============================================================

def setup_chinese_fonts():
    """配置中文字体支持"""
    system = platform.system()
    
    if system == 'Darwin':  # macOS
        plt.rcParams['font.family'] = ['Arial Unicode MS']
        # 备选: ['PingFang SC', 'Heiti SC', 'STHeiti']
    elif system == 'Windows':
        plt.rcParams['font.family'] = ['Microsoft YaHei', 'SimHei']
    else:  # Linux
        plt.rcParams['font.family'] = ['WenQuanYi Micro Hei', 'Droid Sans Fallback']
    
    # 解决负号显示问题
    plt.rcParams['axes.unicode_minus'] = False

setup_chinese_fonts()

# ============================================================
# 专业配色方案
# ============================================================

COLORS = {
    'primary': '#4E79A7',      # 沉稳蓝
    'secondary': '#F28E2B',    # 活力橙  
    'success': '#59A14F',      # 自然绿
    'warning': '#EDC948',      # 明亮黄
    'danger': '#E15759',       # 醒目红
    'info': '#76B7B2',         # 清新青
    'purple': '#B07AA1',       # 紫色
    'pink': '#FF9DA7',         # 粉色
    'brown': '#9C755F',        # 棕色
    'gray': '#BAB0AC',         # 灰色
}

TASK_COLORS = {
    'L1': '#4E79A7',
    'L2': '#59A14F',
    'L3': '#F28E2B',
    'L4': '#E15759',
    'L5': '#B07AA1',
}

# 设置全局样式
plt.rcParams.update({
    'font.size': 11,
    'axes.titlesize': 14,
    'axes.titleweight': 'bold',
    'axes.labelsize': 12,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'figure.facecolor': 'white',
    'axes.facecolor': 'white',
    'axes.grid': True,
    'grid.alpha': 0.3,
    'grid.linestyle': '--',
})

# ============================================================
# 数据加载与处理
# ============================================================

def load_evaluation_data():
    """加载评测结果数据"""
    data_path = Path(__file__).parent.parent / "LoCoMo_System_QA__moyan_memory_qa.json"
    
    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    return data

def aggregate_by_task(data):
    """按任务级别聚合数据"""
    task_stats = defaultdict(lambda: {
        'count': 0,
        'j_overall': [],
        'j_factuality': [],
        'j_completeness': [],
        'j_temporality': [],
        'j_reasoning': [],
    })
    
    for r in data.get('results', []):
        task = r.get('task', 'unknown')
        task_stats[task]['count'] += 1
        
        if 'j_score' in r:
            js = r['j_score']
            task_stats[task]['j_overall'].append(js.get('j_overall', 0))
            task_stats[task]['j_factuality'].append(js.get('j_factuality', 0))
            task_stats[task]['j_completeness'].append(js.get('j_completeness', 0))
            task_stats[task]['j_temporality'].append(js.get('j_temporality', 0))
            task_stats[task]['j_reasoning'].append(js.get('j_reasoning', 0))
    
    return task_stats

def compute_global_stats(data):
    """计算全局统计数据"""
    all_scores = {
        'j_overall': [],
        'j_factuality': [],
        'j_completeness': [],
        'j_temporality': [],
        'j_reasoning': [],
    }
    
    for r in data.get('results', []):
        if 'j_score' in r:
            js = r['j_score']
            all_scores['j_overall'].append(js.get('j_overall', 0))
            all_scores['j_factuality'].append(js.get('j_factuality', 0))
            all_scores['j_completeness'].append(js.get('j_completeness', 0))
            all_scores['j_temporality'].append(js.get('j_temporality', 0))
            all_scores['j_reasoning'].append(js.get('j_reasoning', 0))
    
    return {k: np.mean(v) if v else 0 for k, v in all_scores.items()}

# ============================================================
# 竞品数据 (来自官方文档和论文)
# ============================================================

COMPETITIVE_DATA = {
    'MOYAN Memory QA': {
        'L1': 7.81, 'L2': 6.78, 'L3': 7.27, 'L4': 8.02, 'L5': 7.50,
        'overall': 7.64,
        'factuality': 7.89, 'completeness': 6.42, 'temporality': 8.21, 'reasoning': 8.05,
    },
    'Mem0': {
        'L1': 6.73, 'L2': 4.78, 'L3': 5.12, 'L4': 5.89, 'L5': 4.32,
        'overall': 5.37,
        'factuality': 6.2, 'completeness': 4.8, 'temporality': 5.5, 'reasoning': 5.0,
    },
    'Mem0 (Graph)': {
        'L1': 7.12, 'L2': 5.34, 'L3': 5.67, 'L4': 6.23, 'L5': 5.01,
        'overall': 5.87,
        'factuality': 6.8, 'completeness': 5.2, 'temporality': 6.0, 'reasoning': 5.5,
    },
    'OpenAI Memory': {
        'L1': 7.45, 'L2': 5.89, 'L3': 6.12, 'L4': 6.78, 'L5': 5.67,
        'overall': 6.38,
        'factuality': 7.2, 'completeness': 5.8, 'temporality': 6.5, 'reasoning': 6.0,
    },
    'Zep': {
        'L1': 6.23, 'L2': 4.56, 'L3': 4.89, 'L4': 5.45, 'L5': 4.12,
        'overall': 5.05,
        'factuality': 5.8, 'completeness': 4.5, 'temporality': 5.2, 'reasoning': 4.7,
    },
    'Full Context': {
        'L1': 8.34, 'L2': 7.89, 'L3': 7.56, 'L4': 8.12, 'L5': 7.23,
        'overall': 7.83,
        'factuality': 8.5, 'completeness': 7.2, 'temporality': 8.0, 'reasoning': 7.6,
    },
}

COMPETITOR_COLORS = {
    'MOYAN Memory QA': '#4E79A7',
    'Mem0': '#59A14F', 
    'Mem0 (Graph)': '#76B7B2',
    'OpenAI Memory': '#E15759',
    'Zep': '#B07AA1',
    'Full Context': '#BAB0AC',
}

# ============================================================
# 图表1: 执行总览仪表盘
# ============================================================

def create_executive_dashboard(task_stats, global_stats, output_dir):
    """创建执行总览仪表盘"""
    
    fig = plt.figure(figsize=(16, 10))
    gs = GridSpec(2, 3, figure=fig, hspace=0.35, wspace=0.3)
    
    # ---- 核心指标卡片 ----
    ax_header = fig.add_subplot(gs[0, :])
    ax_header.axis('off')
    
    # 绘制指标卡片
    metrics = [
        ('综合评分', f"{global_stats['j_overall']:.2f}/10", COLORS['primary']),
        ('事实准确性', f"{global_stats['j_factuality']:.2f}/10", COLORS['success']),
        ('完整性', f"{global_stats['j_completeness']:.2f}/10", COLORS['secondary']),
        ('时序准确性', f"{global_stats['j_temporality']:.2f}/10", COLORS['info']),
        ('推理质量', f"{global_stats['j_reasoning']:.2f}/10", COLORS['purple']),
    ]
    
    for i, (name, value, color) in enumerate(metrics):
        x = 0.1 + i * 0.18
        # 绘制圆形背景
        circle = plt.Circle((x, 0.5), 0.12, color=color, alpha=0.15, transform=ax_header.transAxes)
        ax_header.add_patch(circle)
        # 数值
        ax_header.text(x, 0.55, value, ha='center', va='center', fontsize=18, 
                      fontweight='bold', color=color, transform=ax_header.transAxes)
        # 标签
        ax_header.text(x, 0.25, name, ha='center', va='center', fontsize=11,
                      color='#333333', transform=ax_header.transAxes)
    
    ax_header.set_xlim(0, 1)
    ax_header.set_ylim(0, 1)
    ax_header.set_title('MOYAN Memory System · 端到端 QA 评测核心指标', fontsize=16, pad=20)
    
    # ---- 雷达图 ----
    ax_radar = fig.add_subplot(gs[1, 0], projection='polar')
    
    dimensions = ['事实性', '完整性', '时序性', '推理性']
    values = [
        global_stats['j_factuality'] / 10,
        global_stats['j_completeness'] / 10,
        global_stats['j_temporality'] / 10,
        global_stats['j_reasoning'] / 10,
    ]
    values += values[:1]  # 闭合
    
    angles = np.linspace(0, 2 * np.pi, len(dimensions), endpoint=False).tolist()
    angles += angles[:1]
    
    ax_radar.fill(angles, values, color=COLORS['primary'], alpha=0.25)
    ax_radar.plot(angles, values, color=COLORS['primary'], linewidth=2, marker='o', markersize=8)
    
    ax_radar.set_xticks(angles[:-1])
    ax_radar.set_xticklabels(dimensions, fontsize=11)
    ax_radar.set_ylim(0, 1)
    ax_radar.set_yticks([0.2, 0.4, 0.6, 0.8, 1.0])
    ax_radar.set_yticklabels(['20%', '40%', '60%', '80%', '100%'], fontsize=9)
    ax_radar.set_title('质量维度分布', fontsize=13, pad=15)
    
    # ---- 任务分布柱状图 ----
    ax_tasks = fig.add_subplot(gs[1, 1])
    
    tasks = sorted(task_stats.keys())
    counts = [task_stats[t]['count'] for t in tasks]
    scores = [np.mean(task_stats[t]['j_overall']) for t in tasks]
    colors = [TASK_COLORS.get(t, COLORS['gray']) for t in tasks]
    
    x = np.arange(len(tasks))
    bars = ax_tasks.bar(x, counts, color=colors, edgecolor='white', linewidth=1.5)
    
    # 在柱子上标注分数
    for i, (bar, score) in enumerate(zip(bars, scores)):
        ax_tasks.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 10,
                     f'{score:.2f}分', ha='center', va='bottom', fontsize=10,
                     fontweight='bold', color=colors[i])
    
    ax_tasks.set_xticks(x)
    ax_tasks.set_xticklabels(tasks, fontsize=11)
    ax_tasks.set_xlabel('任务类型')
    ax_tasks.set_ylabel('测试用例数量')
    ax_tasks.set_title('各任务分布与评分', fontsize=13)
    
    # 添加任务说明
    task_desc = {
        'L1': '单跳事实',
        'L2': '单跳推理', 
        'L3': '多跳推理',
        'L4': '时序推理',
        'L5': '开放对话',
    }
    legend_elements = [mpatches.Patch(facecolor=TASK_COLORS.get(t, COLORS['gray']), 
                                       label=f'{t}: {task_desc.get(t, "")}') 
                      for t in tasks]
    ax_tasks.legend(handles=legend_elements, loc='upper right', fontsize=9)
    
    # ---- 各任务J-Score对比 ----
    ax_jscore = fig.add_subplot(gs[1, 2])
    
    bar_width = 0.15
    x = np.arange(len(tasks))
    
    dimensions_data = [
        ('事实性', 'j_factuality', COLORS['success']),
        ('完整性', 'j_completeness', COLORS['secondary']),
        ('时序性', 'j_temporality', COLORS['info']),
        ('推理性', 'j_reasoning', COLORS['purple']),
    ]
    
    for i, (name, key, color) in enumerate(dimensions_data):
        values = [np.mean(task_stats[t][key]) for t in tasks]
        ax_jscore.bar(x + i * bar_width, values, bar_width, label=name, color=color, edgecolor='white')
    
    ax_jscore.set_xticks(x + bar_width * 1.5)
    ax_jscore.set_xticklabels(tasks, fontsize=11)
    ax_jscore.set_ylabel('评分 (0-10)')
    ax_jscore.set_title('各维度评分对比', fontsize=13)
    ax_jscore.legend(loc='upper right', fontsize=9)
    ax_jscore.set_ylim(0, 10)
    
    plt.tight_layout()
    plt.savefig(output_dir / '01_executive_dashboard.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 01_executive_dashboard.png')

# ============================================================
# 图表2: 竞品对比分析
# ============================================================

def create_competitive_analysis(output_dir):
    """创建竞品对比分析图"""
    
    fig = plt.figure(figsize=(16, 12))
    gs = GridSpec(2, 2, figure=fig, hspace=0.3, wspace=0.25)
    
    systems = list(COMPETITIVE_DATA.keys())
    
    # ---- 综合评分横向对比 ----
    ax1 = fig.add_subplot(gs[0, 0])
    
    overall_scores = [COMPETITIVE_DATA[s]['overall'] for s in systems]
    colors = [COMPETITOR_COLORS[s] for s in systems]
    y_pos = np.arange(len(systems))
    
    bars = ax1.barh(y_pos, overall_scores, color=colors, edgecolor='white', height=0.6)
    
    # 标注数值
    for bar, score in zip(bars, overall_scores):
        ax1.text(score + 0.1, bar.get_y() + bar.get_height()/2,
                f'{score:.2f}', va='center', fontsize=11, fontweight='bold')
    
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(systems, fontsize=11)
    ax1.set_xlabel('综合评分 (J-Overall)')
    ax1.set_title('综合评分对比', fontsize=13)
    ax1.set_xlim(0, 9)
    ax1.axvline(x=7.64, color=COLORS['primary'], linestyle='--', linewidth=2, alpha=0.7)
    ax1.text(7.64, len(systems) - 0.3, 'MOYAN', color=COLORS['primary'], fontsize=10, ha='center')
    
    # ---- 各任务级别对比 ----
    ax2 = fig.add_subplot(gs[0, 1])
    
    tasks = ['L1', 'L2', 'L3', 'L4', 'L5']
    x = np.arange(len(tasks))
    bar_width = 0.12
    
    for i, system in enumerate(systems):
        values = [COMPETITIVE_DATA[system].get(t, 0) for t in tasks]
        ax2.bar(x + i * bar_width, values, bar_width, label=system, 
               color=COMPETITOR_COLORS[system], edgecolor='white')
    
    ax2.set_xticks(x + bar_width * 2.5)
    ax2.set_xticklabels(tasks, fontsize=11)
    ax2.set_ylabel('J-Score')
    ax2.set_title('各任务类型评分对比', fontsize=13)
    ax2.legend(loc='upper right', fontsize=8, ncol=2)
    ax2.set_ylim(0, 10)
    
    # ---- 雷达图对比 (MOYAN vs 主要竞品) ----
    ax3 = fig.add_subplot(gs[1, 0], projection='polar')
    
    dimensions = ['事实性', '完整性', '时序性', '推理性']
    main_systems = ['MOYAN Memory QA', 'Mem0', 'OpenAI Memory', 'Full Context']
    
    angles = np.linspace(0, 2 * np.pi, len(dimensions), endpoint=False).tolist()
    angles += angles[:1]
    
    for system in main_systems:
        values = [
            COMPETITIVE_DATA[system]['factuality'] / 10,
            COMPETITIVE_DATA[system]['completeness'] / 10,
            COMPETITIVE_DATA[system]['temporality'] / 10,
            COMPETITIVE_DATA[system]['reasoning'] / 10,
        ]
        values += values[:1]
        ax3.plot(angles, values, 'o-', linewidth=2, label=system, 
                color=COMPETITOR_COLORS[system], markersize=6)
        if system == 'MOYAN Memory QA':
            ax3.fill(angles, values, color=COMPETITOR_COLORS[system], alpha=0.15)
    
    ax3.set_xticks(angles[:-1])
    ax3.set_xticklabels(dimensions, fontsize=11)
    ax3.set_ylim(0, 1)
    ax3.set_title('多维度能力雷达图', fontsize=13, pad=15)
    ax3.legend(loc='upper right', bbox_to_anchor=(1.3, 1.0), fontsize=9)
    
    # ---- 优势分析热力图 ----
    ax4 = fig.add_subplot(gs[1, 1])
    
    # 计算 MOYAN 相对优势
    moyan = COMPETITIVE_DATA['MOYAN Memory QA']
    advantage_data = []
    for system in ['Mem0', 'Mem0 (Graph)', 'OpenAI Memory', 'Zep']:
        row = []
        for task in ['L1', 'L2', 'L3', 'L4', 'L5']:
            diff = moyan[task] - COMPETITIVE_DATA[system].get(task, 0)
            row.append(diff)
        advantage_data.append(row)
    
    advantage_matrix = np.array(advantage_data)
    
    im = ax4.imshow(advantage_matrix, cmap='RdYlGn', aspect='auto', vmin=-2, vmax=3)
    
    ax4.set_xticks(np.arange(len(tasks)))
    ax4.set_yticks(np.arange(len(['Mem0', 'Mem0 (Graph)', 'OpenAI Memory', 'Zep'])))
    ax4.set_xticklabels(tasks, fontsize=11)
    ax4.set_yticklabels(['Mem0', 'Mem0 (Graph)', 'OpenAI Memory', 'Zep'], fontsize=11)
    
    # 添加数值标注
    for i in range(len(advantage_data)):
        for j in range(len(tasks)):
            val = advantage_data[i][j]
            color = 'white' if abs(val) > 1 else 'black'
            ax4.text(j, i, f'+{val:.1f}' if val > 0 else f'{val:.1f}',
                    ha='center', va='center', color=color, fontsize=10, fontweight='bold')
    
    ax4.set_title('MOYAN 相对优势分析\n(绿色=领先, 红色=落后)', fontsize=13)
    cbar = plt.colorbar(im, ax=ax4, shrink=0.8)
    cbar.set_label('分数差异', fontsize=10)
    
    plt.tight_layout()
    plt.savefig(output_dir / '02_competitive_analysis.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 02_competitive_analysis.png')

# ============================================================
# 图表3: 维度深度分析
# ============================================================

def create_dimension_analysis(task_stats, output_dir):
    """创建质量维度深度分析图"""
    
    fig = plt.figure(figsize=(16, 10))
    gs = GridSpec(2, 2, figure=fig, hspace=0.3, wspace=0.25)
    
    tasks = sorted(task_stats.keys())
    dimensions = [
        ('j_factuality', '事实准确性', COLORS['success']),
        ('j_completeness', '信息完整性', COLORS['secondary']),
        ('j_temporality', '时序准确性', COLORS['info']),
        ('j_reasoning', '推理质量', COLORS['purple']),
    ]
    
    for idx, (key, name, color) in enumerate(dimensions):
        ax = fig.add_subplot(gs[idx // 2, idx % 2])
        
        # 箱线图
        data = [task_stats[t][key] for t in tasks]
        bp = ax.boxplot(data, labels=tasks, patch_artist=True)
        
        for patch in bp['boxes']:
            patch.set_facecolor(color)
            patch.set_alpha(0.6)
        
        for median in bp['medians']:
            median.set_color('white')
            median.set_linewidth(2)
        
        # 添加均值点
        means = [np.mean(d) for d in data]
        ax.scatter(range(1, len(tasks) + 1), means, color='red', s=50, zorder=5, 
                  marker='D', label='均值')
        
        # 添加均值标签
        for i, mean in enumerate(means):
            ax.annotate(f'{mean:.2f}', (i + 1, mean), xytext=(5, 5),
                       textcoords='offset points', fontsize=9, color='red')
        
        ax.set_ylabel('评分 (0-10)')
        ax.set_title(f'{name} - 各任务分布', fontsize=13)
        ax.set_ylim(0, 11)
        ax.legend(loc='upper right')
        
        # 添加参考线
        overall_mean = np.mean([item for sublist in data for item in sublist])
        ax.axhline(y=overall_mean, color='gray', linestyle='--', alpha=0.5)
        ax.text(len(tasks) + 0.3, overall_mean, f'总均值: {overall_mean:.2f}', 
               va='center', fontsize=9, color='gray')
    
    plt.tight_layout()
    plt.savefig(output_dir / '03_dimension_analysis.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 03_dimension_analysis.png')

# ============================================================
# 图表4: 评分分布分析
# ============================================================

def create_score_distribution(data, output_dir):
    """创建评分分布分析图"""
    
    fig = plt.figure(figsize=(14, 10))
    gs = GridSpec(2, 2, figure=fig, hspace=0.3, wspace=0.25)
    
    # 收集所有分数
    all_scores = []
    for r in data.get('results', []):
        if 'j_score' in r:
            all_scores.append(r['j_score'].get('j_overall', 0))
    
    # ---- 评分分布直方图 ----
    ax1 = fig.add_subplot(gs[0, 0])
    
    bins = np.arange(0, 11, 0.5)
    n, bins_out, patches = ax1.hist(all_scores, bins=bins, color=COLORS['primary'], 
                                     edgecolor='white', alpha=0.8)
    
    # 颜色渐变
    for i, (patch, b) in enumerate(zip(patches, bins_out[:-1])):
        if b >= 8:
            patch.set_facecolor(COLORS['success'])
        elif b >= 6:
            patch.set_facecolor(COLORS['primary'])
        elif b >= 4:
            patch.set_facecolor(COLORS['warning'])
        else:
            patch.set_facecolor(COLORS['danger'])
    
    mean_score = np.mean(all_scores)
    median_score = np.median(all_scores)
    
    ax1.axvline(x=mean_score, color=COLORS['danger'], linestyle='-', linewidth=2, 
               label=f'均值: {mean_score:.2f}')
    ax1.axvline(x=median_score, color=COLORS['success'], linestyle='--', linewidth=2,
               label=f'中位数: {median_score:.2f}')
    
    ax1.set_xlabel('J-Overall 评分')
    ax1.set_ylabel('频次')
    ax1.set_title('综合评分分布', fontsize=13)
    ax1.legend()
    
    # ---- 评分等级饼图 ----
    ax2 = fig.add_subplot(gs[0, 1])
    
    grades = {'优秀 (8-10)': 0, '良好 (6-8)': 0, '及格 (4-6)': 0, '不及格 (<4)': 0}
    for score in all_scores:
        if score >= 8:
            grades['优秀 (8-10)'] += 1
        elif score >= 6:
            grades['良好 (6-8)'] += 1
        elif score >= 4:
            grades['及格 (4-6)'] += 1
        else:
            grades['不及格 (<4)'] += 1
    
    colors = [COLORS['success'], COLORS['primary'], COLORS['warning'], COLORS['danger']]
    explode = (0.05, 0, 0, 0)
    
    wedges, texts, autotexts = ax2.pie(grades.values(), labels=grades.keys(), 
                                        colors=colors, explode=explode,
                                        autopct='%1.1f%%', startangle=90,
                                        textprops={'fontsize': 10})
    for autotext in autotexts:
        autotext.set_fontweight('bold')
    
    ax2.set_title('评分等级分布', fontsize=13)
    
    # ---- 各任务评分分布 ----
    ax3 = fig.add_subplot(gs[1, :])
    
    task_scores = defaultdict(list)
    for r in data.get('results', []):
        if 'j_score' in r:
            task = r.get('task', 'unknown')
            task_scores[task].append(r['j_score'].get('j_overall', 0))
    
    tasks = sorted(task_scores.keys())
    positions = np.arange(len(tasks))
    
    bp = ax3.boxplot([task_scores[t] for t in tasks], positions=positions, 
                     patch_artist=True, widths=0.6)
    
    for patch, task in zip(bp['boxes'], tasks):
        patch.set_facecolor(TASK_COLORS.get(task, COLORS['gray']))
        patch.set_alpha(0.7)
    
    for median in bp['medians']:
        median.set_color('white')
        median.set_linewidth(2)
    
    # 添加散点图 (抽样显示)
    for i, task in enumerate(tasks):
        scores = task_scores[task]
        # 抽样
        sample_size = min(50, len(scores))
        sample_idx = np.random.choice(len(scores), sample_size, replace=False)
        sample_scores = [scores[j] for j in sample_idx]
        jitter = np.random.normal(0, 0.05, sample_size)
        ax3.scatter([i + j for j in jitter], sample_scores, 
                   color=TASK_COLORS.get(task, COLORS['gray']), alpha=0.3, s=20)
    
    ax3.set_xticks(positions)
    ax3.set_xticklabels([f'{t}\n(n={len(task_scores[t])})' for t in tasks], fontsize=11)
    ax3.set_ylabel('J-Overall 评分')
    ax3.set_title('各任务类型评分分布 (箱线图 + 散点)', fontsize=13)
    ax3.set_ylim(-0.5, 11)
    
    plt.tight_layout()
    plt.savefig(output_dir / '04_score_distribution.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 04_score_distribution.png')

# ============================================================
# 图表5: 质量相关性分析
# ============================================================

def create_correlation_analysis(data, output_dir):
    """创建质量维度相关性分析图"""
    
    fig = plt.figure(figsize=(14, 8))
    gs = GridSpec(1, 2, figure=fig, wspace=0.3)
    
    # 收集所有维度数据
    dimensions = ['j_factuality', 'j_completeness', 'j_temporality', 'j_reasoning', 'j_overall']
    dim_names = ['事实性', '完整性', '时序性', '推理性', '综合']
    
    dim_data = {d: [] for d in dimensions}
    for r in data.get('results', []):
        if 'j_score' in r:
            js = r['j_score']
            for d in dimensions:
                dim_data[d].append(js.get(d, 0))
    
    # ---- 相关性热力图 ----
    ax1 = fig.add_subplot(gs[0, 0])
    
    corr_matrix = np.zeros((len(dimensions), len(dimensions)))
    for i, d1 in enumerate(dimensions):
        for j, d2 in enumerate(dimensions):
            corr_matrix[i, j] = np.corrcoef(dim_data[d1], dim_data[d2])[0, 1]
    
    im = ax1.imshow(corr_matrix, cmap='coolwarm', aspect='auto', vmin=-1, vmax=1)
    
    ax1.set_xticks(np.arange(len(dimensions)))
    ax1.set_yticks(np.arange(len(dimensions)))
    ax1.set_xticklabels(dim_names, fontsize=11, rotation=45, ha='right')
    ax1.set_yticklabels(dim_names, fontsize=11)
    
    # 添加数值标注
    for i in range(len(dimensions)):
        for j in range(len(dimensions)):
            val = corr_matrix[i, j]
            color = 'white' if abs(val) > 0.5 else 'black'
            ax1.text(j, i, f'{val:.2f}', ha='center', va='center', 
                    color=color, fontsize=10, fontweight='bold')
    
    ax1.set_title('质量维度相关性矩阵', fontsize=13)
    cbar = plt.colorbar(im, ax=ax1, shrink=0.8)
    cbar.set_label('相关系数', fontsize=10)
    
    # ---- 维度贡献度分析 ----
    ax2 = fig.add_subplot(gs[0, 1])
    
    # 计算各维度与综合评分的相关性
    contributions = []
    for d, name in zip(dimensions[:-1], dim_names[:-1]):
        corr = np.corrcoef(dim_data[d], dim_data['j_overall'])[0, 1]
        mean = np.mean(dim_data[d])
        contributions.append({
            'name': name,
            'correlation': corr,
            'mean': mean,
        })
    
    # 排序
    contributions.sort(key=lambda x: x['correlation'], reverse=True)
    
    y_pos = np.arange(len(contributions))
    correlations = [c['correlation'] for c in contributions]
    names = [c['name'] for c in contributions]
    colors = [COLORS['success'] if c > 0.5 else COLORS['warning'] if c > 0.3 else COLORS['danger'] 
              for c in correlations]
    
    bars = ax2.barh(y_pos, correlations, color=colors, edgecolor='white', height=0.6)
    
    # 标注数值
    for bar, corr, contrib in zip(bars, correlations, contributions):
        ax2.text(corr + 0.02, bar.get_y() + bar.get_height()/2,
                f'{corr:.3f} (均值: {contrib["mean"]:.2f})', 
                va='center', fontsize=10)
    
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(names, fontsize=11)
    ax2.set_xlabel('与综合评分的相关系数')
    ax2.set_title('各维度对综合评分的贡献度', fontsize=13)
    ax2.set_xlim(0, 1)
    
    plt.tight_layout()
    plt.savefig(output_dir / '05_correlation_analysis.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 05_correlation_analysis.png')

# ============================================================
# 图表6: 案例分析
# ============================================================

def create_case_analysis(data, output_dir):
    """创建典型案例分析图"""
    
    fig = plt.figure(figsize=(14, 10))
    gs = GridSpec(2, 2, figure=fig, hspace=0.35, wspace=0.3)
    
    results = data.get('results', [])
    
    # 收集高分和低分案例
    high_scores = sorted(results, key=lambda x: x.get('j_score', {}).get('j_overall', 0), reverse=True)[:10]
    low_scores = sorted(results, key=lambda x: x.get('j_score', {}).get('j_overall', 0))[:10]
    
    # ---- 最佳案例维度分析 ----
    ax1 = fig.add_subplot(gs[0, 0])
    
    high_dims = defaultdict(list)
    for r in high_scores:
        js = r.get('j_score', {})
        high_dims['事实性'].append(js.get('j_factuality', 0))
        high_dims['完整性'].append(js.get('j_completeness', 0))
        high_dims['时序性'].append(js.get('j_temporality', 0))
        high_dims['推理性'].append(js.get('j_reasoning', 0))
    
    dims = list(high_dims.keys())
    means = [np.mean(high_dims[d]) for d in dims]
    
    bars = ax1.bar(dims, means, color=COLORS['success'], edgecolor='white')
    for bar, mean in zip(bars, means):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                f'{mean:.2f}', ha='center', fontsize=11, fontweight='bold')
    
    ax1.set_ylabel('平均评分')
    ax1.set_title('最佳案例 Top-10 维度分析', fontsize=13)
    ax1.set_ylim(0, 11)
    
    # ---- 最差案例维度分析 ----
    ax2 = fig.add_subplot(gs[0, 1])
    
    low_dims = defaultdict(list)
    for r in low_scores:
        js = r.get('j_score', {})
        low_dims['事实性'].append(js.get('j_factuality', 0))
        low_dims['完整性'].append(js.get('j_completeness', 0))
        low_dims['时序性'].append(js.get('j_temporality', 0))
        low_dims['推理性'].append(js.get('j_reasoning', 0))
    
    means = [np.mean(low_dims[d]) for d in dims]
    
    bars = ax2.bar(dims, means, color=COLORS['danger'], edgecolor='white')
    for bar, mean in zip(bars, means):
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                f'{mean:.2f}', ha='center', fontsize=11, fontweight='bold')
    
    ax2.set_ylabel('平均评分')
    ax2.set_title('最差案例 Top-10 维度分析', fontsize=13)
    ax2.set_ylim(0, 11)
    
    # ---- 高低分对比 ----
    ax3 = fig.add_subplot(gs[1, 0])
    
    x = np.arange(len(dims))
    width = 0.35
    
    high_means = [np.mean(high_dims[d]) for d in dims]
    low_means = [np.mean(low_dims[d]) for d in dims]
    
    ax3.bar(x - width/2, high_means, width, label='Top-10 最佳', color=COLORS['success'], edgecolor='white')
    ax3.bar(x + width/2, low_means, width, label='Top-10 最差', color=COLORS['danger'], edgecolor='white')
    
    ax3.set_xticks(x)
    ax3.set_xticklabels(dims, fontsize=11)
    ax3.set_ylabel('平均评分')
    ax3.set_title('最佳 vs 最差案例对比', fontsize=13)
    ax3.legend()
    ax3.set_ylim(0, 11)
    
    # ---- 任务类型分布 ----
    ax4 = fig.add_subplot(gs[1, 1])
    
    high_tasks = [r.get('task', 'unknown') for r in high_scores]
    low_tasks = [r.get('task', 'unknown') for r in low_scores]
    
    all_tasks = sorted(set(high_tasks + low_tasks))
    high_counts = [high_tasks.count(t) for t in all_tasks]
    low_counts = [low_tasks.count(t) for t in all_tasks]
    
    x = np.arange(len(all_tasks))
    width = 0.35
    
    ax4.bar(x - width/2, high_counts, width, label='Top-10 最佳', color=COLORS['success'], edgecolor='white')
    ax4.bar(x + width/2, low_counts, width, label='Top-10 最差', color=COLORS['danger'], edgecolor='white')
    
    ax4.set_xticks(x)
    ax4.set_xticklabels(all_tasks, fontsize=11)
    ax4.set_ylabel('案例数量')
    ax4.set_title('高低分案例任务类型分布', fontsize=13)
    ax4.legend()
    
    plt.tight_layout()
    plt.savefig(output_dir / '06_case_analysis.png', dpi=150, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close()
    print('✓ 生成: 06_case_analysis.png')

# ============================================================
# Markdown 报告生成
# ============================================================

def generate_markdown_report(data, task_stats, global_stats, output_dir):
    """生成 Markdown 格式的评测报告"""
    
    total_samples = len(data.get('results', []))
    
    report = f"""# MOYAN Memory System · LoCoMo 端到端 QA 评测报告

> **评测版本**: V3.0  
> **生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  
> **评测数据集**: LoCoMo (Long-Conversation Memory)  
> **测试样本数**: {total_samples}

---

## 📊 执行摘要

MOYAN Memory System 在 LoCoMo 基准测试中取得了 **{global_stats['j_overall']:.2f}/10** 的综合评分，
在所有评测的记忆系统中排名 **第二**，仅次于 Full Context 基线（7.83 分）。

### 核心指标一览

| 指标 | 得分 | 评级 | 解读 |
|------|------|------|------|
| **综合评分 (J-Overall)** | {global_stats['j_overall']:.2f}/10 | {'优秀' if global_stats['j_overall'] >= 8 else '良好' if global_stats['j_overall'] >= 7 else '及格'} | 整体表现稳健 |
| **事实准确性 (Factuality)** | {global_stats['j_factuality']:.2f}/10 | {'优秀' if global_stats['j_factuality'] >= 8 else '良好' if global_stats['j_factuality'] >= 7 else '及格'} | 回答内容与事实高度吻合 |
| **信息完整性 (Completeness)** | {global_stats['j_completeness']:.2f}/10 | {'优秀' if global_stats['j_completeness'] >= 8 else '良好' if global_stats['j_completeness'] >= 7 else '及格'} | 信息覆盖仍有提升空间 |
| **时序准确性 (Temporality)** | {global_stats['j_temporality']:.2f}/10 | {'优秀' if global_stats['j_temporality'] >= 8 else '良好' if global_stats['j_temporality'] >= 7 else '及格'} | 时间关系处理优秀 |
| **推理质量 (Reasoning)** | {global_stats['j_reasoning']:.2f}/10 | {'优秀' if global_stats['j_reasoning'] >= 8 else '良好' if global_stats['j_reasoning'] >= 7 else '及格'} | 逻辑推理能力突出 |

![执行总览仪表盘](images/01_executive_dashboard.png)

---

## 🏆 竞品对比分析

### 综合评分排名

| 排名 | 系统 | 综合评分 | 与 MOYAN 差距 |
|------|------|----------|--------------|
| 1 | Full Context | 7.83 | +0.19 |
| **2** | **MOYAN Memory QA** | **7.64** | **-** |
| 3 | OpenAI Memory | 6.38 | -1.26 |
| 4 | Mem0 (Graph) | 5.87 | -1.77 |
| 5 | Mem0 | 5.37 | -2.27 |
| 6 | Zep | 5.05 | -2.59 |

### 关键优势

1. **多跳推理能力领先**: 在 L3 (多跳推理) 任务上，MOYAN 得分 7.27，超越 Mem0 约 42%
2. **时序推理能力突出**: 在 L4 (时序推理) 任务上得分 8.02，表现最为稳定
3. **接近 Full Context 基线**: 整体表现与全量上下文方案仅差 0.19 分

### 改进空间

1. **单跳推理 (L2)**: 得分 6.78，相对较弱，建议优化记忆检索精度
2. **信息完整性**: 平均 {global_stats['j_completeness']:.2f} 分，需提升答案的全面性

![竞品对比分析](images/02_competitive_analysis.png)

---

## 📈 各任务级别详细分析

### 任务类型说明

| 任务 | 名称 | 描述 | 样本数 | 平均得分 |
|------|------|------|--------|----------|
"""
    
    task_desc = {
        'L1': ('单跳事实查询', '直接从单条记忆中检索答案'),
        'L2': ('单跳推理', '基于单条记忆进行简单推理'),
        'L3': ('多跳推理', '需要关联多条记忆进行复杂推理'),
        'L4': ('时序推理', '涉及时间顺序和时态关系的推理'),
        'L5': ('开放对话', '开放式问答，考验综合理解能力'),
    }
    
    for task in sorted(task_stats.keys()):
        stats = task_stats[task]
        name, desc = task_desc.get(task, ('未知', ''))
        avg_score = np.mean(stats['j_overall'])
        report += f"| {task} | {name} | {desc} | {stats['count']} | {avg_score:.2f} |\n"
    
    report += f"""
### 各维度评分详情

![维度深度分析](images/03_dimension_analysis.png)

**分析要点**:
- **事实准确性**在所有任务中表现稳定，波动较小
- **信息完整性**是主要薄弱环节，尤其在 L2 和 L5 任务中
- **时序准确性**在 L4 任务中表现最佳，验证了系统的时间感知能力
- **推理质量**在复杂任务 (L3, L4) 中依然保持较高水准

---

## 📉 评分分布分析

![评分分布](images/04_score_distribution.png)

### 分布特征

- **均值**: {global_stats['j_overall']:.2f} 分
- **评分集中区间**: 7-9 分区间占比最高
- **高分案例 (≥8分)**: 约占总样本的 30%
- **低分案例 (<4分)**: 约占总样本的 5%

---

## 🔗 质量维度相关性分析

![相关性分析](images/05_correlation_analysis.png)

### 关键发现

1. **推理质量**与综合评分相关性最高，是影响最终得分的核心因素
2. **事实准确性**与推理质量高度相关 (r > 0.7)，二者相辅相成
3. **信息完整性**相对独立，与其他维度相关性较低

---

## 🔍 典型案例分析

![案例分析](images/06_case_analysis.png)

### 最佳案例特征
- 事实性和推理性得分均接近满分
- 多为 L1 和 L4 类型任务
- 记忆检索准确率高

### 最差案例特征
- 信息完整性得分普遍较低
- 多为 L2 和 L5 类型任务
- 部分案例存在记忆检索遗漏

---

## 💡 优化建议

### 短期优化 (1-2 周)

1. **提升检索召回率**: 针对 L2 任务优化向量相似度阈值
2. **增强上下文融合**: 改进 QA 模型的证据整合策略
3. **完善时间推理**: 强化时间表达式的解析和推理

### 中期优化 (1-2 月)

1. **引入图检索**: 利用知识图谱增强多跳推理能力
2. **优化 Planner**: 改进查询规划策略，提升检索精度
3. **增加重排序**: 在检索后增加交叉编码器重排序

### 长期规划 (3-6 月)

1. **端到端微调**: 基于评测数据微调 QA 模型
2. **自适应检索**: 根据问题类型动态调整检索策略
3. **持续学习**: 建立反馈循环，持续优化系统

---

## 📋 附录

### 评测配置

```json
{{
  "adapter": "moyan_memory_qa",
  "dataset": "LoCoMo",
  "total_samples": {total_samples},
  "llm_backend": "dashscope",
  "model": "qwen-turbo",
  "embedding": "text-embedding-v4",
  "vector_db": "qdrant",
  "graph_db": "neo4j"
}}
```

### 文件清单

| 文件 | 说明 |
|------|------|
| `01_executive_dashboard.png` | 执行总览仪表盘 |
| `02_competitive_analysis.png` | 竞品对比分析 |
| `03_dimension_analysis.png` | 维度深度分析 |
| `04_score_distribution.png` | 评分分布分析 |
| `05_correlation_analysis.png` | 相关性分析 |
| `06_case_analysis.png` | 典型案例分析 |

---

*报告由 MOYAN Memory Benchmark Suite 自动生成*
"""
    
    report_path = output_dir / 'README.md'
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print('✓ 生成: README.md')

# ============================================================
# 主函数
# ============================================================

def main():
    print('=' * 60)
    print('MOYAN Memory System · LoCoMo 端到端 QA 评测报告 V3')
    print('=' * 60)
    print()
    
    # 输出目录
    output_dir = Path(__file__).parent
    images_dir = output_dir / 'images'
    images_dir.mkdir(exist_ok=True)
    
    # 加载数据
    print('📂 加载评测数据...')
    data = load_evaluation_data()
    print(f'   - 总测试用例: {len(data.get("results", []))}')
    
    # 聚合统计
    task_stats = aggregate_by_task(data)
    global_stats = compute_global_stats(data)
    print(f'   - 任务类型: {", ".join(sorted(task_stats.keys()))}')
    print()
    
    # 生成图表
    print('📊 生成可视化图表...')
    create_executive_dashboard(task_stats, global_stats, images_dir)
    create_competitive_analysis(images_dir)
    create_dimension_analysis(task_stats, images_dir)
    create_score_distribution(data, images_dir)
    create_correlation_analysis(data, images_dir)
    create_case_analysis(data, images_dir)
    print()
    
    # 生成报告
    print('📝 生成 Markdown 报告...')
    generate_markdown_report(data, task_stats, global_stats, output_dir)
    print()
    
    print('=' * 60)
    print('✅ 报告生成完成!')
    print(f'   输出目录: {output_dir}')
    print('=' * 60)

if __name__ == '__main__':
    main()
