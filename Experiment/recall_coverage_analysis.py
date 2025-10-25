#!/usr/bin/env python3
"""
召回覆盖度分析 - 基于实体类型的覆盖率（非词频）
"""
import os, json, re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib import rcParams, font_manager as fm
from collections import defaultdict

# CJK字体
try:
    available = {f.name for f in fm.fontManager.ttflist}
    for name in ['PingFang SC','Hiragino Sans GB','Noto Sans CJK SC','SimHei','Microsoft YaHei','DejaVu Sans']:
        if name in available:
            rcParams['font.sans-serif']=[name]
            rcParams['axes.unicode_minus']=False
            break
except Exception:
    pass

def load_data():
    """加载query_analysis和memory_graph数据"""
    qa_path = 'Experiment/.artifacts/visual/query_analysis.json'
    if not os.path.exists(qa_path):
        qa_path = '.artifacts/visual/query_analysis.json'
    
    mg_path = 'Experiment/.artifacts/visual/memory_graph_full.json'
    if not os.path.exists(mg_path):
        mg_path = '.artifacts/visual/memory_graph_full.json'
    
    if not (os.path.exists(qa_path) and os.path.exists(mg_path)):
        raise FileNotFoundError('缺少必要的JSON文件')
    
    qa = json.load(open(qa_path, 'r', encoding='utf-8'))
    mg = json.load(open(mg_path, 'r', encoding='utf-8'))
    return qa, mg

def analyze_entity_coverage(qa, mg):
    """
    分析实体级别的召回覆盖度
    - 分母：图谱中该类型实体的总数
    - 分子：查询命中的唯一实体数
    """
    # 1. 统计图谱中的实体分布
    graph_entities = defaultdict(set)  # {entity_type: set(entity_ids)}
    
    entries = mg.get('entries', [])
    for entry in entries:
        eid = entry.get('id')
        kind = entry.get('kind', 'unknown')
        modality = entry.get('modality', 'unknown')
        
        if eid:
            entity_key = f"{kind}/{modality}"
            graph_entities[entity_key].add(eid)
    
    print(f"📊 图谱实体分布:")
    for etype, eids in sorted(graph_entities.items(), key=lambda x: len(x[1]), reverse=True):
        print(f"   {etype}: {len(eids)} 个唯一实体")
    
    # 2. 统计查询命中的唯一实体
    def extract_hits(qa):
        """提取所有命中的实体ID"""
        hits_by_query = defaultdict(lambda: defaultdict(set))
        
        def process_hit(hit, base_query):
            if not isinstance(hit, dict):
                return
            
            hit_id = hit.get('id')
            kind = hit.get('kind', 'unknown')
            modality = hit.get('modality', 'unknown')
            
            if hit_id:
                entity_key = f"{kind}/{modality}"
                hits_by_query[base_query][entity_key].add(hit_id)
        
        if isinstance(qa, list):
            for item in qa:
                base = item.get('base') or item.get('query') or ''
                hits = item.get('hits') or item.get('merged') or []
                for h in hits:
                    process_hit(h, base)
        elif isinstance(qa, dict):
            if 'results' in qa:
                for item in qa['results']:
                    base = item.get('base') or item.get('query') or ''
                    hits = item.get('hits') or []
                    for h in hits:
                        process_hit(h, base)
            else:
                for base, hits in qa.items():
                    if isinstance(hits, list):
                        for h in hits:
                            process_hit(h, base)
        
        return hits_by_query
    
    hits_by_query = extract_hits(qa)
    
    # 3. 计算覆盖率
    coverage_rows = []
    
    for query, entity_dict in hits_by_query.items():
        for entity_type, hit_ids in entity_dict.items():
            total_in_graph = len(graph_entities.get(entity_type, set()))
            hit_count = len(hit_ids)
            
            coverage = (hit_count / total_in_graph * 100) if total_in_graph > 0 else 0
            
            coverage_rows.append({
                'query': query,
                'entity_type': entity_type,
                'hit_unique': hit_count,
                'graph_total': total_in_graph,
                'coverage_pct': coverage
            })
    
    return pd.DataFrame(coverage_rows), graph_entities

