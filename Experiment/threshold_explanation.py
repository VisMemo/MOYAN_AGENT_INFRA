# 阈值机制详细说明和可视化

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# 模拟搜索结果示例
def simulate_search_results():
    """模拟不同阈值下的搜索结果"""
    # 假设10个候选结果，score分布从0.1到0.9
    all_scores = np.random.uniform(0.1, 0.9, 20)
    all_scores.sort(reverse=True)  # 按分数降序排列

    thresholds = [None, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]

    results = {}
    for threshold in thresholds:
        if threshold is None:
            # 无阈值：返回所有结果
            filtered_scores = all_scores
        else:
            # 有阈值：只返回分数≥阈值的结果
            filtered_scores = [s for s in all_scores if s >= threshold]

        results[str(threshold)] = {
            'threshold': threshold,
            'original_count': len(all_scores),
            'filtered_count': len(filtered_scores),
            'lost_count': len(all_scores) - len(filtered_scores),
            'passed_scores': filtered_scores,
            'pass_rate': len(filtered_scores) / len(all_scores) if all_scores else 0
        }

    return results

def create_threshold_visualization():
    """创建阈值机制的可视化说明"""
    results = simulate_search_results()

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(16, 12))
    fig.suptitle('🎯 搜索阈值机制详解', fontsize=16, fontweight='bold')

    # 子图1: 阈值 vs 通过率
    thresholds = [float(k) for k in results.keys() if k != 'None']
    pass_rates = [results[str(t)]['pass_rate'] for t in thresholds]
    no_threshold_pass_rate = results['None']['pass_rate']

    ax1.plot(thresholds, pass_rates, 'o-', linewidth=3, markersize=8, label='通过率')
    ax1.axhline(y=no_threshold_pass_rate, color='green', linestyle='--',
                 label=f'无阈值: {no_threshold_pass_rate:.1%}')
    ax1.set_xlabel('阈值')
    ax1.set_ylabel('结果通过率 (%)')
    ax1.set_title('不同阈值下的结果通过率')
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax1.set_ylim(0, 1.1)

    # 子图2: 阈值 vs 丢失结果数
    lost_counts = [results[str(t)]['lost_count'] for t in thresholds]

    ax2.bar(thresholds, lost_counts, alpha=0.7, color='red', edgecolor='black')
    ax2.set_xlabel('阈值')
    ax2.set_ylabel('丢失的结果数量')
    ax2.set_title('阈值导致的结果丢失')
    ax2.grid(True, alpha=0.3)

    # 子图3: 阈值效应示意图
    example_scores = [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1]
    threshold_example = 0.5

    colors = ['green' if s >= threshold_example else 'red' for s in example_scores]

    bars = ax3.bar(range(len(example_scores)), example_scores, color=colors,
                   alpha=0.7, edgecolor='black')
    ax3.axhline(y=threshold_example, color='blue', linestyle='--', linewidth=3,
                 label=f'阈值: {threshold_example}')
    ax3.set_xlabel('结果索引')
    ax3.set_ylabel('搜索分数')
    ax3.set_title(f'阈值效应 (threshold={threshold_example})')
    ax3.set_xticks(range(len(example_scores)))
    ax3.legend()
    ax3.grid(True, alpha=0.3)

    # 子图4: 精度 vs 召回率权衡
    # 模拟：高阈值 = 高精度但低召回
    precision_vs_threshold = [1.0, 0.95, 0.9, 0.85, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2]
    recall_vs_threshold = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0]

    ax4.plot(thresholds, precision_vs_threshold, 'o-', linewidth=3, markersize=8,
              label='精度 (Precision)', color='#2E86AB')
    ax4.plot(thresholds, recall_vs_threshold, 's-', linewidth=3, markersize=8,
              label='召回率 (Recall)', color='#F18F01')
    ax4.set_xlabel('阈值')
    ax4.set_ylabel('性能指标')
    ax4.set_title('精度 vs 召回率的权衡')
    ax4.grid(True, alpha=0.3)
    ax4.legend()
    ax4.set_ylim(0, 1.1)

    plt.tight_layout()
    plt.show()

    # 输出详细分析
    print("🎯 搜索阈值机制详细分析")
    print("=" * 60)

    print("\n📊 核心概念:")
    print("• 阈值：过滤低质量结果的分数边界")
    print("• score >= threshold → 保留结果")
    print("• score < threshold → 丢弃结果")
    print("• None阈值 → 返回所有结果")

    print(f"\n📈 模拟数据分析:")
    print(f"• 候选结果总数: {results['None']['original_count']}")
    print(f"• 无阈值通过率: {results['None']['pass_rate']:.1%}")

    print(f"\n🔥 阈值效应分析:")
    for threshold in [None, 0.1, 0.3, 0.5, 0.7]:
        if threshold is None:
            key = 'None'
            print(f"• 无阈值: 保留 {results[key]['filtered_count']}/{results[key]['original_count']} 结果")
        else:
            key = str(threshold)
            lost_rate = results[key]['lost_count'] / results[key]['original_count']
            print(f"• 阈值 {threshold}: 保留 {results[key]['filtered_count']}/{results[key]['original_count']} 结果, 丢失 {lost_rate:.1%}")

    print(f"\n⚖️ 关键权衡:")
    print("• 低阈值 (0.1-0.3): 保留多结果，但可能有噪音")
    print("• 中阈值 (0.4-0.6): 平衡精度和召回")
    print("• 高阈值 (0.7-0.9): 高精度但丢失很多结果")
    print("• 最优阈值: 根据具体应用场景确定")

# 运行分析
if __name__ == "__main__":
    create_threshold_visualization()