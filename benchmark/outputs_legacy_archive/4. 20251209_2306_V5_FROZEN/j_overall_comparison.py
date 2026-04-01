"""
LoCoMo J-Overall 横向对比
包含所有主流竞品的完整对比
"""

import matplotlib.pyplot as plt
import numpy as np

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# 完整数据（按Overall从低到高排序）
systems_data = {
    'OpenAI': {
        'Single-Hop': 63.79,
        'Multi-Hop': 42.92,
        'Open-Domain': 62.29,
        'Temporal': 21.71,
        'Overall': 52.90,
        'color': '#95A5A6'
    },
    'LangMem': {
        'Single-Hop': 62.23,
        'Multi-Hop': 47.92,
        'Open-Domain': 71.12,
        'Temporal': 23.43,
        'Overall': 58.10,
        'color': '#E74C3C'
    },
    'Mem0': {
        'Single-Hop': 67.13,
        'Multi-Hop': 51.15,
        'Open-Domain': 72.93,
        'Temporal': 55.51,
        'Overall': 66.88,
        'color': '#9B59B6'
    },
    'Mem0-Graph': {
        'Single-Hop': 65.71,
        'Multi-Hop': 47.19,
        'Open-Domain': 75.71,
        'Temporal': 58.13,
        'Overall': 68.44,
        'color': '#8E44AD'
    },
    'Memobase\nv0.0.32': {
        'Single-Hop': 63.83,
        'Multi-Hop': 52.08,
        'Open-Domain': 71.82,
        'Temporal': 80.37,
        'Overall': 70.91,
        'color': '#3498DB'
    },
    'Zep': {
        'Single-Hop': 74.11,
        'Multi-Hop': 66.04,
        'Open-Domain': 67.71,
        'Temporal': 79.79,
        'Overall': 75.14,
        'color': '#F39C12'
    },
    'Memobase\nv0.0.37': {
        'Single-Hop': 70.92,
        'Multi-Hop': 46.88,
        'Open-Domain': 77.17,
        'Temporal': 85.05,
        'Overall': 75.78,
        'color': '#1ABC9C'
    },
    'MOYAN V5': {
        'Single-Hop': 91.8,
        'Multi-Hop': 65.0,
        'Open-Domain': 59.2,
        'Temporal': 95.0,
        'Overall': 77.8,
        'color': '#E74C3C',  # 鲜红色突出
        'highlight': True
    }
}

# 按Overall分数排序
sorted_systems = sorted(systems_data.items(), key=lambda x: x[1]['Overall'])

print("="*80)
print("完整系统对比数据")
print("="*80)
for name, data in sorted_systems:
    print(f"{name:<20} Overall: {data['Overall']:.2f}")

# 图1: J-Overall 横向对比柱状图
fig, ax = plt.subplots(figsize=(14, 8))

names = [name for name, _ in sorted_systems]
overalls = [data['Overall'] for _, data in sorted_systems]
colors = [data['color'] for _, data in sorted_systems]

# 创建柱状图
bars = ax.barh(names, overalls, color=colors, alpha=0.85, edgecolor='black', linewidth=1.5)

# 特别标注MOYAN（加粗边框）
moyan_idx = names.index('MOYAN V5')
bars[moyan_idx].set_edgecolor('#C0392B')
bars[moyan_idx].set_linewidth(3)
bars[moyan_idx].set_alpha(1.0)

# 在柱状图右侧标注分数
for i, (bar, score) in enumerate(zip(bars, overalls)):
    # MOYAN用加粗字体
    if i == moyan_idx:
        ax.text(score + 1, bar.get_y() + bar.get_height()/2, 
                f'{score:.1f}%', 
                va='center', fontsize=13, fontweight='bold', color='#C0392B')
    else:
        ax.text(score + 1, bar.get_y() + bar.get_height()/2, 
                f'{score:.1f}%', 
                va='center', fontsize=11)

ax.set_xlabel('J-Overall Score (%)', fontsize=14, fontweight='bold')
ax.set_title('LoCoMo Benchmark - J-Overall 系统对比', fontsize=16, fontweight='bold', pad=20)
ax.set_xlim(0, 85)
ax.grid(axis='x', alpha=0.3, linestyle='--')

# 添加参考线
ax.axvline(x=70, color='green', linestyle='--', alpha=0.5, linewidth=2, label='优秀线 (70%)')
ax.axvline(x=77.8, color='red', linestyle='--', alpha=0.7, linewidth=2.5, label='MOYAN V5 (77.8%)')

ax.legend(fontsize=12, loc='lower right')

plt.tight_layout()
plt.savefig('images/j_overall_comparison.png', dpi=300, bbox_inches='tight')
print("✅ 已生成: j_overall_comparison.png")

# 图2: 四维度完整对比（堆叠柱状图）
fig, ax = plt.subplots(figsize=(16, 10))

categories = ['Single-Hop', 'Multi-Hop', 'Open-Domain', 'Temporal']
x = np.arange(len(names))
width = 0.2

# 为每个维度创建柱状图
single_hop_scores = [data['Single-Hop'] for _, data in sorted_systems]
multi_hop_scores = [data['Multi-Hop'] for _, data in sorted_systems]
open_domain_scores = [data['Open-Domain'] for _, data in sorted_systems]
temporal_scores = [data['Temporal'] for _, data in sorted_systems]

bars1 = ax.bar(x - 1.5*width, single_hop_scores, width, label='Single-Hop', 
               color='#3498DB', alpha=0.8, edgecolor='black', linewidth=0.8)
bars2 = ax.bar(x - 0.5*width, multi_hop_scores, width, label='Multi-Hop', 
               color='#E74C3C', alpha=0.8, edgecolor='black', linewidth=0.8)
bars3 = ax.bar(x + 0.5*width, open_domain_scores, width, label='Open-Domain', 
               color='#2ECC71', alpha=0.8, edgecolor='black', linewidth=0.8)
bars4 = ax.bar(x + 1.5*width, temporal_scores, width, label='Temporal', 
               color='#F39C12', alpha=0.8, edgecolor='black', linewidth=0.8)

# 在柱状图顶部标注分数（只标注MOYAN的）
for bars, scores in [(bars1, single_hop_scores), (bars2, multi_hop_scores), 
                      (bars3, open_domain_scores), (bars4, temporal_scores)]:
    for i, bar in enumerate(bars):
        if i == moyan_idx:  # 只标注MOYAN
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height + 1,
                    f'{height:.1f}',
                    ha='center', va='bottom', fontsize=10, fontweight='bold', color='red')

ax.set_ylabel('Score (%)', fontsize=14, fontweight='bold')
ax.set_title('LoCoMo Benchmark - 四维度详细对比', fontsize=16, fontweight='bold', pad=20)
ax.set_xticks(x)
ax.set_xticklabels(names, fontsize=11, rotation=15, ha='right')
ax.legend(fontsize=12, loc='upper left')
ax.grid(axis='y', alpha=0.3, linestyle='--')
ax.set_ylim(0, 105)

# 标注MOYAN的位置
ax.axvline(x=moyan_idx, color='red', linestyle='--', alpha=0.2, linewidth=3)

plt.tight_layout()
plt.savefig('images/four_dimension_comparison.png', dpi=300, bbox_inches='tight')
print("✅ 已生成: four_dimension_comparison.png")

plt.show()
print("\n✅ 所有对比图表生成完成!")
