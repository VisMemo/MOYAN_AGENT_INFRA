"""
图扩展效果分析器 - 专门评估图搜索对性能的影响
"""

from typing import List, Dict, Any
import time
from dataclasses import dataclass

@dataclass
class GraphExpansionMetrics:
    """图扩展效果指标"""
    query: str
    without_graph_hits: int
    with_graph_hits: int
    improvement_ratio: float
    new_nodes_discovered: List[str]
    path_quality: float  # 图路径质量评分
    graph_search_time: float

class GraphExpansionAnalyzer:
    """图扩展分析器"""

    def __init__(self, memory_service):
        self.memory_service = memory_service

    async def analyze_graph_expansion_effect(
        self,
        test_queries: List[Dict],
        test_entry_ids: Dict[str, List[str]],
        filters,
        topk: int = 15
    ) -> Dict[str, GraphExpansionMetrics]:
        """
        分析图扩展对每个查询的效果

        Returns:
            Dict: 每个查询的图扩展分析结果
        """
        print(f"\n{'='*70}")
        print(f"🔍 图扩展效果深度分析")
        print(f"{'='*70}\n")

        results = {}

        for query_data in test_queries:
            query_text = query_data.get("query", "")
            print(f"分析查询: '{query_text}'")
            print(f"  {'-'*50}")

            # 获取该查询的ground truth
            ground_truth = test_entry_ids.get(query_text, [])

            if not ground_truth:
                print(f"  ⚠️  无ground truth，跳过分析")
                continue

            start_time = time.perf_counter()

            try:
                # 1. 关闭图扩展的搜索
                print(f"  🔍 执行关闭图扩展的搜索...")
                search_no_graph = await self.memory_service.search(
                    query=query_text,
                    topk=topk,
                    filters=filters,
                    expand_graph=False,
                    scope="global",
                )

                # 2. 开启图扩展的搜索
                print(f"  🌐 执行开启图扩展的搜索...")
                search_with_graph = await self.memory_service.search(
                    query=query_text,
                    topk=topk,
                    filters=filters,
                    expand_graph=True,
                    scope="global",
                )

                # 分析结果
                retrieved_no_graph = [hit.entry.id for hit in search_no_graph.hits]
                retrieved_with_graph = [hit.entry.id for hit in search_with_graph.hits]

                # 计算匹配
                matches_no_graph = len(set(retrieved_no_graph) & set(ground_truth))
                matches_with_graph = len(set(retrieved_with_graph) & set(ground_truth))

                # 计算改进
                improvement = (matches_with_graph - matches_no_graph) / len(ground_truth) if ground_truth else 0
                improvement_pct = improvement * 100

                # 发现的新节点
                new_nodes = list(set(retrieved_with_graph) - set(retrieved_no_graph))

                # 图路径质量（简化评估：基于新节点的相关性）
                path_quality = len(new_nodes) / len(retrieved_with_graph) if retrieved_with_graph else 0

                end_time = time.perf_counter()
                search_time = end_time - start_time

                # 保存结果
                metrics = GraphExpansionMetrics(
                    query=query_text,
                    without_graph_hits=matches_no_graph,
                    with_graph_hits=matches_with_graph,
                    improvement_ratio=improvement,
                    new_nodes_discovered=new_nodes,
                    path_quality=path_quality,
                    graph_search_time=search_time
                )
                results[query_text] = metrics

                # 输出分析结果
                print(f"  📊 图扩展效果分析:")
                print(f"    关闭图扩展: {matches_no_graph}/{len(ground_truth)} 匹配 ({matches_no_graph/len(ground_truth)*100:.1f}%)")
                print(f"    开启图扩展: {matches_with_graph}/{len(ground_truth)} 匹配 ({matches_with_graph/len(ground_truth)*100:.1f}%)")
                print(f"    🎯 性能提升: {improvement_pct:+.1f}%")
                print(f"    🆕 发现新节点: {len(new_nodes)} 个")
                print(f"    📈 图路径质量: {path_quality:.3f}")
                print(f"    ⏱️  搜索耗时: {search_time*1000:.1f}ms")

                if improvement > 0.1:
                    print(f"    ✅ 图扩展效果显著")
                elif improvement > 0:
                    print(f"    ⚡ 图扩展效果一般")
                else:
                    print(f"    ❌ 图扩展无效果或负效果")

                print(f"\n")

            except Exception as e:
                print(f"  ❌ 分析失败: {str(e)}")
                continue

        return results

    def generate_summary_report(self, results: Dict[str, GraphExpansionMetrics]) -> str:
        """生成图扩展效果总结报告"""
        if not results:
            return "❌ 无有效分析结果"

        total_queries = len(results)
        effective_improvements = sum(1 for r in results.values() if r.improvement_ratio > 0.1)
        avg_improvement = sum(r.improvement_ratio for r in results.values()) / total_queries
        avg_new_nodes = sum(len(r.new_nodes_discovered) for r in results.values()) / total_queries
        avg_path_quality = sum(r.path_quality for r in results.values()) / total_queries

        report = f"""
{'='*70}
📈 图扩展效果分析报告
{'='*70}

📊 整体统计:
  • 分析查询数: {total_queries}
  • 有效改进查询: {effective_improvements} ({effective_improvements/total_queries*100:.1f}%)
  • 平均性能提升: {avg_improvement*100:+.1f}%
  • 平均发现新节点: {avg_new_nodes:.1f} 个
  • 平均路径质量: {avg_path_quality:.3f}

{'='*70}
"""

        # 详细查询结果
        for query, metrics in results.items():
            status = "✅" if metrics.improvement_ratio > 0.1 else "⚡" if metrics.improvement_ratio > 0 else "❌"
            report += f"""
{status} 查询: {query}
   关闭图扩展: {metrics.without_graph_hits}/{len(set(r.with_graph_hits + r.without_graph_hits for r in results.values())) if results else 0} 匹配
   开启图扩展: {metrics.with_graph_hits}/{len(set(r.with_graph_hits + r.without_graph_hits for r in results.values())) if results else 0} 匹配
   改进: {metrics.improvement_ratio*100:+.1f}%
   新节点: {len(metrics.new_nodes_discovered)} 个
   路径质量: {metrics.path_quality:.3f}
   """

        report += f"\n{'='*70}\n"

        # 诊断建议
        if avg_improvement < 0.05:
            report += """
🔧 诊断建议:
  • 图扩展效果微弱，建议检查:
    1. 图结构质量（节点连接是否合理）
    2. 边权重设置（是否反映真实关系强度）
    3. 图搜索算法（是否为最优路径选择）
    4. 相关性阈值（是否过于严格）
"""
        elif avg_improvement < 0.15:
            report += """
🔧 优化建议:
  • 图扩展有一定效果，可进一步优化:
    1. 调整图扩展深度和广度
    2. 优化路径选择算法
    3. 增加更多高质量关系数据
"""
        else:
            report += """
✅ 评估结果:
  • 图扩展效果良好，系统运行正常
"""

        return report

# 便捷函数
async def run_graph_expansion_analysis(memory_service, test_queries, test_entry_ids, filters):
    """运行图扩展分析的便捷函数"""
    analyzer = GraphExpansionAnalyzer(memory_service)
    results = await analyzer.analyze_graph_expansion_effect(test_queries, test_entry_ids, filters)
    report = analyzer.generate_summary_report(results)
    print(report)
    return results
