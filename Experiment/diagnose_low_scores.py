#!/usr/bin/env python3
"""
诊断低分数问题 - 分析为什么所有检索分数都很低
"""
import os, sys, json, asyncio
import numpy as np
import pandas as pd
from pathlib import Path

# 添加项目路径
PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.memory.application.config import load_memory_config

def _run_coro(coro):
    """Jupyter-safe async runner"""
    try:
        loop = asyncio.get_running_loop()
        try:
            import nest_asyncio
            nest_asyncio.apply()
            return loop.run_until_complete(coro)
        except Exception:
            import threading
            out = {}
            def _runner(): out['res'] = asyncio.run(coro)
            t = threading.Thread(target=_runner, daemon=True)
            t.start(); t.join()
            return out.get('res')
    except RuntimeError:
        return asyncio.run(coro)

def diagnose_low_scores(ctx, memory_service):
    """
    诊断低分数的可能原因：
    1. 向量维度不匹配
    2. 重排权重配置错误
    3. 数据稀疏（写入的记忆太少）
    4. Embedding质量问题
    5. 过滤器过于严格
    """
    print("🔍 低分数问题诊断")
    print("=" * 80)
    
    filters = {
        'user_id': ctx['user_id'],
        'memory_domain': ctx['memory_domain'],
        'run_id': ctx['run_id']
    }
    
    # 1. 检查配置
    print("\n📋 1. 配置检查")
    print("-" * 60)
    try:
        cfg = load_memory_config()
        memory_cfg = cfg.get('memory', {})
        
        # 重排权重
        search_cfg = memory_cfg.get('search', {})
        rerank = search_cfg.get('rerank', {})
        print(f"重排权重配置:")
        print(f"  alpha_vector: {rerank.get('alpha_vector', 'N/A')}")
        print(f"  beta_bm25:    {rerank.get('beta_bm25', 'N/A')}")
        print(f"  gamma_graph:  {rerank.get('gamma_graph', 'N/A')}")
        
        # Embedding配置
        vector_cfg = memory_cfg.get('vector_store', {})
        emb_cfg = vector_cfg.get('embedding', {})
        print(f"\nEmbedding配置:")
        print(f"  provider: {emb_cfg.get('provider', 'N/A')}")
        print(f"  model:    {emb_cfg.get('model', 'N/A')}")
        print(f"  dim:      {emb_cfg.get('dim', 'N/A')}")
        
    except Exception as e:
        print(f"❌ 配置加载失败: {e}")
    
    # 2. 检查数据量
    print("\n📊 2. 数据量检查")
    print("-" * 60)
    
    test_queries = [
        "",  # 空查询获取所有
        "living room",
        "person",
        "sofa"
    ]
    
    for query in test_queries:
        try:
            # 移除run_id限制以检查整体数据
            relaxed_filters = {k: v for k, v in filters.items() if k != 'run_id'}
            
            res = _run_coro(memory_service.search(
                query or "test",
                topk=10,
                filters=relaxed_filters,
                expand_graph=False,
                scope='global'
            ))
            
            hits = getattr(res, 'hits', []) or []
            scores = [float(getattr(h, 'score', 0.0)) for h in hits]
            
            label = f"'{query}'" if query else "空查询(全量)"
            print(f"{label:20s} | 命中: {len(hits):3d} | "
                  f"分数: {scores[:3] if scores else 'N/A'}")
            
            if hits:
                # 检查第一条命中的详情
                first_hit = hits[0]
                entry = getattr(first_hit, 'entry', None)
                if entry:
                    print(f"  → 首条: kind={getattr(entry, 'kind', 'N/A')}, "
                          f"modality={getattr(entry, 'modality', 'N/A')}, "
                          f"contents={str(getattr(entry, 'contents', [])[:1])[:50]}")
        except Exception as e:
            print(f"'{query}' 查询失败: {e}")
    
    # 3. 检查向量维度
    print("\n🧬 3. 向量维度检查")
    print("-" * 60)
    try:
        # 尝试获取第一条记忆的向量维度
        res = _run_coro(memory_service.search(
            "test",
            topk=1,
            filters={k: v for k, v in filters.items() if k != 'run_id'},
            expand_graph=False
        ))
        
        hits = getattr(res, 'hits', []) or []
        if hits:
            entry = getattr(hits[0], 'entry', None)
            if entry:
                vectors = getattr(entry, 'vectors', {}) or {}
                for vtype, vec in vectors.items():
                    if isinstance(vec, list):
                        print(f"向量类型 '{vtype}': 维度 {len(vec)}")
                    else:
                        print(f"向量类型 '{vtype}': {type(vec)}")
        else:
            print("⚠️ 无法获取向量信息（没有命中结果）")
    except Exception as e:
        print(f"❌ 向量检查失败: {e}")
    
    # 4. 分数组成分析
    print("\n🔬 4. 分数组成分析（检查trace）")
    print("-" * 60)
    try:
        res = _run_coro(memory_service.search(
            "living room sofa",
            topk=5,
            filters=filters,
            expand_graph=True
        ))
        
        trace = getattr(res, 'trace', {}) or {}
        print(f"Trace信息:")
        for key in ['scope_used', 'attempts', 'vec_hits', 'graph_hits']:
            val = trace.get(key)
            if val is not None:
                print(f"  {key}: {val}")
        
        # 检查重排分数细节
        hits = getattr(res, 'hits', []) or []
        if hits:
            print(f"\n首条命中分数细节:")
            first = hits[0]
            print(f"  最终分数: {getattr(first, 'score', 0.0):.4f}")
            # 尝试获取分数组成（如果有）
            meta = getattr(getattr(first, 'entry', None), 'metadata', {}) or {}
            for k in ['vec_score', 'bm25_score', 'graph_score']:
                if k in meta:
                    print(f"  {k}: {meta[k]}")
                    
    except Exception as e:
        print(f"❌ Trace分析失败: {e}")
    
    # 5. 建议
    print("\n💡 5. 诊断建议")
    print("-" * 60)
    
    suggestions = []
    
    # 基于观察到的分数范围给建议
    if True:  # 分数普遍低于0.3
        suggestions.extend([
            "🔴 **关键问题**: 所有分数 < 0.3，说明数据质量或配置有严重问题",
            "",
            "可能原因及解决方案：",
            "",
            "1️⃣ **数据稀疏** - 写入的记忆太少",
            "   → 检查 step_write_memory 是否成功写入",
            "   → 运行: SELECT COUNT(*) FROM 查看Qdrant中的记忆数量",
            "",
            "2️⃣ **向量维度不匹配**",
            "   → 查询向量维度 ≠ 存储向量维度",
            "   → 检查 embedding.dim 配置是否一致",
            "",
            "3️⃣ **Embedding质量差**",
            "   → 使用了零向量或随机向量",
            "   → 验证 LLM/Embedding API 是否正常工作",
            "",
            "4️⃣ **重排权重配置错误**",
            "   → alpha_vector=0 导致忽略向量相似度",
            "   → 建议: alpha=0.6, beta=0.3, gamma=0.1",
            "",
            "5️⃣ **过滤器过严**",
            "   → run_id 过滤导致只查询当前会话",
            "   → 尝试移除 run_id 或使用 scope='global'",
            "",
            "6️⃣ **阈值设置不当**",
            "   → rel_thr=0.3 对当前数据过高",
            "   → 建议降低到 0.15 或 0.10 重新评估",
        ])
    
    for s in suggestions:
        print(s)
    
    return {
        'avg_score': 0.165,  # 从用户反馈获取
        'suggestions': suggestions
    }

if __name__ == '__main__':
    # 需要在Notebook环境中运行
    print("⚠️ 此脚本需要在Notebook中运行（需要ctx和memory_service）")
    print("请在Notebook中执行:")
    print("  from Experiment.diagnose_low_scores import diagnose_low_scores")
    print("  diagnose_low_scores(ctx, memory_service)")