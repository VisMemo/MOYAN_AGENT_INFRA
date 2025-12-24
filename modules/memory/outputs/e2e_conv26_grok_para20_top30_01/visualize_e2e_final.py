"""
LoCoMo E2E 性能对比可视化 (最终专业版 - 莫兰迪色系)
1. 采用高区分度莫兰迪色谱，分数越高，色调越稳重。
2. 数据标注统一为：深红色 (#8B0000)、加粗。
3. J-Overall: 降序排列，MOYAN 居首；MemU 官方/第三方紧贴并标注后缀。
4. 四维度图: 1.5x 柱宽，MOYAN 黑色描边置顶，MemU 3rd-party 灰度斜纹。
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
BASE_DIR = '/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/modules/memory/outputs/e2e_conv26_grok_para20_top30_01'
IMG_DIR = os.path.join(BASE_DIR, 'images/final_report')
os.makedirs(IMG_DIR, exist_ok=True)

# 官方 Frozen 版本配色表 (Flat UI Palette)
PALETTE = {
    'MOYAN V2': "#D63031",        # Top Highlight (Deep Red)
    'MemU (Official)': "#E17055", # Rank 2 (Orange/Red)
    'MemOS': "#FDCB6E",           # Rank 3 (Golden)
    'Memobase v0.0.37': "#00B894",# Rank 4 (Teal)
    'Zep': "#0984E3",             # Rank 5 (Blue)
    'Mem0-Graph': "#6C5CE7",      # Rank 6 (Purple)
    'Mem0': "#B2BEC3",            # Rank 7 (Light Grey)
    'MemU (3rd-party)': "#636E72",# Rank 8 (Grey)
    'OpenAI Memory': "#2D3436"    # Rank 9 (Dark Grey)
}
NUM_COLOR = "#8B0000" # 文字标注深红色

with open(os.path.join(BASE_DIR, 'aggregate_conv-26.json'), 'r') as f:
    real_data = json.load(f)

# 数据池与严格颜色绑定
data_pool = {
    'MOYAN V2': {'Single-Hop': real_data['by_task']['L4']['accuracy'] * 100, 'Multi-Hop': real_data['by_task']['L1']['accuracy'] * 100, 'Temporal': real_data['by_task']['L2']['accuracy'] * 100, 'Open-Domain': real_data['by_task']['L3']['accuracy'] * 100, 'J-Overall': real_data['accuracy'] * 100, 'P95_latency': real_data['latency']['retrieval_stage_ms']['p95_ms'] / 1000.0, 'color': PALETTE['MOYAN V2']},
    'MemU (Official)': {'Single-Hop': 88.30, 'Multi-Hop': 92.50, 'Open-Domain': 77.10, 'Temporal': 94.90, 'J-Overall': 88.20, 'P95_latency': None, 'color': PALETTE['MemU (Official)']},
    'MemU (3rd-party)': {'Single-Hop': 66.34, 'Multi-Hop': 63.12, 'Open-Domain': 50.00, 'Temporal': 27.10, 'J-Overall': 56.55, 'P95_latency': None, 'color': PALETTE['MemU (3rd-party)']},
    'Zep': {'Single-Hop': 74.11, 'Multi-Hop': 66.04, 'Open-Domain': 67.71, 'Temporal': 79.79, 'J-Overall': 75.14, 'P95_latency': 0.632, 'color': PALETTE['Zep']},
    'MemOS': {'Single-Hop': 81.09, 'Multi-Hop': 67.49, 'Open-Domain': 55.90, 'Temporal': 75.18, 'J-Overall': 75.80, 'P95_latency': None, 'color': PALETTE['MemOS']},
    'Memobase v0.0.37': {'Single-Hop': 70.92, 'Multi-Hop': 46.88, 'Open-Domain': 77.17, 'Temporal': 85.05, 'J-Overall': 75.78, 'P95_latency': None, 'color': PALETTE['Memobase v0.0.37']},
    'Mem0-Graph': {'Single-Hop': 65.71, 'Multi-Hop': 47.19, 'Open-Domain': 75.71, 'Temporal': 58.13, 'J-Overall': 68.44, 'P95_latency': 2.59, 'color': PALETTE['Mem0-Graph']},
    'Mem0': {'Single-Hop': 67.13, 'Multi-Hop': 51.15, 'Open-Domain': 72.93, 'Temporal': 55.51, 'J-Overall': 66.88, 'P95_latency': 1.44, 'color': PALETTE['Mem0']},
    'OpenAI Memory': {'Single-Hop': 63.79, 'Multi-Hop': 42.92, 'Open-Domain': 62.29, 'Temporal': 21.71, 'J-Overall': 52.90, 'P95_latency': 0.89, 'color': PALETTE['OpenAI Memory']}
}

# 移除旧的颜色分配逻辑
# sorted_names = sorted(...) 
# for i, name in enumerate(...): ...

# ============================================================
# 2. 样式初始化
# ============================================================
sns.set_theme(style="whitegrid", font="DejaVu Sans")
plt.rcParams['axes.unicode_minus'] = False

# ============================================================
# 图1: j_overall_comparison.png (Top1, 紧凑分组)
# ============================================================
fig, ax = plt.subplots(figsize=(14, 11))
# 降序，MOYAN 在顶
display_keys = sorted([k for k in data_pool if 'MemU' not in k], key=lambda x: data_pool[x]['J-Overall'], reverse=True)
display_list = display_keys[:1] + ['MemU_Group'] + display_keys[1:]
y_axis = np.arange(len(display_list))[::-1]

for i, key in enumerate(display_list):
    y = y_axis[i]
    if key == 'MemU_Group':
        off, t3rd = data_pool['MemU (Official)'], data_pool['MemU (3rd-party)']
        ax.barh(y + 0.2, off['J-Overall'], height=0.4, color=off['color'], edgecolor='black', alpha=1.0)
        ax.text(off['J-Overall'] + 1, y + 0.2, f"{off['J-Overall']:.1f}% (Official)", va='center', fontweight='bold', color=NUM_COLOR)
        ax.barh(y - 0.2, t3rd['J-Overall'], height=0.4, color=off['color'], edgecolor='black', alpha=0.6, hatch='////')
        ax.text(t3rd['J-Overall'] + 1, y - 0.2, f"{t3rd['J-Overall']:.1f}% (3rd-party)", va='center', fontweight='bold', color=NUM_COLOR)
    else:
        d = data_pool[key]
        is_moyan = 'MOYAN' in key
        ax.barh(y, d['J-Overall'], height=0.5, color=d['color'], 
                edgecolor='black' if is_moyan else 'gray', linewidth=3 if is_moyan else 0.5, alpha=0.9 if is_moyan else 0.85)
        ax.text(d['J-Overall'] + 1, y, f"{d['J-Overall']:.1f}%", va='center', fontweight='bold', color=NUM_COLOR, fontsize=12)

ax.set_yticks(y_axis)
ax.set_yticklabels([k if k != 'MemU_Group' else 'MemU' for k in display_list], fontweight='bold', fontsize=12)
ax.set_xlim(0, 100); ax.grid(axis='x', alpha=0.2, ls='--')
ax.axvline(70, color='green', ls=':', alpha=0.4); ax.axvline(80, color='gold', ls=':', alpha=0.4)
ax.set_title('Overall Accuracy - Competitive Landscape', fontsize=17, fontweight='bold', pad=30)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'j_overall_comparison.png'), dpi=300)

# ============================================================
# 图2: four_dimension_comparison.png (黑色外框置顶, 3rd-party斜纹)
# ============================================================
fig, ax = plt.subplots(figsize=(16, 9))
dims = ['Single-Hop', 'Multi-Hop', 'Temporal', 'Open-Domain']
x_base = np.arange(len(dims))
width = 0.075 # 1.5x 柱宽

sorted_all = sorted(data_pool.keys(), key=lambda k: data_pool[k]['J-Overall'], reverse=True)
for i, name in enumerate(sorted_all):
    d = data_pool[name]
    vals = [d[dim] for dim in dims]
    offset = (i - len(sorted_all)/2 + 0.5) * width
    is_moyan = 'MOYAN' in name
    is_3rd = '3rd-party' in name
    
    ax.bar(x_base + offset, vals, width, label=name.replace('\n', ' '), color=d['color'], 
           edgecolor='black' if is_moyan or is_3rd else 'none', 
           linewidth=2.5 if is_moyan else (0.8 if is_3rd else 0),
           hatch='////' if is_3rd else None,
           zorder=10 if is_moyan else 1) # 强行将 MOYAN 置顶
    
    if is_moyan:
        for idx, v in enumerate(vals):
            ax.text(x_base[idx] + offset, v + 2, f"{v:.1f}", ha='center', fontweight='bold', color=NUM_COLOR, fontsize=11)

ax.set_xticks(x_base); ax.set_xticklabels(dims, fontweight='bold', fontsize=13)
ax.set_ylim(0, 100); ax.grid(axis='y', alpha=0.2)
ax.legend(bbox_to_anchor=(0.5, -0.1), loc='upper center', ncol=5, frameon=True)
ax.set_title('Multi-dimensional Performance Breakdown', fontsize=17, fontweight='bold', pad=25)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'four_dimension_comparison.png'), dpi=300)

# ============================================================
# 图3: Tradeoff Analysis
# ============================================================
fig, ax = plt.subplots(figsize=(12, 8))
ax.axvspan(0, 2, color='#B2D8B2', alpha=0.3, label='Real-time Zone')
ax.axhspan(80, 100, color='#FFE3B2', alpha=0.3, label='Superior Zone')
for name, d in data_pool.items():
    l, a = d.get('P95_latency'), d.get('J-Overall')
    if l is None: continue
    is_moyan = 'MOYAN' in name
    ax.scatter(l, a, s=800 if is_moyan else 450, color=d['color'], edgecolors='black', linewidth=3 if is_moyan else 1, zorder=20)
    ax.text(l, a + 2, name, ha='center', fontweight='bold', fontsize=10)
    ax.text(l, a - 3.5, f"{a:.1f}%", ha='center', fontweight='bold', color=NUM_COLOR, fontsize=10)
ax.set_xlim(0, 3.5); ax.set_ylim(40, 100); ax.grid(True, alpha=0.2)
ax.set_xlabel('Latency (s)', fontweight='bold'); ax.set_ylabel('Accuracy (%)', fontweight='bold')
plt.title('Performance vs Efficiency Tradeoff', fontsize=17, fontweight='bold', pad=20)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'latency_accuracy_tradeoff_v2.png'), dpi=300)

# ============================================================
# 图4: Radar Chart
# ============================================================
fig, ax = plt.subplots(figsize=(10, 10), subplot_kw=dict(projection='polar'))
angles = np.linspace(0, 2*np.pi, len(dims), endpoint=False).tolist() + [0]
top_sys = [('MOYAN V2', PALETTE['MOYAN V2']), ('MemU (Official)', PALETTE['MemU (Official)']), ('Zep', PALETTE['Zep']), ('MemOS', PALETTE['MemOS'])]
for name, color in top_sys:
    d = data_pool[name]
    vals = [d[dim] for dim in dims] + [d[dims[0]]]
    ax.plot(angles, vals, 'o-', lw=4 if 'MOYAN' in name else 2, label=name, color=color)
    ax.fill(angles, vals, alpha=0.15, color=color)
ax.set_xticks(angles[:-1]); ax.set_xticklabels(dims, fontweight='bold', fontsize=14)
ax.set_ylim(0, 100); ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1))
plt.title('Capability Radar Profile', fontsize=17, fontweight='bold', pad=40)
plt.tight_layout(); plt.savefig(os.path.join(IMG_DIR, 'competitive_radar_v2.png'), dpi=300)

print(f"✅ 最终专业版图表已生成至: {IMG_DIR}")
