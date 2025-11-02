#!/usr/bin/env python3
"""
测试关键词检索结果的完整性
验证修复后ASR、LLM语义、场景标签等数据是否正确写入并可检索
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from modules.memory.client import Memory


async def test_search_completeness():
    """测试搜索结果的数据完整性"""
    
    print("=" * 80)
    print("🔍 测试记忆检索完整性")
    print("=" * 80)
    
    client = Memory.from_defaults()
    
    # 测试用例：检索常见场景关键词
    test_queries = [
        "厨房",      # 应该包含: scene标签 + 可能的objects + LLM描述
        "bedroom",   # 场景标签
        "说话",      # 应该包含: ASR转录 + voice相关语义
        "cooking",   # 对象标签或语义描述
        "人物",      # 应该包含: face相关 + character描述
    ]
    
    print("\n📋 测试查询列表:")
    for i, q in enumerate(test_queries, 1):
        print(f"  {i}. '{q}'")
    
    print("\n" + "=" * 80)
    
    for query in test_queries:
        print(f"\n🔎 查询: '{query}'")
        print("-" * 80)
        
        try:
            results = await client.search(
                query=query,
                topk=10,
                user_id="test_user",
                memory_domain="video_demo",
            )
            
            # Extract hits from results
            hits = results.get("results", [])
            
            if not hits:
                print("  ❌ 无结果")
                continue
            
            print(f"  ✅ 找到 {len(hits)} 条结果\n")
            
            # 统计数据来源分布
            source_stats = {}
            kind_stats = {}
            modality_stats = {}
            with_timestamp = 0
            with_clip_id = 0
            
            for idx, r in enumerate(hits[:10], 1):
                # Memory SDK返回格式: {"id", "memory", "metadata", "event"}
                meta = r.get("metadata", {})
                memory_text = r.get("memory", "")
                source = meta.get("source", "unknown")
                # Memory SDK不直接返回kind/modality，从metadata推断
                kind = meta.get("kind", "semantic")
                modality = meta.get("modality", "text")
                score = meta.get("score", 0.0)
                
                # 统计
                source_stats[source] = source_stats.get(source, 0) + 1
                kind_stats[kind] = kind_stats.get(kind, 0) + 1
                modality_stats[modality] = modality_stats.get(modality, 0) + 1
                
                if meta.get("timestamp") is not None:
                    with_timestamp += 1
                if meta.get("clip_id") is not None:
                    with_clip_id += 1
                
                # 显示前3条详细信息
                if idx <= 3:
                    content_preview = memory_text[:60] if memory_text else ""
                    print(f"  [{idx}] score={score:.3f} | {kind}/{modality} | source={source}")
                    print(f"      内容: {content_preview}")
                    
                    # 显示关键metadata
                    time_info = []
                    if meta.get("timestamp") is not None:
                        time_info.append(f"timestamp={meta['timestamp']:.1f}s")
                    if meta.get("start") is not None and meta.get("end") is not None:
                        time_info.append(f"range=[{meta['start']:.1f}-{meta['end']:.1f}]s")
                    if meta.get("clip_id") is not None:
                        time_info.append(f"clip={meta['clip_id']}")
                    if time_info:
                        print(f"      时间: {', '.join(time_info)}")
                    
                    if meta.get("score") is not None:
                        print(f"      置信度: {meta['score']:.2f}")
                    print()
            
            # 打印统计摘要
            print("  📊 数据来源分布:")
            for src, cnt in sorted(source_stats.items(), key=lambda x: -x[1]):
                print(f"     - {src}: {cnt}条")
            
            print("\n  📊 数据类型分布:")
            for k, cnt in sorted(kind_stats.items(), key=lambda x: -x[1]):
                print(f"     - kind={k}: {cnt}条")
            
            print("\n  📊 模态分布:")
            for m, cnt in sorted(modality_stats.items(), key=lambda x: -x[1]):
                print(f"     - modality={m}: {cnt}条")
            
            print(f"\n  📊 时间信息覆盖:")
            print(f"     - 包含timestamp: {with_timestamp}/{len(hits)}")
            print(f"     - 包含clip_id: {with_clip_id}/{len(hits)}")
            
            # 检查数据完整性
            print("\n  ✅ 完整性检查:")
            checks = []
            
            # 检查是否包含多种数据源
            if len(source_stats) >= 2:
                checks.append(f"✅ 多源数据 ({len(source_stats)}种来源)")
            else:
                checks.append(f"⚠️  单一数据源 ({list(source_stats.keys())})")
            
            # 检查是否包含ASR数据
            if "asr" in source_stats:
                checks.append(f"✅ 包含ASR语音转录 ({source_stats['asr']}条)")
            else:
                checks.append("❌ 缺少ASR数据")
            
            # 检查是否包含LLM语义
            if "llm_semantic" in source_stats:
                checks.append(f"✅ 包含LLM语义描述 ({source_stats['llm_semantic']}条)")
            else:
                checks.append("⚠️  缺少LLM语义")
            
            # 检查是否包含场景/对象标签
            if "scene" in source_stats or "objects" in source_stats:
                scene_cnt = source_stats.get("scene", 0)
                obj_cnt = source_stats.get("objects", 0)
                checks.append(f"✅ 包含视觉标签 (scene:{scene_cnt}, objects:{obj_cnt})")
            else:
                checks.append("⚠️  缺少视觉标签")
            
            # 检查时间信息
            if with_timestamp > 0 or with_clip_id > 0:
                checks.append(f"✅ 包含时间信息 (timestamp:{with_timestamp}, clip:{with_clip_id})")
            else:
                checks.append("❌ 缺少时间信息")
            
            for check in checks:
                print(f"     {check}")
            
        except Exception as e:
            print(f"  ❌ 查询失败: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 80)
    print("✅ 测试完成")
    print("=" * 80)


async def test_source_filter():
    """测试按来源过滤功能"""
    
    print("\n" + "=" * 80)
    print("🔍 测试按来源过滤")
    print("=" * 80)
    
    client = Memory.from_defaults()
    
    sources = ["asr", "llm_semantic", "scene", "objects", "thumbnail"]
    
    for source in sources:
        print(f"\n🔎 过滤来源: {source}")
        print("-" * 80)
        
        try:
            # 使用extra_filters过滤source
            results = await client.search(
                query="",  # 空查询获取所有记录
                topk=5,
                user_id="test_user",
                memory_domain="video_demo",
                extra_filters={"source": source}
            )
            
            hits = results.get("results", [])
            if hits:
                print(f"  ✅ 找到 {len(hits)} 条 {source} 数据")
                for i, r in enumerate(hits[:3], 1):
                    content = r.get("memory", "")[:50]
                    meta = r.get("metadata", {})
                    print(f"     [{i}] {content}")
                    if meta.get("timestamp"):
                        print(f"         timestamp={meta['timestamp']:.1f}s")
            else:
                print(f"  ❌ 无 {source} 数据")
                
        except Exception as e:
            print(f"  ❌ 查询失败: {e}")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    print("\n🚀 启动记忆检索完整性测试...\n")
    
    # 运行主测试
    asyncio.run(test_search_completeness())
    
    # 运行来源过滤测试
    asyncio.run(test_source_filter())
    
    print("\n✅ 所有测试完成！\n")