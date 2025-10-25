#!/usr/bin/env python3
"""
记忆数据质量诊断工具
分析记忆条目质量问题并生成修复建议
"""

import asyncio
import sys
import os
import json
from datetime import datetime
from collections import Counter, defaultdict

# 添加项目路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, 'modules'))

try:
    from modules.memory import create_service
    from modules.memory.contracts.memory_models import SearchFilters
except ImportError as e:
    print(f"❌ 导入错误: {e}")
    sys.exit(1)


class MemoryQualityDiagnoser:
    """记忆质量诊断器"""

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

    async def analyze_memory_quality(self):
        """分析记忆数据质量"""
        print("\n" + "="*80)
        print("🔍 记忆数据质量分析")
        print("="*80)

        # 获取所有记忆条目
        test_queries = ["沙发", "couch", "living room", "电视", "person", "遥控器"]
        all_entries = []

        for query in test_queries:
            try:
                result = await self.memory_service.search(query, topk=50, expand_graph=False, scope='global')
                hits = getattr(result, 'hits', []) or []

                for hit in hits:
                    if hasattr(hit, 'entry'):
                        entry = hit.entry
                        entry_data = {
                            'id': getattr(entry, 'id', 'N/A'),
                            'kind': getattr(entry, 'kind', 'N/A'),
                            'modality': getattr(entry, 'modality', 'N/A'),
                            'contents': getattr(entry, 'contents', []),
                            'vectors': getattr(entry, 'vectors', {}),
                            'metadata': getattr(entry, 'metadata', {}),
                            'score': getattr(hit, 'score', 0.0)
                        }
                        all_entries.append(entry_data)

            except Exception as e:
                print(f"⚠️ 查询 '{query}' 失败: {e}")

        # 去重
        unique_entries = {}
        for entry in all_entries:
            entry_id = entry['id']
            if entry_id not in unique_entries:
                unique_entries[entry_id] = entry
            else:
                # 保留得分更高的
                if entry['score'] > unique_entries[entry_id]['score']:
                    unique_entries[entry_id] = entry

        print(f"\n📊 基础统计:")
        print(f"  唯一记忆条目数: {len(unique_entries)}")
        print(f"  总检索结果数: {len(all_entries)}")

        # 质量分析
        print(f"\n🔬 数据质量分析:")

        # 1. 向量数据检查
        vector_missing = 0
        vector_present = 0
        modality_stats = Counter()
        kind_stats = Counter()
        content_length_stats = []
        user_stats = Counter()
        domain_stats = Counter()

        for entry in unique_entries.values():
            # 向量检查
            vectors = entry.get('vectors', {})
            if not vectors or all(v is None for v in vectors.values()):
                vector_missing += 1
            else:
                vector_present += 1

            # 模态统计
            modality = entry.get('modality', 'unknown')
            modality_stats[modality] += 1

            # 类型统计
            kind = entry.get('kind', 'unknown')
            kind_stats[kind] += 1

            # 内容长度统计
            contents = entry.get('contents', [])
            total_content_len = sum(len(str(c)) for c in contents)
            content_length_stats.append(total_content_len)

            # 用户统计
            metadata = entry.get('metadata', {})
            user_ids = metadata.get('user_id', [])
            if isinstance(user_ids, list):
                for user_id in user_ids:
                    user_stats[user_id] += 1
            elif user_id:
                user_stats[user_id] += 1

            # 域统计
            domain = metadata.get('memory_domain', 'unknown')
            domain_stats[domain] += 1

        # 2. 问题诊断
        print(f"\n❌ 关键问题:")

        # 向量缺失问题
        vector_missing_rate = vector_missing / len(unique_entries) if unique_entries else 0
        if vector_missing_rate > 0.8:
            print(f"  🔴 严重: {vector_missing_rate*100:.1f}% 的条目缺少向量数据")
            print(f"      → 向量搜索将失效，只能依赖文本匹配")
            print(f"      → 修复方案: 检查embedding服务和记忆写入流程")
        elif vector_missing_rate > 0.5:
            print(f"  🟡 警告: {vector_missing_rate*100:.1f}% 的条目缺少向量数据")
        else:
            print(f"  🟢 向量数据: {vector_present}/{len(unique_entries)} 条目有向量数据")

        # 内容质量检查
        avg_content_length = sum(content_length_stats) / len(content_length_stats) if content_length_stats else 0
        print(f"  📝 平均内容长度: {avg_content_length:.1f} 字符")
        if avg_content_length < 10:
            print(f"      🔴 内容过于简短，语义信息不足")
        elif avg_content_length < 50:
            print(f"      🟡 内容较短，可能影响语义理解")
        else:
            print(f"      🟢 内容长度合理")

        # 模态分布检查
        print(f"  🎭 模态分布:")
        for modality, count in modality_stats.items():
            percentage = count / len(unique_entries) * 100 if unique_entries else 0
            print(f"      {modality}: {count} ({percentage:.1f}%)")

        if len(modality_stats) == 1 and 'text' in modality_stats:
            print(f"      🔴 只有文本模态，缺少多模态信息")

        # 详细样本分析
        print(f"\n📋 详细样本分析 (前5个):")
        sorted_entries = sorted(unique_entries.values(), key=lambda x: x.get('score', 0), reverse=True)[:5]

        for i, entry in enumerate(sorted_entries, 1):
            print(f"\n  [样本 {i}]")
            print(f"    ID: {entry.get('id', 'N/A')[:16]}...")
            print(f"    类型: {entry.get('kind', 'N/A')}")
            print(f"    模态: {entry.get('modality', 'N/A')}")
            print(f"    内容: {entry.get('contents', [])}")
            print(f"    向量: {'有' if entry.get('vectors') else '❌ 缺失'}")
            print(f"    得分: {entry.get('score', 0):.4f}")

            metadata = entry.get('metadata', {})
            print(f"    用户: {metadata.get('user_id', 'N/A')}")
            print(f"    域: {metadata.get('memory_domain', 'N/A')}")
            print(f"    时间: {metadata.get('created_at', 'N/A')}")

        # 3. 修复建议
        print(f"\n💡 修复建议:")

        if vector_missing_rate > 0.5:
            print(f"  1. 🔧 向量数据修复:")
            print(f"     - 检查embedding服务是否正常运行")
            print(f"     - 检查记忆写入时是否调用embedding生成")
            print(f"     - 验证向量存储是否成功")

        if len(modality_stats) == 1 and 'text' in modality_stats:
            print(f"  2. 🎭 多模态支持:")
            print(f"     - 启用视觉模态 (图像识别)")
            print(f"     - 启用音频模态 (语音转文字)")
            print(f"     - 配置多模态融合权重")

        if avg_content_length < 50:
            print(f"  3. 📝 内容丰富化:")
            print(f"     - 记忆写入时包含更多上下文")
            print(f"     - 使用LLM生成描述性内容")
            print(f"     - 保存对话的完整上下文")

        print(f"  4. 🎯 搜索优化:")
        print(f"     - 确保查询词与记忆内容的匹配")
        print(f"     - 优化文本预处理")
        print(f"     - 调整多模态权重")

        # 4. 生成质量报告
        quality_report = {
            'timestamp': datetime.now().isoformat(),
            'summary': {
                'total_entries': len(unique_entries),
                'vector_missing_rate': vector_missing_rate,
                'avg_content_length': avg_content_length,
                'modality_diversity': len(modality_stats),
                'dominant_modality': modality_stats.most_common(1)[0][0] if modality_stats else None
            },
            'modality_distribution': dict(modality_stats),
            'kind_distribution': dict(kind_stats),
            'content_stats': {
                'average_length': avg_content_length,
                'length_distribution': {
                    'short': len([l for l in content_length_stats if l < 10]),
                    'medium': len([l for l in content_length_stats if 10 <= l < 50]),
                    'long': len([l for l in content_length_stats if l >= 50])
                }
            },
            'sample_entries': sorted_entries,
            'recommendations': [
                "修复向量数据生成流程",
                "增加多模态支持",
                "丰富记忆内容",
                "优化搜索匹配算法"
            ]
        }

        return quality_report

    async def run_diagnosis(self):
        """运行完整诊断"""
        print(f"🎯 开始记忆质量诊断...")
        print(f"📅 诊断时间: {datetime.now().isoformat()}")

        # 执行分析
        quality_report = await self.analyze_memory_quality()

        # 保存报告
        os.makedirs('.artifacts/diagnosis', exist_ok=True)
        with open('.artifacts/diagnosis/memory_quality_report.json', 'w', encoding='utf-8') as f:
            json.dump(quality_report, f, ensure_ascii=False, indent=2)

        print(f"\n💾 诊断报告已保存: .artifacts/diagnosis/memory_quality_report.json")
        print(f"\n🎉 记忆质量诊断完成!")

        return quality_report


