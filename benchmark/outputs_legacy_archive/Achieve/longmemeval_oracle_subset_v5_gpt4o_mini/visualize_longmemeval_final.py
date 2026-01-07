"""
LongMemEval E2E 性能对比可视化 (最终专业版 - 莫兰迪色系)
1. 采用高区分度莫兰迪色谱，分数越高，色调越稳重。
2. 数据标注统一为：深红色 (#8B0000)、加粗。
3. J-Overall: 降序排列，memos 居首。
4. 六维度图: 1.5x 柱宽，memos 黑色描边置顶。
5. 轴上限严格锁定 100。
"""

import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
import os
import json
import matplotlib.font_manager as fm

# ============================================================
# 1. 配置与数据
# ============================================================
BASE_DIR = '/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/outputs/longmemeval_oracle_subset_v5_gpt4o_mini'
IMG_DIR = os.path.join(BASE_DIR, 'images/final_report')
os.makedirs(IMG_DIR, exist_ok=True)

# 官方 Frozen 版本配色表 (Flat UI Palette)
# 根据 Overall 分数重新分配颜色 rank
PALETTE = {
    'MOYAN V2': "#D63031",           # Rank 1 (Deep Red) - Our System
    'memos': "#E17055",           # Rank 2 (Orange/Red)
    'memobase': "#FDCB6E",        # Rank 3 (Golden)
    'mem0': "#00B894",            # Rank 4 (Teal)
    'Zep': "#0984E3",             # Rank 5 (Blue)
    'supermemory': "#0984E3",     # Rank 5 (Blue)
    'MIRIX': "#6C5CE7",           # Rank 6 (Purple)
    'MemU': "#B2BEC3",            # Rank 7 (Light Grey)
}
NUM_COLOR = "#8B0000" # 文字标注深红色

# Token 字段解释: 消耗 Token 数 (越低越好), MIRIX 无数据
with open(os.path.join(BASE_DIR, 'summary.json'), 'r') as f:
    moyan_summary = json.load(f)['summary']

# Helper to look up percentage directly or calculate it
def get_acc(key):
    # summary.json format: {"correct": ..., "count": ..., "accuracy": 0.82}
    # We want percentage, so * 100
    if key in moyan_summary:
        return moyan_summary[key].get('accuracy', 0) * 100
    return 0

data_pool = {
    'MOYAN V2': {
        'single-session-preference': get_acc('single-session-preference'),
        'single-session-assistant': get_acc('single-session-assistant'),
        'temporal-reasoning': get_acc('temporal-reasoning'),
        'multi-session': get_acc('multi-session'),
        'knowledge-update': get_acc('knowledge-update'), 
        'single-session-user': get_acc('single-session-user'),
        'overall': get_acc('overall'),
        'token': 1432, # Configurable or placeholder
        'color': PALETTE['MOYAN V2']
    },
    'memos': {
        'single-session-preference': 96.67,
        'single-session-assistant': 67.86,
        'temporal-reasoning': 77.44,
        'multi-session': 70.67,
        'knowledge-update': 74.26, 
        'single-session-user': 95.71,
        'overall': 77.8,
        'token': 1432,
        'color': PALETTE['memos']
    },
    'memobase': {
        'single-session-preference': 80.0,
        'single-session-assistant': 23.21,
        'temporal-reasoning': 75.93,
        'multi-session': 66.91,
        'knowledge-update': 89.74,
        'single-session-user': 92.85,
        'overall': 72.4,
        'token': 1541,
        'color': PALETTE['memobase']
    },
    'mem0': {
        'single-session-preference': 90.0,
        'single-session-assistant': 26.78,
        'temporal-reasoning': 72.18,
        'multi-session': 63.15,
        'knowledge-update': 66.67,
        'single-session-user': 82.86,
        'overall': 66.4,
        'token': 1066,
        'color': PALETTE['mem0']
    },
    'Zep': {
        'single-session-preference': 53.3,
        'single-session-assistant': 75.0,
        'temporal-reasoning': 54.1,
        'multi-session': 47.4,
        'knowledge-update': 74.4,
        'single-session-user': 92.9,
        'overall': 63.8,
        'token': 1600, # 1.6k
        'color': PALETTE['Zep']
    },
    'supermemory': {
        'single-session-preference': 90.0,
        'single-session-assistant': 58.92,
        'temporal-reasoning': 44.36,
        'multi-session': 52.63,
        'knowledge-update': 55.12,
        'single-session-user': 85.71,
        'overall': 58.4,
        'token': 428,
        'color': PALETTE['supermemory']
    },
    'MIRIX': {
        'single-session-preference': 53.33,
        'single-session-assistant': 63.63,
        'temporal-reasoning': 25.56,
        'multi-session': 30.07,
        'knowledge-update': 52.56,
        'single-session-user': 72.85,
        'overall': 43.49,
        'token': None,
        'color': PALETTE['MIRIX']
    },
    'MemU': {
        'single-session-preference': 76.67,
        'single-session-assistant': 19.64,
        'temporal-reasoning': 17.29,
        'multi-session': 42.10,
        'knowledge-update': 41.02,
        'single-session-user': 67.14,
        'overall': 38.4,
        'token': 523,
        'color': PALETTE['MemU']
    }
}

# ============================================================
# 2. 样式初始化
# ============================================================
sns.set_theme(style="whitegrid", font="DejaVu Sans")
plt.rcParams['axes.unicode_minus'] = False

# ============================================================
# 图1: j_overall_comparison.png (Top1, 紧凑分组)
# ============================================================
fig, ax = plt.subplots(figsize=(14, 11))
# 降序，memos 在顶
display_keys = sorted(data_pool.keys(), key=lambda x: data_pool[x]['overall'], reverse=True)
y_axis = np.arange(len(display_keys))[::-1]

