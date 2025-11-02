"""
SearchResult检查工具 - 用于Notebook中快速诊断检索结果

使用方法：
```python
from modules.memorization_agent.scripts.inspect_search_result import inspect_search_result, inspect_context_accumulation

# 检查单次搜索结果
inspect_search_result(search_result)

# 检查上下文累积情况
inspect_context_accumulation(accumulated_context)
```
"""

from typing import Dict, Any, List
import json
from collections import Counter


def inspect_search_result(search_result, *, show_neighbors: bool = True, show_metadata: bool = False, max_display: int = 3):
    """
    详细检查SearchResult对象
    
    Args:
        search_result: SearchResult对象或包含hits/neighbors的字典
        show_neighbors: 是否显示邻居数据
        show_metadata: 是否显示完整metadata
        max_display: 最多显示多少条结果
    """
    print("="*80)
    print("📊 SearchResult 诊断报告")
    print("="*80)
    
    # 提取数据
    if hasattr(search_result, 'hits'):
        hits = search_result.hits
        neighbors_dict = getattr(search_result, 'neighbors', {})
        if isinstance(neighbors_dict, dict):
            neighbors_data = neighbors_dict.get('neighbors', {})
        else:
            neighbors_data = {}
        trace = getattr(search_result, 'trace', {})
    else:
        # 字典格式
        hits = search_result.get('hits', [])
        neighbors_data = search_result.get('neighbors', {}).get('neighbors', {})
        trace = search_result.get('trace', {})
    
    # 1. 总体统计
    print(f"\n📈 总体统计:")
    print(f"   主结果数: {len(hits)}")
    
    # 统计邻居
    total_neighbors = sum(len(neighbors_data.get(str(h.entry.id if hasattr(h, 'entry') else h.get('id')), [])) for h in hits)
    print(f"   扩展邻居数: {total_neighbors}")
    
    # 统计模态和类型
    modality_counts = Counter()
    kind_counts = Counter()
    neighbor_modality_counts = Counter()
    neighbor_kind_counts = Counter()
    rel_type_counts = Counter()
    
    for h in hits:
        entry = h.entry if hasattr(h, 'entry') else h.get('entry')
        if entry:
            # MemoryEntry是Pydantic模型，直接用getattr
            modality = getattr(entry, 'modality', 'unknown')
            kind = getattr(entry, 'kind', 'unknown')
            modality_counts[modality] += 1
            kind_counts[kind] += 1
    
    # 统计邻居的模态和类型
    for entry_id, nbrs in neighbors_data.items():
        for nbr in nbrs:
            nbr_entry = nbr.get('entry')
            if nbr_entry:
                # MemoryEntry是Pydantic模型，直接用getattr
                mod = getattr(nbr_entry, 'modality', 'unknown')
                kd = getattr(nbr_entry, 'kind', 'unknown')
                neighbor_modality_counts[mod] += 1
                neighbor_kind_counts[kd] += 1
                rel_type_counts[nbr.get('rel', 'unknown')] += 1
    
    print(f"\n📋 主结果分布:")
    print(f"   模态: {dict(modality_counts)}")
    print(f"   类型: {dict(kind_counts)}")
    
    if total_neighbors > 0:
        print(f"\n🔗 邻居数据分布:")
        print(f"   模态: {dict(neighbor_modality_counts)}")
        print(f"   类型: {dict(neighbor_kind_counts)}")
        print(f"   关系类型: {dict(rel_type_counts)}")
    
    # 2. Trace信息
    if trace:
        print(f"\n🔍 搜索追踪:")
        print(f"   查询: {trace.get('query', 'N/A')}")
        print(f"   Top-K: {trace.get('topk', 'N/A')}")
        print(f"   返回数: {trace.get('returned', 'N/A')}")
        print(f"   作用域: {trace.get('scope_used', 'N/A')}")
        print(f"   延迟: {trace.get('latency_ms', 'N/A')}ms")
        
        weights = trace.get('weights_used', {})
        if weights:
            print(f"   权重: α={weights.get('alpha_vector', 0):.2f}, β={weights.get('beta_bm25', 0):.2f}, γ={weights.get('gamma_graph', 0):.2f}, δ={weights.get('delta_recency', 0):.2f}")
    
    # 3. 详细结果展示
    print(f"\n📄 详细结果 (显示前{max_display}条):")
    print("-"*80)
    
    for idx, h in enumerate(hits[:max_display], 1):
        entry = h.entry if hasattr(h, 'entry') else h.get('entry')
        score = h.score if hasattr(h, 'score') else h.get('score', 0)
        
        # 统一使用getattr处理Pydantic模型
        entry_id = getattr(entry, 'id', None)
        
        print(f"\n[{idx}] ID: {entry_id}")
        print(f"    评分: {score:.4f}")
        
        # 内容
        contents = getattr(entry, 'contents', [])
        if contents:
            content_preview = str(contents[0])[:100]
            if len(str(contents[0])) > 100:
                content_preview += "..."
            print(f"    内容: {content_preview}")
        
        # 模态和类型
        modality = getattr(entry, 'modality', 'unknown')
        kind = getattr(entry, 'kind', 'unknown')
        print(f"    模态/类型: {modality}/{kind}")
        
        # Metadata关键字段
        metadata = getattr(entry, 'metadata', {})
        if metadata:
            key_fields = ['source', 'clip_id', 'timestamp', 'user_id', 'memory_domain']
            meta_display = {k: metadata.get(k) for k in key_fields if k in metadata}
            print(f"    元数据: {meta_display}")
            
            if show_metadata:
                print(f"    完整元数据: {json.dumps(metadata, indent=2, ensure_ascii=False)}")
        
        # 邻居数据
        if show_neighbors:
            entry_neighbors = neighbors_data.get(str(entry_id), [])
            if entry_neighbors:
                print(f"    🔗 邻居数: {len(entry_neighbors)}")
                
                # 按关系类型分组
                by_rel = {}
                for nbr in entry_neighbors:
                    rel = nbr.get('rel', 'unknown')
                    by_rel.setdefault(rel, []).append(nbr)
                
                for rel, nbrs in sorted(by_rel.items()):
                    print(f"       - {rel}: {len(nbrs)}条")
                    for nbr in nbrs[:2]:  # 每种关系最多显示2个
                        nbr_entry = nbr.get('entry')
                        if nbr_entry:
                            # 统一使用getattr处理Pydantic模型
                            nbr_contents = getattr(nbr_entry, 'contents', [])
                            nbr_content = nbr_contents[0] if nbr_contents else ''
                            nbr_mod = getattr(nbr_entry, 'modality', 'unknown')
                            nbr_kd = getattr(nbr_entry, 'kind', 'unknown')
                            
                            content_preview = str(nbr_content)[:80]
                            if len(str(nbr_content)) > 80:
                                content_preview += "..."
                            print(f"         · [{nbr_mod}/{nbr_kd}] {content_preview}")
    
    print("\n" + "="*80)


