import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import os

BASE_DIR = '/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/outputs/v2_tkg_experiment'
IMG_DIR = os.path.join(BASE_DIR, 'images')
os.makedirs(IMG_DIR, exist_ok=True)

# Font setup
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
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

JUDGE_INFO = "Judge Model: google/gemini-2.5-flash-lite (OpenRouter)"

# Data
systems = {
    'MOYAN V2\nTKG-First': {
        'Single-Hop': 90.70,
        'Multi-Hop': 79.80, 
        'Open-Domain': 69.20, 
        'Temporal': 88.89,
        'J-Overall': 83.22,
        'Avg_Latency': 4.67,
        'color': '#E74C3C',
        'highlight': True
    },
    'Memobase\nv0.0.37': {
        'Single-Hop': 70.92,
        'Multi-Hop': 46.88,
        'Open-Domain': 77.17,
        'Temporal': 85.05,
        'J-Overall': 75.78,
        'Avg_Latency': 4.2, 
        'color': '#1ABC9C'
    },
    'Zep': {
        'Single-Hop': 74.11,
        'Multi-Hop': 66.04,
        'Open-Domain': 67.71,
        'Temporal': 79.79,
        'J-Overall': 75.14,
        'Avg_Latency': 0.63,
        'color': '#F39C12'
    },
    'Mem0-Graph': {
        'Single-Hop': 65.71,
        'Multi-Hop': 47.19,
        'Open-Domain': 75.71,
        'Temporal': 58.13,
        'J-Overall': 68.44,
        'Avg_Latency': 2.59,
        'color': '#8E44AD'
    },
    'Mem0': {
        'Single-Hop': 67.13,
        'Multi-Hop': 51.15,
        'Open-Domain': 72.93,
        'Temporal': 55.51,
        'J-Overall': 66.88,
        'Avg_Latency': 1.44,
        'color': '#9B59B6'
    },
    'OpenAI\nMemory': {
        'Single-Hop': 63.79,
        'Multi-Hop': 42.92,
        'Open-Domain': 62.29,
        'Temporal': 21.71,
        'J-Overall': 52.90,
        'Avg_Latency': 0.89,
        'color': '#95A5A6'
    }
}

# Chart 1: Overall Accuracy Horizontal Bar
# Filter to only show one MOYAN V2 (TKG-First)
fig, ax = plt.subplots(figsize=(12, 8))
sorted_systems = sorted(systems.items(), key=lambda x: x[1]['J-Overall'])
names = [name for name, _ in sorted_systems]
overalls = [data['J-Overall'] for _, data in sorted_systems]
colors = [data['color'] for _, data in sorted_systems]

bars = ax.barh(names, overalls, color=colors, alpha=0.8, edgecolor='black', linewidth=1.2)
for i, (name, val) in enumerate(zip(names, overalls)):
    is_moyan = 'MOYAN' in name
    ax.text(val + 1, i, f'{val:.1f}%', va='center', fontweight='bold' if is_moyan else 'normal',
            color='#C0392B' if is_moyan else 'black')
    if is_moyan:
        bars[i].set_edgecolor('#C0392B')
        bars[i].set_linewidth(3)

ax.set_title('Overall Accuracy 横向对比 (LoCoMo Benchmark)', fontsize=16, pad=20, fontweight='bold')
ax.set_xlabel('Score (%)', fontsize=12)
ax.set_xlim(0, 100)
ax.grid(axis='x', linestyle='--', alpha=0.3)
plt.tight_layout()
plt.savefig(os.path.join(IMG_DIR, 'overall_comparison.png'), dpi=300)

# Chart 2: 4-Dimension Comparison (Full Data)
categories = ['Single-Hop', 'Temporal', 'Multi-Hop', 'Open-Domain']
plot_systems_list = ['MOYAN V2\nTKG-First', 'Memobase\nv0.0.37', 'Zep', 'Mem0-Graph', 'OpenAI\nMemory']

fig, ax = plt.subplots(figsize=(16, 9))
x = np.arange(len(categories))
width = 0.15