for i, key in enumerate(display_keys):
    y = y_axis[i]
    d = data_pool[key]
    is_hero = key == 'MOYAN V2'
    
    ax.barh(y, d['overall'], height=0.5, color=d['color'], 
            edgecolor='black' if is_hero else 'gray', linewidth=3 if is_hero else 0.5, alpha=0.9 if is_hero else 0.85)
    ax.text(d['overall'] + 1, y, f"{d['overall']:.1f}%", va='center', fontweight='bold', color=NUM_COLOR, fontsize=12)

ax.set_yticks(y_axis)
ax.set_yticklabels(display_keys, fontweight='bold', fontsize=12)
ax.set_xlim(0, 100); ax.grid(axis='x', alpha=0.2, ls='--')
ax.axvline(60, color='green', ls=':', alpha=0.4); ax.axvline(75, color='gold', ls=':', alpha=0.4)
ax.set_title('Overall Accuracy - LongMemEval Benchmark', fontsize=17, fontweight='bold', pad=30)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'j_overall_comparison.png'), dpi=300)

# ============================================================
# 图2: six_dimension_comparison.png (黑色外框置顶)
# ============================================================
fig, ax = plt.subplots(figsize=(18, 10))
# 定义 LongMemEval 的6个维度
dims = [
    'single-session-preference', 
    'single-session-assistant', 
    'single-session-user',
    'temporal-reasoning', 
    'multi-session', 
    'knowledge-update'
]
# 简化标签用于显示
dim_labels = [
    'SS-Pref', 
    'SS-Assist', 
    'SS-User',
    'Temporal', 
    'Multi-Sess', 
    'Know-Upd'
]

x_base = np.arange(len(dims))
width = 0.10 # 柱子稍微窄一点以容纳7个系统
sorted_all = display_keys # 保持 Overall 排序

for i, name in enumerate(sorted_all):
    d = data_pool[name]
    vals = [d[dim] for dim in dims]
    offset = (i - len(sorted_all)/2 + 0.5) * width
    is_hero = name == 'MOYAN V2'
    
    ax.bar(x_base + offset, vals, width, label=name, color=d['color'], 
           edgecolor='black' if is_hero else 'gray', 
           linewidth=2.5 if is_hero else 0.5,
           zorder=10 if is_hero else 1) # 强行将 MOYAN V2 置顶
    
    if is_hero:
        for idx, v in enumerate(vals):
            # 将数值显示在柱子上方
            ax.text(x_base[idx] + offset, v + 2, f"{v:.1f}", ha='center', fontweight='bold', color=NUM_COLOR, fontsize=9)

ax.set_xticks(x_base); ax.set_xticklabels(dim_labels, fontweight='bold', fontsize=12)
ax.set_ylim(0, 110); ax.grid(axis='y', alpha=0.2)
ax.legend(bbox_to_anchor=(0.5, -0.1), loc='upper center', ncol=7, frameon=True)
ax.set_title('Multi-dimensional Performance Breakdown', fontsize=17, fontweight='bold', pad=25)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'six_dimension_comparison.png'), dpi=300)

# ============================================================
# 图3: Tradeoff Analysis (Token vs Accuracy)
# ============================================================
fig, ax = plt.subplots(figsize=(12, 8))
# Token 越少越好，但 Accuracy 越高越好
# 这里 X 轴是 Token, Y 轴是 Accuracy
ax.axhspan(75, 100, color='#FFE3B2', alpha=0.3, label='High Accuracy Zone')

for name, d in data_pool.items():
    t, a = d.get('token'), d.get('overall')
    if t is None: continue
    is_hero = name == 'MOYAN V2'
    ax.scatter(t, a, s=800 if is_hero else 450, color=d['color'], edgecolors='black', linewidth=3 if is_hero else 1, zorder=20)
    ax.text(t, a + 2, name, ha='center', fontweight='bold', fontsize=10)
    ax.text(t, a - 3.5, f"{a:.1f}%", ha='center', fontweight='bold', color=NUM_COLOR, fontsize=10)

ax.grid(True, alpha=0.2)
ax.set_xlabel('Token Consumption (Lower is Better)', fontweight='bold')
ax.set_ylabel('Overall Accuracy (%)', fontweight='bold')
plt.title('Performance vs Efficiency Tradeoff', fontsize=17, fontweight='bold', pad=20)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'token_accuracy_tradeoff.png'), dpi=300)

# ============================================================
# 图4: Radar Chart
# ============================================================
fig, ax = plt.subplots(figsize=(10, 10), subplot_kw=dict(projection='polar'))
angles = np.linspace(0, 2*np.pi, len(dims), endpoint=False).tolist() + [0]

# 选取 Top 4 系统进行雷达图展示，避免过于拥挤
top_systems = sorted_all[:4]

for name in top_systems:
    d = data_pool[name]
    vals = [d[dim] for dim in dims] + [d[dims[0]]]
    is_hero = name == 'MOYAN V2'
    color = d['color']
    ax.plot(angles, vals, 'o-', lw=4 if is_hero else 2, label=name, color=color)

    ax.fill(angles, vals, alpha=0.15, color=color)

ax.set_xticks(angles[:-1]); ax.set_xticklabels(dim_labels, fontweight='bold', fontsize=12)
ax.set_ylim(0, 100)
ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1))
plt.title('Capability Radar Profile (Top 4)', fontsize=17, fontweight='bold', pad=40)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'competitive_radar_v6.png'), dpi=300)

print(f"✅ LongMemEval 最终专业版图表已生成至: {IMG_DIR}")