def inspect_context_accumulation(accumulated_context: List[Dict], *, max_display: int = 10):
    """
    检查上下文累积情况
    
    Args:
        accumulated_context: 累积的上下文列表
        max_display: 最多显示多少条
    """
    print("="*80)
    print("📚 上下文累积诊断报告")
    print("="*80)
    
    if not accumulated_context:
        print("\n⚠️  上下文为空！")
        return
    
    # 1. 总体统计
    print(f"\n📈 总体统计:")
    print(f"   累积条目数: {len(accumulated_context)}")
    
    # 统计模态和类型
    modality_counts = Counter()
    kind_counts = Counter()
    source_counts = Counter()
    has_neighbors = 0
    total_neighbors = 0
    
    for ctx in accumulated_context:
        mod = ctx.get('modality', 'unknown')
        kd = ctx.get('kind', 'unknown')
        src = ctx.get('metadata', {}).get('source', 'unknown')
        
        modality_counts[mod] += 1
        kind_counts[kd] += 1
        source_counts[src] += 1
        
        if ctx.get('neighbors'):
            has_neighbors += 1
            total_neighbors += len(ctx['neighbors'])
    
    print(f"\n📋 数据分布:")
    print(f"   模态: {dict(modality_counts)}")
    print(f"   类型: {dict(kind_counts)}")
    print(f"   来源: {dict(source_counts)}")
    
    if total_neighbors > 0:
        print(f"\n🔗 邻居数据:")
        print(f"   包含邻居的条目: {has_neighbors}")
        print(f"   总邻居数: {total_neighbors}")
        print(f"   平均每条: {total_neighbors/has_neighbors:.1f}")
    
    # 2. 内容长度分析
    content_lengths = [len(ctx.get('content', '')) for ctx in accumulated_context]
    if content_lengths:
        print(f"\n📏 内容长度分析:")
        print(f"   最短: {min(content_lengths)} 字符")
        print(f"   最长: {max(content_lengths)} 字符")
        print(f"   平均: {sum(content_lengths)/len(content_lengths):.1f} 字符")
        print(f"   总计: {sum(content_lengths)} 字符")
    
    # 3. 时间分布
    timestamps = []
    clip_ids = []
    for ctx in accumulated_context:
        meta = ctx.get('metadata', {})
        if meta.get('timestamp'):
            timestamps.append(meta['timestamp'])
        if meta.get('clip_id') is not None:
            clip_ids.append(meta['clip_id'])
    
    if timestamps:
        print(f"\n⏱️  时间范围:")
        print(f"   最早: {min(timestamps)}")
        print(f"   最晚: {max(timestamps)}")
    
    if clip_ids:
        unique_clips = len(set(clip_ids))
        print(f"\n🎬 片段覆盖:")
        print(f"   涉及片段: {unique_clips}个")
        print(f"   片段ID: {sorted(set(clip_ids))[:10]}")  # 显示前10个
    
    # 4. 详细展示
    print(f"\n📄 详细内容 (显示前{max_display}条):")
    print("-"*80)
    
    for idx, ctx in enumerate(accumulated_context[:max_display], 1):
        content = ctx.get('content', '')
        score = ctx.get('score', 0)
        mod = ctx.get('modality', 'unknown')
        kd = ctx.get('kind', 'unknown')
        
        print(f"\n[{idx}] {mod}/{kd}")
        if score:
            print(f"    评分: {score:.4f}")
        
        # 内容预览
        content_preview = str(content)[:150]
        if len(str(content)) > 150:
            content_preview += "..."
        print(f"    内容: {content_preview}")
        
        # 元数据关键字段
        meta = ctx.get('metadata', {})
        if meta:
            key_fields = ['source', 'clip_id', 'timestamp']
            meta_display = {k: meta.get(k) for k in key_fields if k in meta}
            if meta_display:
                print(f"    元数据: {meta_display}")
        
        # 邻居
        neighbors = ctx.get('neighbors', [])
        if neighbors:
            print(f"    🔗 邻居: {len(neighbors)}条")
            by_mod = Counter(n.get('modality', 'unknown') for n in neighbors)
            print(f"       分布: {dict(by_mod)}")
    
    print("\n" + "="*80)


