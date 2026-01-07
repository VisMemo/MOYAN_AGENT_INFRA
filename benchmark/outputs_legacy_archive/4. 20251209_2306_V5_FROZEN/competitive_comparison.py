"""
LoCoMo 横向竞品对比可视化
V5 (qwen-plus) vs 主流竞品
"""

import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# 数据定义 (来源: https://www.memobase.io/blog/ai-memory-benchmark)
systems = {
    'MOYAN V5\n(qwen-plus)': {
        'Single-Hop': 91.8,
        'Multi-Hop': 65.0,
        'Open-Domain': 59.2,
        'Temporal': 95.0,
        'J-Overall': 77.8,
        'P95_latency': 10.5,
        'color': '#E74C3C'  # 鲜红色突出
    },
    'Memobase\nv0.0.37': {
        'Single-Hop': 70.92,
        'Multi-Hop': 46.88,
        'Open-Domain': 77.17,
        'Temporal': 85.05,
        'J-Overall': 75.78,
        'P95_latency': None,  # 未公开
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
    'Memobase\nv0.0.32': {
        'Single-Hop': 63.83,
        'Multi-Hop': 52.08,
        'Open-Domain': 71.82,
        'Temporal': 80.37,
        'J-Overall': 70.91,
        'P95_latency': None,  # 未公开
        'color': '#3498DB'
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
    'LangMem': {
        'Single-Hop': 62.23,
        'Multi-Hop': 47.92,
        'Open-Domain': 71.12,
        'Temporal': 23.43,
        'J-Overall': 58.10,
        'P95_latency': 60.0,
        'color': '#E67E22'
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

# 图1: 三维度J-Score对比
fig, ax = plt.subplots(figsize=(14, 8))

x = np.arange(len(systems))
width = 0.25

# 过滤出有完整数据的系统
systems_with_data = {k: v for k, v in systems.items() 
                     if v['Multi-Hop'] is not None and v['Temporal'] is not None}

x_filtered = np.arange(len(systems_with_data))
names_filtered = list(systems_with_data.keys())

single_hop_scores = [systems_with_data[name]['Single-Hop'] for name in names_filtered]
multi_hop_scores = [systems_with_data[name]['Multi-Hop'] for name in names_filtered]
temporal_scores = [systems_with_data[name]['Temporal'] for name in names_filtered]

bars1 = ax.bar(x_filtered - width, single_hop_scores, width, label='Single-Hop', color='#3A86FF', alpha=0.8)
bars2 = ax.bar(x_filtered, multi_hop_scores, width, label='Multi-Hop', color='#FF006E', alpha=0.8)
bars3 = ax.bar(x_filtered + width, temporal_scores, width, label='Temporal', color='#FFBE0B', alpha=0.8)

# 添加数值标签
for bars in [bars1, bars2, bars3]:
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.1f}',
                ha='center', va='bottom', fontsize=9, fontweight='bold')

ax.set_ylabel('J-Score', fontsize=14, fontweight='bold')
ax.set_title('LoCoMo Benchmark - 系统对比 (J-Score)', fontsize=16, fontweight='bold', pad=20)
ax.set_xticks(x_filtered)
ax.set_xticklabels(names_filtered, fontsize=11)
ax.legend(fontsize=12, loc='upper right')
ax.grid(axis='y', alpha=0.3, linestyle='--')
ax.set_ylim(0, 105)

# 添加MOYAN优势标注
moyan_idx = names_filtered.index('MOYAN V5\n(qwen-plus)')
ax.axvline(x=moyan_idx, color='red', linestyle='--', alpha=0.3, linewidth=2)
ax.text(moyan_idx, 100, '★ MOYAN V5', ha='center', fontsize=11, 
        bbox=dict(boxstyle='round,pad=0.5', facecolor='yellow', alpha=0.7))

plt.tight_layout()
plt.savefig('images/competitive_jscore_v5.png', dpi=300, bbox_inches='tight')
print("✅ 已生成: competitive_jscore_v5.png")

# 图2: 延迟vs准确率权衡
fig, ax = plt.subplots(figsize=(12, 8))

for name, data in systems.items():
    # 如果有J-Overall直接使用，否则计算四维平均
    if 'J-Overall' in data and data['J-Overall'] is not None:
        j_overall = data['J-Overall']
    elif data['Multi-Hop'] is not None and data['Temporal'] is not None:
        # J-Overall = (Single-Hop + Multi-Hop + Open-Domain + Temporal) / 4
        j_overall = (data['Single-Hop'] + data['Multi-Hop'] + data.get('Open-Domain', 0) + data['Temporal']) / 4
    else:
        continue  # 跳过没有足够数据的系统
    
    latency = data['P95_latency']
    if latency is None:
        continue  # 跳过没有延迟数据的系统
    
    color = data['color']
    
    # 绘制点
    ax.scatter(latency, j_overall, s=500, color=color, alpha=0.7, edgecolors='black', linewidth=2)
    
    # 添加标签
    ax.text(latency, j_overall + 2, name, ha='center', fontsize=10, fontweight='bold')

ax.set_xlabel('P95 延迟 (秒)', fontsize=14, fontweight='bold')
ax.set_ylabel('J-Overall Score', fontsize=14, fontweight='bold')
ax.set_title('准确率 vs 延迟权衡分析', fontsize=16, fontweight='bold', pad=20)
ax.grid(True, alpha=0.3, linestyle='--')
ax.set_xscale('log')
ax.set_xlim(0.5, 70)
ax.set_ylim(30, 90)

# 添加帕累托前沿参考线
ax.axhline(y=70, color='green', linestyle='--', alpha=0.3, label='优秀线 (J=70)')
ax.axvline(x=5, color='orange', linestyle='--', alpha=0.3, label='可接受延迟 (5s)')

# 标注MOYAN优势区域
ax.fill_between([0.5, 15], 70, 90, alpha=0.1, color='green', label='MOYAN优势区域')

ax.legend(fontsize=11, loc='lower left')

plt.tight_layout()
plt.savefig('images/latency_accuracy_tradeoff_v5.png', dpi=300, bbox_inches='tight')
print("✅ 已生成: latency_accuracy_tradeoff_v5.png")

# 图3: 雷达图对比 (MOYAN vs Zep vs Memobase v0.0.37)
# 数据来源: https://www.memobase.io/blog/ai-memory-benchmark
fig, ax = plt.subplots(figsize=(12, 12), subplot_kw=dict(projection='polar'))

categories = ['Single-Hop', 'Multi-Hop', 'Open-Domain', 'Temporal']
N = len(categories)

# MOYAN数据
moyan_values = [91.8, 65.0, 59.2, 95.0]
# Zep数据
zep_values = [74.11, 66.04, 67.71, 79.79]
# Memobase v0.0.37数据
memobase_values = [70.92, 46.88, 77.17, 85.05]

# 计算角度
angles = [n / float(N) * 2 * np.pi for n in range(N)]
moyan_values += moyan_values[:1]
zep_values += zep_values[:1]
memobase_values += memobase_values[:1]
angles += angles[:1]

# 绘制
ax.plot(angles, moyan_values, 'o-', linewidth=3, label='MOYAN V5 (qwen-plus)', color='#E74C3C')
ax.fill(angles, moyan_values, alpha=0.25, color='#E74C3C')

ax.plot(angles, zep_values, 'o-', linewidth=2.5, label='Zep', color='#F39C12')
ax.fill(angles, zep_values, alpha=0.15, color='#F39C12')

ax.plot(angles, memobase_values, 'o-', linewidth=2.5, label='Memobase v0.0.37', color='#1ABC9C')
ax.fill(angles, memobase_values, alpha=0.15, color='#1ABC9C')

# 设置标签
ax.set_xticks(angles[:-1])
ax.set_xticklabels(categories, fontsize=13, fontweight='bold')
ax.set_ylim(0, 100)
ax.set_yticks([20, 40, 60, 80, 100])
ax.set_yticklabels(['20', '40', '60', '80', '100'], fontsize=11)
ax.grid(True, linestyle='--', alpha=0.7)

ax.set_title('MOYAN vs 竞品 - 四维能力雷达图\n数据来源: Memobase AI Memory Benchmark', 
             fontsize=16, fontweight='bold', pad=30)
ax.legend(loc='upper right', bbox_to_anchor=(1.35, 1.15), fontsize=12)

plt.tight_layout()
plt.savefig('images/competitive_radar_v5.png', dpi=300, bbox_inches='tight')
print("✅ 已生成: competitive_radar_v5.png")

plt.show()
print("\n✅ 所有图表生成完成!")
