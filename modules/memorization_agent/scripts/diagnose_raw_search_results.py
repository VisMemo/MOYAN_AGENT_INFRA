#!/usr/bin/env python3
"""
诊断原始搜索结果
检查Memory Service返回的原始数据结构，不经过任何SDK封装
"""

import asyncio
import sys
import json
import os
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from modules.memory.application.service import MemoryService
from modules.memory.contracts.memory_models import SearchFilters

# Optional overrides via env/args
STRICT_EVAL_TOPK = int(os.getenv("STRICT_EVAL_TOPK", "5"))
STRICT_EVAL_THRESHOLD_ENV = os.getenv("STRICT_EVAL_THRESHOLD", "")
try:
    STRICT_EVAL_THRESHOLD = float(STRICT_EVAL_THRESHOLD_ENV) if STRICT_EVAL_THRESHOLD_ENV.strip() else None
except Exception:
    STRICT_EVAL_THRESHOLD = None
DEFAULT_SCOPE = os.getenv("STRICT_EVAL_SCOPE", "global")
DEFAULT_EXPAND = os.getenv("STRICT_EVAL_EXPAND", "true").lower() in ("1", "true", "yes")

# Optional scoping filters (env overrides)
ENV_USER_ID = os.getenv("STRICT_EVAL_USER_ID", "")  # comma-separated or single
ENV_MEMORY_DOMAIN = os.getenv("STRICT_EVAL_MEMORY_DOMAIN", "").strip()
ENV_RUN_ID = os.getenv("STRICT_EVAL_RUN_ID", "").strip()


def _apply_scope_overrides(f: SearchFilters) -> SearchFilters:
    try:
        if ENV_USER_ID.strip():
            # support comma-separated list
            u = [s.strip() for s in ENV_USER_ID.split(",") if s.strip()]
            if u:
                f.user_id = u
        if ENV_MEMORY_DOMAIN:
            f.memory_domain = ENV_MEMORY_DOMAIN
        if ENV_RUN_ID:
            f.run_id = ENV_RUN_ID
    except Exception:
        pass
    return f


async def _print_preflight(service: MemoryService) -> None:
    try:
        hv = await service.vectors.health()
    except Exception as e:
        hv = {"status": f"error: {e}"}
    print("\n[预检] 向量库状态:", hv)
    try:
        # attempt small corpus fetch to confirm payload presence
        corpus = await service.vectors.fetch_text_corpus({}, limit=5)
        print(f"[预检] 文本向量样本数: {len(corpus)} (limit=5)")
    except Exception as e:
        print(f"[预检] 拉取文本样本失败: {e}")