def inspect_agent_session(session_data: Dict[str, Any]):
    """
    检查完整的Agent会话数据
    
    Args:
        session_data: Agent的session_data字典
    """
    print("="*80)
    print("🤖 Agent 会话诊断报告")
    print("="*80)
    
    # 1. 基本信息
    print(f"\n📝 会话信息:")
    print(f"   问题: {session_data.get('question', 'N/A')}")
    print(f"   迭代轮次: {len(session_data.get('iterations', []))}")
    print(f"   累积上下文: {len(session_data.get('accumulated_context', []))}条")
    print(f"   历史查询: {len(session_data.get('previous_queries', []))}个")
    
    # 2. 每轮迭代统计
    iterations = session_data.get('iterations', [])
    if iterations:
        print(f"\n🔄 迭代详情:")
        for itr in iterations:
            iter_num = itr.get('iteration', '?')
            query = itr.get('query', 'N/A')
            results_count = len(itr.get('results', []))
            
            print(f"\n   第{iter_num}轮:")
            print(f"      查询: {query}")
            print(f"      结果数: {results_count}")
            
            # 统计结果的模态分布
            if itr.get('results'):
                mod_dist = Counter(r.get('modality', 'unknown') for r in itr['results'])
                print(f"      模态分布: {dict(mod_dist)}")
                
                # 检查是否有邻居数据
                with_neighbors = sum(1 for r in itr['results'] if r.get('neighbors'))
                if with_neighbors > 0:
                    total_nbrs = sum(len(r.get('neighbors', [])) for r in itr['results'])
                    print(f"      邻居数据: {with_neighbors}条主结果包含{total_nbrs}个邻居")
    
    # 3. LLM决策记录
    llm_decisions = session_data.get('llm_decisions', [])
    if llm_decisions:
        print(f"\n🧠 LLM决策记录: {len(llm_decisions)}次")
        for idx, (stage, decision) in enumerate(llm_decisions, 1):
            print(f"   [{idx}] {stage}")
            if decision.get('continue_search') is not None:
                print(f"       继续搜索: {decision['continue_search']}")
            if decision.get('sufficiency_score') is not None:
                print(f"       充足度: {decision['sufficiency_score']}")
    
    # 4. 累积上下文概览
    accumulated = session_data.get('accumulated_context', [])
    if accumulated:
        print(f"\n📚 累积上下文概览:")
        mod_counts = Counter(c.get('modality', 'unknown') for c in accumulated)
        print(f"   模态分布: {dict(mod_counts)}")
        
        total_chars = sum(len(c.get('content', '')) for c in accumulated)
        print(f"   总字符数: {total_chars}")
        
        # 检查邻居
        with_nbrs = sum(1 for c in accumulated if c.get('neighbors'))
        if with_nbrs > 0:
            total_nbrs = sum(len(c.get('neighbors', [])) for c in accumulated)
            print(f"   邻居数据: {with_nbrs}条包含{total_nbrs}个邻居")
    
    print("\n" + "="*80)


# 便捷函数别名
check_search = inspect_search_result
check_context = inspect_context_accumulation
check_session = inspect_agent_session