async def main():
    """主函数"""
    try:
        diagnoser = MemoryQualityDiagnoser()
        report = await diagnoser.run_diagnosis()

        # 显示核心结论
        print(f"\n" + "="*80)
        print(f"🎯 核心结论:")
        print(f"="*80)

        summary = report.get('summary', {})
        vector_missing_rate = summary.get('vector_missing_rate', 0)
        avg_content_length = summary.get('avg_content_length', 0)
        modality_diversity = summary.get('modality_diversity', 0)

        if vector_missing_rate > 0.7:
            print(f"🔴 主要问题: 记忆条目缺少向量数据 ({vector_missing_rate*100:.1f}%)")
            print(f"   → 搜索退化为纯文本匹配，语义理解失效")
            print(f"   → 需要修复embedding和向量存储流程")

        if avg_content_length < 20:
            print(f"🔴 次要问题: 内容过于简短 (平均{avg_content_length:.1f}字符)")
            print(f"   → 缺乏上下文信息，影响相关性判断")
            print(f"   → 需要丰富记忆写入内容")

        if modality_diversity == 1:
            print(f"🔴 模态问题: 只有单一模态，无多模态优势")
            print(f"   → 无法利用视觉/音频信息")
            print(f"   → 需要启用多模态处理")

        print(f"\n💡 优先修复顺序:")
        print(f"  1. 修复向量数据生成 (最重要)")
        print(f"  2. 丰富记忆内容质量")
        print(f"  3. 启用多模态支持")
        print(f"  4. 重新评估搜索参数")

    except Exception as e:
        print(f"❌ 诊断过程出错: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())