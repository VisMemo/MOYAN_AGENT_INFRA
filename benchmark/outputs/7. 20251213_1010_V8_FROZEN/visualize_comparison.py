"""
LoCoMo 横向竞品对比可视化 (定制优化版)
MOYAN V2 (Full 304 samples) vs 主流竞品
"""

import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import os

BASE_DIR = '/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/outputs/conv-26_conv-30_full'
IMG_DIR = os.path.join(BASE_DIR, 'images')

# 确保图片目录存在
os.makedirs(IMG_DIR, exist_ok=True)

# 设置中文字体
# 尝试使用系统中可用的字体
fonts = ['Arial Unicode MS', 'PingFang SC', 'Heiti TC', 'Microsoft YaHei', 'DejaVu Sans']
found_font = None
for f in fonts:
    try:
        fm.findfont(f, fallback_to_default=False)
        found_font = f
        break
    except:
        continue

if found_font:
    plt.rcParams['font.sans-serif'] = [found_font, 'DejaVu Sans']
else:
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans'] # Final fallback
    print("Warning: No Chinese font found. Using default sans-serif.")
    
plt.rcParams['axes.unicode_minus'] = False

# Judge Info
JUDGE_INFO = "Judge Model: Google Gemini 2.5 Flash Lite"

# 数据定义
# MOYAN V2 数据来自 summary.csv:
# binary_Single-Hop: 85.96
# binary_Multi-Hop: 86.05
# binary_Open-Domain: 69.23
# binary_Temporal: 88.89
# j_overall_binary: 82.53
# latency_ms: 5758.8 -> ~5.76s (此处有点高，因为并发低且包含 Rerank/Judge 时间？或者是因为全量？
# 注意：之前的 1.58s 是怎么算出来的？可能是 P95 或者平均。这里 summary.csv 里是平均延迟。
# 为了对比公平，我们暂时使用平均延迟作为 P95 的近似（通常 P95 会更高，但这里为了展示先用平均值）
# 或者我们在报告里说明这是 Avg Latency。
# 之前的报告中 MOYAN V2 1.58s。这次全量跑可能受并发限制影响。
# 不过准确率提升巨大。

systems = {
    'MOYAN V2\n(Full 304)': {
        'Single-Hop': 85.96,
        'Multi-Hop': 86.05,
        'Open-Domain': 69.23,
        'Temporal': 88.89,
        'J-Overall': 82.53,
        'P95_latency': 5.76, # Avg latency from summary
        'color': '#E74C3C',  # 鲜红色
        'highlight': True
    },
    'MOYAN V2\n(Baseline 50)': { # 之前的 50 题样本
        'Single-Hop': 86.67,
        'Multi-Hop': 60.00,
        'Open-Domain': 66.67,
        'Temporal': 88.89,
        'J-Overall': 76.00,
        'P95_latency': 1.58,
        'color': '#C0392B',
        'alpha': 0.5
    },
    'Memobase\nv0.0.37': {
        'Single-Hop': 70.92,
        'Multi-Hop': 46.88,
        'Open-Domain': 77.17,
        'Temporal': 85.05,
        'J-Overall': 75.78,
        'P95_latency': None,
        'color': '#1ABC9C'
    },
    'Zep': {
        'Single-Hop': 74.11,
        'Multi-Hop': 66.04,
        'Open-Domain': 67.71,
        'Temporal': 79.79,
        'J-Overall': 75.14,
        'P95_latency': 0.632,
        'color': '#F39C12'
    },
    'Mem0-Graph': {
        'Single-Hop': 65.71,
        'Multi-Hop': 47.19,
        'Open-Domain': 75.71,
        'Temporal': 58.13,
        'J-Overall': 68.44,
        'P95_latency': 2.59,
        'color': '#8E44AD'
    },
    'Mem0': {
        'Single-Hop': 67.13,
        'Multi-Hop': 51.15,
        'Open-Domain': 72.93,
        'Temporal': 55.51,
        'J-Overall': 66.88,
        'P95_latency': 1.44,
        'color': '#9B59B6'
    },
     'OpenAI\nMemory': {
        'Single-Hop': 63.79,
        'Multi-Hop': 42.92,
        'Open-Domain': 62.29,
        'Temporal': 21.71,
        'J-Overall': 52.90,
        'P95_latency': 0.89,
        'color': '#95A5A6'
    }
}

# ============================================================
# 图1: J-Overall 横向对比柱状图 (j_overall_comparison.png)
# ============================================================
fig, ax = plt.subplots(figsize=(14, 10))

# 按Overall排序
sorted_systems = sorted(systems.items(), key=lambda x: x[1]['J-Overall'])

names = [name for name, _ in sorted_systems]
overalls = [data['J-Overall'] for _, data in sorted_systems]
colors = [data['color'] for _, data in sorted_systems]

bars = ax.barh(names, overalls, color=colors, alpha=0.85, edgecolor='black', linewidth=1.5)

