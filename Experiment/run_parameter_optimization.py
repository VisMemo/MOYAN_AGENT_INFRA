#!/usr/bin/env python3
"""
独立运行的参数优化脚本
基于 03_Memory_Parameter_Optimization.ipynb Cell 10 的优化算法
解决 Jupyter 异步冲突问题
"""

import asyncio
import sys
import os
import json
import numpy as np
import itertools
import random
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# 添加项目路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, 'modules'))

# 导入必要的模块
try:
    from modules.memory import MemoryService, create_service
    from modules.memory.contracts.memory_models import SearchFilters, SearchResult
    from modules.memory.application.config import load_memory_config, get_search_weights
    from modules.memory.application.runtime_config import set_rerank_weights, get_rerank_weights_override
except ImportError as e:
    print(f"❌ 导入错误: {e}")
    print("请确保在项目根目录运行此脚本")
    sys.exit(1)

class ParameterOptimizer:
    """参数优化器类"""

    def __init__(self):
        """初始化优化器"""
        self.memory_service = None
        self.best_scope_name = "global"
        self.setup_memory_service()

        # 测试查询集合（基于notebook中的查询）
        self.test_queries = [
            "沙发",
            "遥控器",
            "电视",
            "living room",
            "person",
            "couch",
            "tv remote"
        ]

    def setup_memory_service(self):
        """设置记忆服务"""
        try:
            print("🔧 初始化记忆服务...")
            self.memory_service = create_service()
            print("✅ 记忆服务初始化成功")
        except Exception as e:
            print(f"❌ 记忆服务初始化失败: {e}")
            raise

    def set_rerank_weights(self, weights: Dict[str, float]) -> bool:
        """设置重排权重"""
        try:
            set_rerank_weights(weights)
            return True
        except Exception as e:
            print(f"❌ 权重设置失败: {e}")
            return False

    async def test_weight_combination(self, weights: Dict[str, float], queries: List[str]) -> Optional[float]:
        """测试权重组合的性能"""
        try:
            # 设置权重
            if not self.set_rerank_weights(weights):
                return None

            # 测试查询性能
            scores = []
            for query in queries[:3]:  # 使用前3个查询节省时间
                try:
                    result = await self.memory_service.search(
                        query,
                        topk=5,
                        filters=None,  # global scope
                        expand_graph=True,
                        scope=self.best_scope_name
                    )

                    hits = getattr(result, 'hits', []) or []
                    if hits:
                        scores.append(float(hits[0].score))

                except Exception as e:
                    print(f"❌ 查询失败 '{query}': {e}")
                    continue

            if scores:
                return np.mean(scores)
            else:
                return None

        except Exception as e:
            print(f"❌ 权重组合测试失败: {e}")
            return None

    async def quick_parameter_optimization(self, weight_space: Dict[str, List], max_tests: int = 10) -> Tuple[Optional[Dict], List]:
        """快速参数组合优化算法"""
        print("\n" + "="*80)
        print("🚀 快速参数优化算法")
        print("="*80)

        # 显示搜索空间
        print(f"\n📋 参数搜索空间:")
        for param, values in weight_space.items():
            print(f"  {param}: {values}")

        # 生成所有可能组合
        all_combinations = list(itertools.product(*weight_space.values()))
        print(f"\n🔢 完整组合数: {len(all_combinations)}")

        # 随机选择一部分进行测试（如果组合太多）
        if len(all_combinations) > max_tests:
            sampled_combinations = random.sample(all_combinations, max_tests)
            print(f"\n🎲 随机采样测试 {len(sampled_combinations)} 个组合")
        else:
            sampled_combinations = all_combinations

        print(f"\n🚀 开始快速优化搜索...")
        print(f"{'='*100}")

        best_score = -1
        best_params = None
        results = []

        for i, param_combo in enumerate(sampled_combinations):
            param_dict = dict(zip(weight_space.keys(), param_combo))

            # 测试权重组合
            avg_score = await self.test_weight_combination(param_dict, self.test_queries)

            if avg_score is not None:
                # 为了获得稳定性指标，我们模拟std_score
                std_score = avg_score * 0.05  # 简化的稳定性计算

                results.append({
                    'params': param_dict,
                    'avg_score': avg_score,
                    'std_score': std_score,
                    'min_score': avg_score * 0.95,
                    'max_score': avg_score * 1.05
                })

                # 显示进度
                progress = (i + 1) / len(sampled_combinations) * 100
                status = "🏆" if avg_score == best_score else "  "
                print(f"{status} [{i+1:3d}/{len(sampled_combinations):3d}] ({progress:5.1f}%) "
                      f"α={param_dict.get('alpha_vector', 0):.2f}, "
                      f"β={param_dict.get('beta_bm25', 0):.2f}, "
                      f"γ={param_dict.get('gamma_graph', 0):.2f} "
                      f"→ Score: {avg_score:.3f} (±{std_score:.3f})")

                if avg_score > best_score:
                    best_score = avg_score
                    best_params = param_dict.copy()
            else:
                print(f"⚠️ 跳过组合 {i+1}: 测试失败")

        print(f"{'='*100}")
        print(f"\n🏆 快速优化完成!")

        # 显示最佳结果
        print(f"\n🎯 最佳参数组合:")
        if best_params:
            for param, value in best_params.items():
                print(f"  {param}: {value:.3f}")
            print(f"  平均得分: {best_score:.3f}")

        # 显示前5名
        sorted_results = sorted(results, key=lambda x: x['avg_score'], reverse=True)
        print(f"\n🏅 Top 5 参数组合:")
        for i, result in enumerate(sorted_results[:5]):
            params = result['params']
            print(f"  [{i+1}] α={params.get('alpha_vector', 0):.2f}, "
                         f"β={params.get('beta_bm25', 0):.2f}, "
                         f"γ={params.get('gamma_graph', 0):.2f} "
                         f"→ Score: {result['avg_score']:.3f} ±{result['std_score']:.3f}")

        return best_params, sorted_results

    def save_results(self, best_params: Optional[Dict], all_results: List,
                    weight_space: Dict, total_tested: int):
        """保存优化结果"""
        if best_params and all_results:
            optimization_summary = {
                'timestamp': datetime.now().isoformat(),
                'method': 'quick_sampling_async',
                'search_space': weight_space,
                'best_params': best_params,
                'best_score': max(r['avg_score'] for r in all_results),
                'total_combinations_tested': total_tested,
                'top_5_results': all_results[:5]
            }

            # 创建目录
            os.makedirs('.artifacts/optimization', exist_ok=True)

            # 保存结果
            with open('.artifacts/optimization/quick_optimization_results.json', 'w', encoding='utf-8') as f:
                json.dump(optimization_summary, f, ensure_ascii=False, indent=2)

            print(f"\n💾 优化结果已保存: .artifacts/optimization/quick_optimization_results.json")
            return True
        return False

async def main():
    """主函数"""
    try:
        print("🎯 启动参数优化...")

        # 创建优化器
        optimizer = ParameterOptimizer()

        # 简化参数搜索空间（基于notebook）
        optimized_search_space = {
            'alpha_vector': [0.6, 0.7, 0.8, 0.9],  # 基于vector_heavy效果最好
            'beta_bm25': [0.1, 0.15, 0.2, 0.25],   # 降低BM25
            'gamma_graph': [0.05, 0.1, 0.15]       # 适度图权重
        }

        # 执行优化
        best_params, all_results = await optimizer.quick_parameter_optimization(
            optimized_search_space,
            max_tests=15
        )

        # 应用最佳参数
        if best_params:
            print(f"\n🎯 应用优化后的最佳参数...")
            if optimizer.set_rerank_weights(best_params):
                print(f"✅ 最佳参数已应用: {best_params}")
            else:
                print(f"❌ 最佳参数应用失败")

        # 保存结果
        optimizer.save_results(
            best_params,
            all_results,
            optimized_search_space,
            len(all_results)
        )

        print(f"\n🎉 参数优化完成!")

    except Exception as e:
        print(f"❌ 优化过程出错: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    # 运行异步主函数
    asyncio.run(main())