def visualize_coverage(df, output_dir='.artifacts/visual'):
    """生成实体覆盖率可视化"""
    os.makedirs(output_dir, exist_ok=True)
    
    # 图1: 按查询的平均覆盖率
    fig, axes = plt.subplots(2, 2, figsize=(16, 12))
    
    # 1. 查询级覆盖率
    query_cov = df.groupby('query')['coverage_pct'].mean().sort_values(ascending=False)
    axes[0, 0].barh(range(len(query_cov)), query_cov.values, color='#2E86AB', alpha=0.8)
    axes[0, 0].set_yticks(range(len(query_cov)))
    axes[0, 0].set_yticklabels([q[:30]+'...' if len(q)>30 else q for q in query_cov.index])
    axes[0, 0].set_xlabel('平均覆盖率 (%)')
    axes[0, 0].set_title('各查询的平均实体覆盖率')
    axes[0, 0].grid(alpha=0.3, axis='x')
    
    # 2. 实体类型覆盖率
    type_cov = df.groupby('entity_type')['coverage_pct'].mean().sort_values(ascending=False)
    axes[0, 1].bar(range(len(type_cov)), type_cov.values, color='#73AB84', alpha=0.8)
    axes[0, 1].set_xticks(range(len(type_cov)))
    axes[0, 1].set_xticklabels(type_cov.index, rotation=45, ha='right')
    axes[0, 1].set_ylabel('平均覆盖率 (%)')
    axes[0, 1].set_title('各实体类型的平均覆盖率')
    axes[0, 1].grid(alpha=0.3, axis='y')
    
    # 3. 热力图: 查询 × 实体类型
    pivot = df.pivot_table(values='coverage_pct', index='query', columns='entity_type', aggfunc='mean')
    pivot = pivot.fillna(0)
    
    sns.heatmap(pivot, annot=True, fmt='.1f', cmap='YlGnBu', 
                cbar_kws={'label': '覆盖率 (%)'}, ax=axes[1, 0], linewidths=0.5)
    axes[1, 0].set_title('实体覆盖率热力图（查询 × 类型）')
    axes[1, 0].set_xlabel('实体类型')
    axes[1, 0].set_ylabel('查询')
    
    # 4. 命中数 vs 图谱总数 散点图
    axes[1, 1].scatter(df['graph_total'], df['hit_unique'], 
                      c=df['coverage_pct'], cmap='RdYlGn', 
                      s=100, alpha=0.6, edgecolors='black')
    axes[1, 1].set_xlabel('图谱中该类型实体总数')
    axes[1, 1].set_ylabel('查询命中的唯一实体数')
    axes[1, 1].set_title('命中数 vs 图谱规模（颜色=覆盖率）')
    axes[1, 1].grid(alpha=0.3)
    
    # 添加y=x参考线
    max_val = max(df['graph_total'].max(), df['hit_unique'].max())
    axes[1, 1].plot([0, max_val], [0, max_val], 'r--', alpha=0.5, label='完美召回线')
    axes[1, 1].legend()
    
    plt.tight_layout()
    plt.savefig(f'{output_dir}/entity_coverage_analysis.png', dpi=200, bbox_inches='tight')
    print(f'[SAVED] {output_dir}/entity_coverage_analysis.png')
    plt.show()
    
    # 保存详细数据
    df.to_csv(f'{output_dir}/entity_coverage_metrics.csv', index=False)
    print(f'[SAVED] {output_dir}/entity_coverage_metrics.csv')

def main():
    print("🔍 实体级召回覆盖度分析")
    print("=" * 60)
    
    qa, mg = load_data()
    df, graph_entities = analyze_entity_coverage(qa, mg)
    
    if df.empty:
        print("❌ 未提取到有效数据")
        return
    
    print(f"\n📊 统计摘要:")
    print(f"   查询数: {df['query'].nunique()}")
    print(f"   实体类型数: {df['entity_type'].nunique()}")
    print(f"   平均覆盖率: {df['coverage_pct'].mean():.2f}%")
    print(f"   最高覆盖率: {df['coverage_pct'].max():.2f}%")
    print(f"   最低覆盖率: {df['coverage_pct'].min():.2f}%")
    
    print("\n🔝 覆盖率最高的查询-类型组合:")
    top5 = df.nlargest(5, 'coverage_pct')
    for _, row in top5.iterrows():
        print(f"   {row['query'][:30]} | {row['entity_type']} | "
              f"{row['coverage_pct']:.1f}% ({row['hit_unique']}/{row['graph_total']})")
    
    print("\n⚠️ 覆盖率最低的查询-类型组合:")
    bottom5 = df[df['graph_total'] >= 3].nsmallest(5, 'coverage_pct')  # 只看图谱中有足够实体的类型
    for _, row in bottom5.iterrows():
        print(f"   {row['query'][:30]} | {row['entity_type']} | "
              f"{row['coverage_pct']:.1f}% ({row['hit_unique']}/{row['graph_total']})")
    
    visualize_coverage(df)
    
    print("\n" + "=" * 60)
    print("✅ 分析完成")

if __name__ == '__main__':
    main()