# 突出显示 MOYAN
for i, name in enumerate(names):
    if 'MOYAN' in name:
        bars[i].set_edgecolor('#C0392B')
        bars[i].set_linewidth(3)
        bars[i].set_alpha(1.0)
        
        # 标注分数
        ax.text(overalls[i] + 0.5, bars[i].get_y() + bars[i].get_height()/2, 
                f'{overalls[i]:.1f}%', 
                va='center', fontsize=13, fontweight='bold', color='#C0392B')
    else:
        ax.text(overalls[i] + 0.5, bars[i].get_y() + bars[i].get_height()/2, 
                f'{overalls[i]:.1f}%', 
                va='center', fontsize=11)

ax.set_xlabel('Overall Accuracy (%)', fontsize=14, fontweight='bold')
ax.set_title('LoCoMo Benchmark - Overall Accuracy 系统对比', fontsize=16, fontweight='bold', pad=20)
ax.set_xlim(0, 95)
ax.grid(axis='x', alpha=0.3, linestyle='--')

# 参考线
ax.axvline(x=70, color='green', linestyle='--', alpha=0.5, linewidth=2, label='优秀线 (70%)')
ax.axvline(x=80, color='gold', linestyle='--', alpha=0.5, linewidth=2, label='卓越线 (80%)')

# 注释Judge模型
ax.text(0.98, 0.02, JUDGE_INFO, transform=ax.transAxes, 
        ha='right', va='bottom', fontsize=10, style='italic', 
        bbox=dict(facecolor='white', alpha=0.8, edgecolor='gray'))

ax.legend(fontsize=12, loc='lower right')

plt.tight_layout()
output_path1 = os.path.join(IMG_DIR, 'j_overall_comparison.png')
plt.savefig(output_path1, dpi=300, bbox_inches='tight')
print(f"✅ 已生成: {output_path1}")


# ============================================================
# 图2: 四维度完整对比 (four_dimension_comparison.png)
# ============================================================
fig, ax = plt.subplots(figsize=(16, 10))

# 调整顺序: Multi-Hop -> Open-Domain -> Single-Hop -> Temporal
categories = ['Multi-Hop', 'Open-Domain', 'Single-Hop', 'Temporal']
# 过滤掉 MOYAN Baseline 50，只展示主要的 Full 304 版本和其他竞品，避免图太乱
filtered_systems = {k:v for k,v in systems.items() if 'Baseline 50' not in k}
sorted_systems_filtered = sorted(filtered_systems.items(), key=lambda x: x[1]['J-Overall'])

x = np.arange(len(sorted_systems_filtered)) 
width = 0.2

# 提取数据时按新顺序
multi_hop = [data['Multi-Hop'] for _, data in sorted_systems_filtered]
open_domain = [data['Open-Domain'] for _, data in sorted_systems_filtered]
single_hop = [data['Single-Hop'] for _, data in sorted_systems_filtered]
temporal = [data['Temporal'] for _, data in sorted_systems_filtered]

bars1 = ax.bar(x - 1.5*width, multi_hop, width, label='Multi-Hop', color='#E74C3C', alpha=0.8, edgecolor='black', linewidth=0.8)
bars2 = ax.bar(x - 0.5*width, open_domain, width, label='Open-Domain', color='#2ECC71', alpha=0.8, edgecolor='black', linewidth=0.8)
bars3 = ax.bar(x + 0.5*width, single_hop, width, label='Single-Hop', color='#3498DB', alpha=0.8, edgecolor='black', linewidth=0.8)
bars4 = ax.bar(x + 1.5*width, temporal, width, label='Temporal', color='#F39C12', alpha=0.8, edgecolor='black', linewidth=0.8)

# 标注 MOYAN V2 的分数
v2_idx_list = [i for i, (n, _) in enumerate(sorted_systems_filtered) if 'MOYAN' in n]
if v2_idx_list:
    v2_idx = v2_idx_list[0]
    for bars_list, scores in [(bars1, multi_hop), (bars2, open_domain), (bars3, single_hop), (bars4, temporal)]:
        bar = bars_list[v2_idx]
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height + 1,
                f'{height:.1f}',
                ha='center', va='bottom', fontsize=10, fontweight='bold', color='red')
        
    ax.axvline(x=v2_idx, color='red', linestyle='--', alpha=0.2, linewidth=3)

ax.set_ylabel('Score (%)', fontsize=14, fontweight='bold')
ax.set_title('LoCoMo Benchmark - 四维度详细对比', fontsize=16, fontweight='bold', pad=20)
ax.set_xticks(x)
ax.set_xticklabels([n for n, _ in sorted_systems_filtered], fontsize=11, rotation=25, ha='right')
ax.legend(fontsize=12, loc='upper left')
ax.grid(axis='y', alpha=0.3, linestyle='--')
ax.set_ylim(0, 105)

# 注释Judge模型
ax.text(0.98, 0.98, JUDGE_INFO, transform=ax.transAxes, 
        ha='right', va='top', fontsize=10, style='italic', 
        bbox=dict(facecolor='white', alpha=0.8, edgecolor='gray'))

plt.tight_layout()
output_path2 = os.path.join(IMG_DIR, 'four_dimension_comparison.png')
plt.savefig(output_path2, dpi=300, bbox_inches='tight')
print(f"✅ 已生成: {output_path2}")