async def diagnose_raw_search():
    """直接调用MemoryService.search()查看原始返回"""
    
    print("=" * 100)
    print("🔍 诊断原始搜索结果")
    print("=" * 100)
    
    # 创建Service（不经过Memory SDK）
    from modules.memory.api.server import create_service
    service = create_service()
    await _print_preflight(service)
    
    test_queries = [
        "讨论",
        "话题",
        "厨房",
        "说话",
    ]
    
    for query in test_queries:
        print(f"\n{'=' * 100}")
        print(f"🔎 测试查询: '{query}'")
        print("=" * 100)
        
        try:
            # 构造过滤条件 - 默认空；可通过环境变量注入 user_id / memory_domain / run_id 进行隔离
            filters = _apply_scope_overrides(SearchFilters())
            
            # 直接调用Service
            result = await service.search(
                query=query,
                topk=STRICT_EVAL_TOPK,
                filters=filters,
                expand_graph=DEFAULT_EXPAND,  # 可通过 env 覆盖
                threshold=STRICT_EVAL_THRESHOLD,
                scope=DEFAULT_SCOPE,  # 默认 global，可通过 env 覆盖
            )
            
            print(f"\n📊 原始结果统计:")
            print(f"   总命中数: {len(result.hits)}")
            print(f"   Trace信息: {result.trace if hasattr(result, 'trace') else 'N/A'}")
            
            if not result.hits:
                print("   ❌ 无结果（首次尝试）")
                # 回退1：放宽阈值并限制文本模态
                print("   ↪️ 回退1：threshold=0, modality=['text'] 重新尝试…")
                retry_filters = _apply_scope_overrides(SearchFilters(modality=["text"]))  # 仅文本 + 作用域覆盖
                result = await service.search(
                    query=query,
                    topk=STRICT_EVAL_TOPK,
                    filters=retry_filters,
                    expand_graph=False,
                    threshold=0.0,
                    scope=DEFAULT_SCOPE,
                )
                if not result.hits:
                    print("   ❌ 仍无结果（回退1）")
                    # 回退2：极简设置（空过滤、无图扩、无阈值）
                    print("   ↪️ 回退2：threshold=None（配置决定），无图扩…")
                    result = await service.search(
                        query=query,
                        topk=STRICT_EVAL_TOPK,
                        filters=_apply_scope_overrides(SearchFilters()),
                        expand_graph=False,
                        threshold=None,
                        scope=DEFAULT_SCOPE,
                    )
                    if not result.hits:
                        print("   ❌ 无结果\n")
                        continue
            
            print(f"\n📋 详细结果列表:\n")
            
            for idx, hit in enumerate(result.hits, 1):
                print(f"{'─' * 100}")
                print(f"[{idx}] ID: {hit.id}")
                print(f"    Score: {hit.score:.4f}")
                
                # MemoryEntry详细信息
                entry = hit.entry
                print(f"\n    📦 Entry基本信息:")
                print(f"       kind: {entry.kind}")
                print(f"       modality: {entry.modality}")
                print(f"       contents数量: {len(entry.contents) if entry.contents else 0}")
                
                # Contents内容
                if entry.contents:
                    print(f"\n    📝 Contents详细:")
                    for i, content in enumerate(entry.contents[:3], 1):  # 最多显示前3个
                        content_str = str(content)
                        preview = content_str[:100] + "..." if len(content_str) > 100 else content_str
                        print(f"       [{i}] {preview}")
                    if len(entry.contents) > 3:
                        print(f"       ... (还有{len(entry.contents)-3}个内容)")
                
                # Metadata详细信息
                print(f"\n    🏷️  Metadata详细:")
                metadata = entry.metadata or {}
                
                # 关键字段
                key_fields = [
                    "source", "timestamp", "clip_id", "start", "end",
                    "score", "frame_id", "user_id", "memory_domain", "run_id",
                    "keywords",
                ]
                print(f"       关键字段:")
                for field in key_fields:
                    value = metadata.get(field)
                    if value is not None:
                        print(f"         • {field}: {value}")
                
                # 其他字段
                other_fields = {k: v for k, v in metadata.items() if k not in key_fields}
                if other_fields:
                    print(f"       其他字段:")
                    for k, v in list(other_fields.items())[:5]:  # 最多显示5个
                        print(f"         • {k}: {v}")
                    if len(other_fields) > 5:
                        print(f"         ... (还有{len(other_fields)-5}个字段)")
                
                # Vectors信息
                if entry.vectors:
                    print(f"\n    🔢 Vectors:")
                    for vec_name, vec_data in entry.vectors.items():
                        vec_len = len(vec_data) if isinstance(vec_data, list) else "unknown"
                        print(f"       • {vec_name}: {vec_len}维")
                
                print()  # 空行分隔
            
            # 统计来源分布
            print(f"\n{'─' * 100}")
            print(f"📊 数据来源统计:")
            source_stats = {}
            kind_stats = {}
            modality_stats = {}
            
            for hit in result.hits:
                source = hit.entry.metadata.get("source", "unknown") if hit.entry.metadata else "unknown"
                kind = hit.entry.kind
                modality = hit.entry.modality
                
                source_stats[source] = source_stats.get(source, 0) + 1
                kind_stats[kind] = kind_stats.get(kind, 0) + 1
                modality_stats[modality] = modality_stats.get(modality, 0) + 1
            
            print(f"\n   按source分类:")
            for src, cnt in sorted(source_stats.items(), key=lambda x: -x[1]):
                print(f"      • {src}: {cnt}条")
            
            print(f"\n   按kind分类:")
            for k, cnt in sorted(kind_stats.items(), key=lambda x: -x[1]):
                print(f"      • {k}: {cnt}条")
            
            print(f"\n   按modality分类:")
            for m, cnt in sorted(modality_stats.items(), key=lambda x: -x[1]):
                print(f"      • {m}: {cnt}条")
            
        except Exception as e:
            print(f"   ❌ 搜索失败: {e}")
            import traceback
            traceback.print_exc()
    
    print(f"\n{'=' * 100}")
    print("✅ 诊断完成")
    print("=" * 100)


