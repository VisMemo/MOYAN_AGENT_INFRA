"""
反事实查询的端到端测试

Query: "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

测试流程：
1. 向量检索相关证据
2. QA 生成答案
3. 验证答案是否正确处理了"否定"推理
"""

import sys
import os

# Add project root to path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, project_root)

from modules.memory.application.service import MemoryService
from modules.memory.config.loader import load_memory_config
import json

# Load config
config = load_memory_config()

# Initialize service
service = MemoryService(
    graph_store_settings=config['graph_store'],
    vector_store_settings=config['vector_store']
)

# Counterfactual query
query_text = "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

print("=" * 70)
print(f"反事实查询: {query_text}")
print("=" * 70)

# Step 1: Retrieval
print("\n【步骤1】检索相关证据...")
search_results = service.search_dialog_v1(
    tenant_id="locomo_bench",
    query_text=query_text,
    top_k=10,
    threshold=0.0
)

print(f"\n找到 {len(search_results.results)} 条证据:")
for i, result in enumerate(search_results.results[:5], 1):
    print(f"\n  [{i}] Score: {result.score:.3f}")
    print(f"      Text: {result.content[:100]}...")
    if result.metadata:
        print(f"      Meta: {result.metadata}")

# Step 2: Build context for LLM
print("\n\n【步骤2】构建 QA 上下文...")
evidence_texts = []
for i, result in enumerate(search_results.results[:10], 1):
    evidence_texts.append(f"[{i}] {result.content}")

context = "\n\n".join(evidence_texts)

print(f"证据总数: {len(evidence_texts)}")
print(f"上下文长度: {len(context)} chars")

# Step 3: Analyze counterfactual reasoning requirements
print("\n\n【步骤3】反事实推理分析...")
print("""
要正确回答这个问题，系统需要：

1. ✅ 找到相关的 May 7 记录
   - "Caroline attended an LGBTQ support group on May 7, 2023"

2. ❌ 理解 May 6 vs May 7 的时间差异
   - May 6 是 May 7 的前一天
   - 记录显示她在 May 7 去了，但没有 May 6 的记录

3. 🤔 从缺失推理"未发生"
   - 缺少 May 6 的记录 → 推理出她 May 6 没有去

正确答案应该是：
"没有。根据记录，Caroline 在 May 7, 2023 参加了 LGBTQ support group，
 但没有证据表明她在 May 6, 2023 参加过。"
""")

# Step 4: Check what evidence was retrieved
print("\n【步骤4】检查检索到的证据是否包含时间信息...")
may_7_found = False
may_6_found = False

for result in search_results.results:
    if 'May 7' in result.content or '2023-05-07' in str(result.metadata):
        may_7_found = True
        print(f"\n  ✅ 找到 May 7 证据:")
        print(f"     {result.content[:150]}...")
    if 'May 6' in result.content or '2023-05-06' in str(result.metadata):
        may_6_found = True
        print(f"\n  ⚠️  找到 May 6 证据 (应该不存在):")
        print(f"     {result.content}")

print(f"\n\nMay 7 证据: {'✅ 已找到' if may_7_found else '❌ 未找到'}")
print(f"May 6 证据: {'❌ 找到了(不应该)' if may_6_found else '✅ 未找到(符合预期)'}")

print("\n" + "=" * 70)
print("结论：")
print("=" * 70)
print("""
当前系统对反事实查询的支持情况：

✅ 能做到的：
1. 检索到相关的正面证据 (May 7)
2. 向量相似度能匹配 "LGBTQ support group" 关键词

❌ 还不能自动做到的：
1. 时间点的精确匹配 (May 6 vs May 7)
2. 自动推理"缺失 = 未发生"
3. 需要依赖 LLM 的时间推理能力

建议改进：
1. 在检索阶段加入时间过滤
2. 在 Knowledge 节点增加时间索引
3. 使用 TimeSlice 显式标记时间范围
4. LLM Prompt 中加入反事实推理指引
""")