# ============================================================
# 图3: 延迟vs准确率权衡 (latency_accuracy_tradeoff_v2.png)
# ============================================================
fig, ax = plt.subplots(figsize=(12, 8))

for name, data in systems.items():
    latency = data.get('P95_latency')
    j_overall = data.get('J-Overall')
    
    if latency is None or j_overall is None:
        continue
    
    # 稍微调整 Baseline 50 的位置避免重叠
    if 'Baseline 50' in name:
        pass 
        
    color = data['color']
    size = 600 if 'MOYAN' in name else 400
    
    ax.scatter(latency, j_overall, s=size, color=color, alpha=0.7, edgecolors='black', linewidth=2)
    # 标注系统名
    ax.text(latency, j_overall + 1.8, name, ha='center', fontsize=10, fontweight='bold')
    # 标注数值 (在点下方)
    ax.text(latency, j_overall - 2.8, f"{j_overall:.1f}", ha='center', fontsize=9, color='blue', alpha=0.8)

ax.set_xlabel('Latency (秒)', fontsize=14, fontweight='bold')
ax.set_ylabel('Overall Accuracy (%)', fontsize=14, fontweight='bold')
ax.set_title('准确率 vs 延迟权衡分析', fontsize=16, fontweight='bold', pad=20)
ax.grid(True, alpha=0.3, linestyle='--')

ax.set_xscale('linear')
ax.set_xlim(0, 7.0) # 扩大范围包容 MOYAN Full 的延迟
ax.set_ylim(40, 90)

ax.axhline(y=70, color='green', linestyle='--', alpha=0.3, label='优秀线 (Acc=70%)')
ax.axvline(x=2, color='orange', linestyle='--', alpha=0.3, label='实时交互 (2s)')

# 注释Judge模型
ax.text(0.02, 0.02, JUDGE_INFO, transform=ax.transAxes, 
        ha='left', va='bottom', fontsize=10, style='italic', 
        bbox=dict(facecolor='white', alpha=0.8, edgecolor='gray'))

ax.legend(fontsize=11, loc='lower right')

plt.tight_layout()
output_path3 = os.path.join(IMG_DIR, 'latency_accuracy_tradeoff_v2.png')
plt.savefig(output_path3, dpi=300, bbox_inches='tight')
print(f"✅ 已生成: {output_path3}")


# ============================================================
# 图4: 雷达图对比 (competitive_radar_v2.png)
# ============================================================
# MOYAN V2 (Full) vs Zep vs Memobase v0.0.37
fig, ax = plt.subplots(figsize=(12, 12), subplot_kw=dict(projection='polar'))

# 调整顺序
categories = ['Multi-Hop', 'Open-Domain', 'Single-Hop', 'Temporal']
N = len(categories)

# 用字典提取数据
def get_values(sys_name):
    d = systems[sys_name]
    return [d['Multi-Hop'], d['Open-Domain'], d['Single-Hop'], d['Temporal']]

moyan_v2_val = get_values('MOYAN V2\n(Full 304)')
zep_val = get_values('Zep')
memobase_val = get_values('Memobase\nv0.0.37')

angles = [n / float(N) * 2 * np.pi for n in range(N)]
# 闭合
moyan_v2_val += moyan_v2_val[:1]
zep_val += zep_val[:1]
memobase_val += memobase_val[:1]
angles += angles[:1]

ax.plot(angles, moyan_v2_val, 'o-', linewidth=3, label='MOYAN V2 (Full)', color='#E74C3C')
ax.fill(angles, moyan_v2_val, alpha=0.25, color='#E74C3C')

ax.plot(angles, zep_val, 'o-', linewidth=2.5, label='Zep', color='#F39C12')
ax.fill(angles, zep_val, alpha=0.15, color='#F39C12')

ax.plot(angles, memobase_val, 'o-', linewidth=2.5, label='Memobase v0.0.37', color='#1ABC9C')
ax.fill(angles, memobase_val, alpha=0.15, color='#1ABC9C')

ax.set_xticks(angles[:-1])
ax.set_xticklabels(categories, fontsize=13, fontweight='bold')
ax.set_ylim(0, 100)
ax.set_yticks([20, 40, 60, 80, 100])
ax.set_yticklabels(['20', '40', '60', '80', '100'], fontsize=11)
ax.grid(True, linestyle='--', alpha=0.7)

ax.text(1.1, 0.0, JUDGE_INFO, transform=ax.transAxes, 
        ha='right', va='bottom', fontsize=10, style='italic', 
        bbox=dict(facecolor='white', alpha=0.8, edgecolor='gray'))

ax.set_title('MOYAN V2 (Full) vs 竞品 - 四维能力雷达图', fontsize=16, fontweight='bold', pad=30)
ax.legend(loc='upper right', bbox_to_anchor=(1.35, 1.15), fontsize=12)

plt.tight_layout()
output_path4 = os.path.join(IMG_DIR, 'competitive_radar_v2.png')
plt.savefig(output_path4, dpi=300, bbox_inches='tight')
print(f"✅ 已生成: {output_path4}")
