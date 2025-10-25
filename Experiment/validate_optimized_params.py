#!/usr/bin/env python3
"""
验证优化后的参数配置
测试系统性能是否提升
"""

import asyncio
import sys
import os
import json
import time
from datetime import datetime

# 添加项目路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, 'modules'))

try:
    from modules.memory import create_service
    from modules.memory.contracts.memory_models import SearchFilters
    from modules.memory.application.config import load_memory_config, get_search_weights
    from modules.memory.application.runtime_config import (
        get_rerank_weights_override,
        get_graph_params_override,
        get_scoping_override
    )
except ImportError as e:
    print(f"❌ 导入错误: {e}")
    sys.exit(1)


class ParameterValidator:
    """参数验证器"""

    def __init__(self):
        self.memory_service = None
        self.setup_memory_service()

    def setup_memory_service(self):
        """设置记忆服务"""
        try:
            print("🔧 初始化记忆服务...")
            self.memory_service = create_service()
            print("✅ 记忆服务初始化成功")
        except Exception as e:
            print(f"❌ 记忆服务初始化失败: {e}")
            raise

    def check_current_config(self):
        """检查当前配置"""
        print("\n" + "="*80)
        print("📋 当前配置检查")
        print("="*80)

        # 1. 检查基础配置
        base_config = load_memory_config()
        base_rerank = base_config.get("memory", {}).get("search", {}).get("rerank", {})
        print(f"\n📄 基础配置 (memory.config.yaml):")
        for key, value in base_rerank.items():
            print(f"  {key}: {value}")

        # 2. 检查运行时覆盖
        rerank_override = get_rerank_weights_override()
        graph_override = get_graph_params_override()
        scoping_override = get_scoping_override()

        print(f"\n⚡ 运行时覆盖 (runtime_overrides.json):")
        if rerank_override:
            print("  重排权重:")
            for key, value in rerank_override.items():
                print(f"    {key}: {value}")

        if graph_override:
            print("  图参数:")
            for key, value in graph_override.items():
                print(f"    {key}: {value}")

        if scoping_override:
            print("  作用域参数:")
            for key, value in scoping_override.items():
                if key == "fallback_order":
                    print(f"    {key}: {value}")
                else:
                    print(f"    {key}: {value}")

        # 3. 检查优化目标
        target_config = {
            "alpha_vector": 0.9,
            "beta_bm25": 0.0,
            "gamma_graph": 0.15,
            "delta_recency": 0.1,
            "user_boost": 0.3,
            "domain_boost": 0.0,
            "session_boost": 0.15,
            "max_hops": 1,
            "neighbor_cap_per_seed": 20,
            "restrict_to_user": True,
            "restrict_to_domain": False,
            "default_scope": "session"
        }

        print(f"\n🎯 优化目标配置:")
        print("  重排权重:")
        for key, value in target_config.items():
            if key in ['alpha_vector', 'beta_bm25', 'gamma_graph', 'delta_recency', 'user_boost', 'domain_boost', 'session_boost']:
                current = rerank_override.get(key, base_rerank.get(key, "N/A"))
                status = "✅" if current == value else f"❌ (当前: {current})"
                print(f"    {key}: {value} {status}")

        print("  图参数:")
        for key, value in target_config.items():
            if key in ['max_hops', 'neighbor_cap_per_seed']:
                current = graph_override.get(key, "N/A")
                status = "✅" if current == value else f"❌ (当前: {current})"
                print(f"    {key}: {value} {status}")
            elif key in ['restrict_to_user', 'restrict_to_domain']:
                current = graph_override.get(key, "N/A")
                status = "✅" if current == value else f"❌ (当前: {current})"
                print(f"    {key}: {value} {status}")

        print("  作用域参数:")
        for key, value in target_config.items():
            if key == 'default_scope':
                current = scoping_override.get(key, "N/A")
                status = "✅" if current == value else f"❌ (当前: {current})"
                print(f"    {key}: {value} {status}")

    async def test_search_performance(self):
        """测试搜索性能"""
        print(f"\n" + "="*80)
        print("🚀 搜索性能测试")
        print("="*80)

        test_queries = [
            "沙发",
            "遥控器",
            "电视",
            "living room",
            "person",
            "couch",
            "tv remote"
        ]

        total_time = 0
        total_hits = 0
        successful_queries = 0

        print(f"\n📊 详细测试结果:")
        print(f"{'查询':<15} {'命中数':<8} {'Top-1得分':<12} {'响应时间(ms)':<12}")
        print(f"{'-'*60}")

        for query in test_queries:
            try:
                start_time = time.time()
                result = await self.memory_service.search(
                    query,
                    topk=10,
                    filters=None,
                    expand_graph=True,
                    scope="session"  # 使用优化后的默认作用域
                )
                end_time = time.time()

                hits = getattr(result, 'hits', []) or []
                response_time = (end_time - start_time) * 1000  # 转换为毫秒
                top1_score = hits[0].score if hits else 0.0

                print(f"{query:<15} {len(hits):<8} {top1_score:<12.4f} {response_time:<12.2f}")

                total_time += response_time
                total_hits += len(hits)
                successful_queries += 1

            except Exception as e:
                print(f"{query:<15} {'错误':<8} {'-':<12} {'-':<12}")
                print(f"  ⚠️ 搜索失败: {e}")

        print(f"{'-'*60}")
        if successful_queries > 0:
            avg_time = total_time / successful_queries
            avg_hits = total_hits / successful_queries
            print(f"📈 平均响应时间: {avg_time:.2f}ms")
            print(f"📈 平均命中数: {avg_hits:.1f}")
            print(f"📈 成功率: {successful_queries}/{len(test_queries)} ({successful_queries/len(test_queries)*100:.1f}%)")
        else:
            print(f"🔴 所有查询都失败了")

    async def run_validation(self):
        """运行完整验证"""
        print(f"🎯 开始参数优化验证...")
        print(f"📅 验证时间: {datetime.now().isoformat()}")

        # 1. 检查配置
        self.check_current_config()

        # 2. 测试性能
        await self.test_search_performance()

        print(f"\n" + "="*80)
        print(f"🎉 参数优化验证完成!")
        print(f"="*80)


async def main():
    """主函数"""
    try:
        validator = ParameterValidator()
        await validator.run_validation()

    except Exception as e:
        print(f"❌ 验证过程出错: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())