async def diagnose_by_source():
    """按source分类检查数据"""
    
    print(f"\n{'=' * 100}")
    print("🔍 按来源分类诊断")
    print("=" * 100)
    
    from modules.memory.api.server import create_service
    service = create_service()
    
    sources = ["asr", "llm_semantic", "scene", "objects", "episodic", "thumbnail"]
    
    for source in sources:
        print(f"\n🔎 来源: {source}")
        print("─" * 100)
        
        try:
            # 使用 source 过滤；可通过环境变量注入 user_id / memory_domain / run_id
            # 兼容设计：当前系统已为 episodic 文本补充默认 source="episodic"
            # 为避免误解，这里统一使用列表形式过滤所有来源
            filters = _apply_scope_overrides(SearchFilters(source=[source]))
            
            result = await service.search(
                query="",  # 空查询
                topk=STRICT_EVAL_TOPK,
                filters=filters,
                expand_graph=DEFAULT_EXPAND,
                threshold=STRICT_EVAL_THRESHOLD,
                scope=DEFAULT_SCOPE,
            )
            
            if result.hits:
                print(f"   ✅ 找到 {len(result.hits)} 条")
                
                for idx, hit in enumerate(result.hits[:2], 1):
                    entry = hit.entry
                    content = entry.contents[0] if entry.contents else ""
                    preview = str(content)[:80]
                    meta = entry.metadata or {}
                    
                    print(f"\n   [{idx}] {entry.kind}/{entry.modality}")
                    print(f"       内容: {preview}")
                    print(f"       source: {meta.get('source')}")
                    print(f"       timestamp: {meta.get('timestamp')}")
                    print(f"       clip_id: {meta.get('clip_id')}")
            else:
                print(f"   ❌ 无数据（首次尝试）")
                # 回退：文本模态+零阈值
                retry_filters = _apply_scope_overrides(SearchFilters(source=[source], modality=["text"]))  # 仅文本
                result = await service.search(
                    query="",
                    topk=STRICT_EVAL_TOPK,
                    filters=retry_filters,
                    expand_graph=False,
                    threshold=0.0,
                    scope=DEFAULT_SCOPE,
                )
                if result.hits:
                    print(f"   ✅ 回退命中 {len(result.hits)} 条")
                else:
                    print(f"   ❌ 回退后仍无数据")
                
        except Exception as e:
            print(f"   ❌ 查询失败: {e}")


async def diagnose_graph_expansion():
    """测试图扩展功能"""
    
    print(f"\n{'=' * 100}")
    print("🔍 测试图扩展功能")
    print("=" * 100)
    
    from modules.memory.api.server import create_service
    service = create_service()
    
    query = "讨论"
    
    for expand in [False, True]:
        print(f"\n🔎 expand_graph={expand}")
        print("─" * 100)
        
        try:
            filters = _apply_scope_overrides(SearchFilters())  # 空过滤 + 作用域覆盖
            
            result = await service.search(
                query=query,
                topk=STRICT_EVAL_TOPK,
                filters=filters,
                expand_graph=expand,
                threshold=STRICT_EVAL_THRESHOLD,
                scope=DEFAULT_SCOPE,
            )
            
            print(f"   结果数: {len(result.hits)}")
            
            if result.hits:
                # 统计不同类型的节点
                types = {}
                for hit in result.hits:
                    key = f"{hit.entry.kind}/{hit.entry.modality}"
                    source = (hit.entry.metadata or {}).get("source", "unknown")
                    full_key = f"{key} (source={source})"
                    types[full_key] = types.get(full_key, 0) + 1
                
                print(f"\n   节点类型分布:")
                for t, cnt in sorted(types.items(), key=lambda x: -x[1]):
                    print(f"      • {t}: {cnt}条")
                
                # 显示第一条详细内容
                hit = result.hits[0]
                print(f"\n   首条结果示例:")
                print(f"      kind/modality: {hit.entry.kind}/{hit.entry.modality}")
                print(f"      source: {(hit.entry.metadata or {}).get('source')}")
                content = hit.entry.contents[0] if hit.entry.contents else ""
                print(f"      内容: {str(content)[:100]}")
                
        except Exception as e:
            print(f"   ❌ 失败: {e}")


if __name__ == "__main__":
    print("\n🚀 启动原始搜索结果诊断...\n")
    
    # 主诊断
    asyncio.run(diagnose_raw_search())
    
    # 按来源诊断
    asyncio.run(diagnose_by_source())
    
    # 图扩展诊断
    asyncio.run(diagnose_graph_expansion())
    
    print("\n✅ 所有诊断完成！\n")