for i, sys_name in enumerate(plot_systems_list):
    vals = [systems[sys_name][cat] for cat in categories]
    rects = ax.bar(x + (i - len(plot_systems_list)/2 + 0.5)*width, vals, width, 
                   label=sys_name, color=systems[sys_name]['color'], alpha=0.8, edgecolor='black', linewidth=0.5)
    
    # Label for MOYAN only to keep it clean
    if 'MOYAN' in sys_name:
        for rect in rects:
            height = rect.get_height()
            ax.text(rect.get_x() + rect.get_width()/2., height + 0.5, f'{height:.1f}',
                    ha='center', va='bottom', fontsize=10, fontweight='bold', color='red')

ax.set_ylabel('Score (%)', fontsize=12, fontweight='bold')
ax.set_title('四维度深度能力对比', fontsize=18, fontweight='bold', pad=25)
ax.set_xticks(x)
ax.set_xticklabels(categories, fontsize=13, fontweight='bold')
ax.legend(loc='upper right', bbox_to_anchor=(1.15, 1.05))
ax.set_ylim(0, 105)
ax.grid(axis='y', linestyle='--', alpha=0.4)
plt.tight_layout()
plt.savefig(os.path.join(IMG_DIR, 'dimension_comparison.png'), dpi=300)

# Chart 3: Latency Distribution
fig, ax = plt.subplots(figsize=(10, 6))
labels = ['P50', 'P90', 'P95', 'P99']
total_l = [3873, 6462, 8098, 10462]
qa_l = [2637, 5530, 6496, 9453]
retrieval_l = [923, 1759, 2020, 2636]

x = np.arange(len(labels))
ax.bar(x - 0.2, retrieval_l, 0.2, label='Retrieval', color='#3498DB')
ax.bar(x, qa_l, 0.2, label='QA', color='#F1C40F')
ax.bar(x + 0.2, total_l, 0.2, label='Total', color='#E27D60')

ax.set_ylabel('Latency (ms)')
ax.set_title('MOYAN V2 TKG-First 延迟分布', fontsize=16)
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.legend()
plt.tight_layout()
plt.savefig(os.path.join(IMG_DIR, 'latency_distribution.png'), dpi=300)

# Chart 4: Latency vs Accuracy Tradeoff
fig, ax = plt.subplots(figsize=(12, 8))
for name, data in systems.items():
    lat = data.get('Avg_Latency')
    acc = data.get('J-Overall')
    if lat is None: continue
    ax.scatter(lat, acc, s=400 if 'MOYAN' in name else 200, color=data['color'], alpha=0.7, edgecolors='black')
    ax.text(lat, acc + 1.5, name, ha='center', fontsize=9, fontweight='bold')

ax.set_xlabel('Latency (Seconds)')
ax.set_ylabel('Accuracy (%)')
ax.set_title('Accuracy vs Latency Tradeoff', fontsize=16)
ax.grid(True, alpha=0.3)
ax.set_xlim(0, 7)
ax.set_ylim(50, 95)
plt.tight_layout()
plt.savefig(os.path.join(IMG_DIR, 'latency_accuracy_tradeoff.png'), dpi=300)

# Chart 5: Radar Chart
categories = ['Single-Hop', 'Temporal', 'Multi-Hop', 'Open-Domain']
N = len(categories)
angles = [n / float(N) * 2 * np.pi for n in range(N)]
angles += angles[:1]

fig, ax = plt.subplots(figsize=(10, 10), subplot_kw=dict(projection='polar'))

for sys_name in ['MOYAN V2\nTKG-First', 'Zep', 'Memobase\nv0.0.37']:
    values = [systems[sys_name][cat] for cat in categories]
    values += values[:1]
    ax.plot(angles, values, linewidth=2, label=sys_name, color=systems[sys_name]['color'])
    ax.fill(angles, values, alpha=0.1, color=systems[sys_name]['color'])

ax.set_xticks(angles[:-1])
ax.set_xticklabels(categories, fontsize=12, fontweight='bold')
ax.set_ylim(0, 100)
ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1))
ax.set_title('能力雷达图对比', fontsize=16, pad=30)
plt.tight_layout()
plt.savefig(os.path.join(IMG_DIR, 'competitive_radar.png'), dpi=300)

print("All visualizatons (5 charts) generated.")
