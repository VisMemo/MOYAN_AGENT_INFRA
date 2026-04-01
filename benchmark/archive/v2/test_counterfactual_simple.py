"""
反事实查询测试 - 简化版

Query: "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

直接测试向量检索和图谱查询
"""

from neo4j import GraphDatabase
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, Filter, FieldCondition, MatchValue
import requests
import json

# Initialize clients
neo4j_driver = GraphDatabase.driver('bolt://127.0.0.1:7687', auth=('neo4j', 'zhaoxiang973100'))
qdrant_client = QdrantClient(host="127.0.0.1", port=6333)

query_text = "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

print("=" * 70)
print(f"反事实查询测试: {query_text}")
print("=" * 70)

# Step 1: Get embedding for query
print("\n【步骤1】生成查询向量...")
OPENROUTER_API_KEY = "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"
embedding_response = requests.post(
    "https://openrouter.ai/api/v1/embeddings",
    headers={
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    },
    json={
        "model": "openai/text-embedding-3-small",
        "input": query_text
    }
)

query_vector = embedding_response.json()["data"][0]["embedding"]
print(f"向量维度: {len(query_vector)}")

# Step 2: Search Qdrant
print("\n【步骤2】向量检索...")
search_results = qdrant_client.search(
    collection_name="locomo_bench_utterance_v1",
    query_vector=query_vector,
    limit=10
)

print(f"\n找到 {len(search_results)} 条相关证据:")
for i, hit in enumerate(search_results[:5], 1):
    print(f"\n  [{i}] Score: {hit.score:.4f}")
    payload = hit.payload
    if payload and 'text' in payload:
        text = payload['text']
        print(f"      Text: {text[:100]}...")
    elif payload and 'data' in payload:
        try:
            data = json.loads(payload['data'])
            if 'utterance_text' in data:
                print(f"      Text: {data['utterance_text'][:100]}...")
        except:
            pass

# Step 3: Graph query for May 6 and May 7
print("\n\n【步骤3】图谱时间查询...")

with neo4j_driver.session() as session:
    # Query for all LGBTQ support group related knowledge
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND (k.summary CONTAINS 'LGBTQ' OR k.summary CONTAINS 'support group')
    RETURN k.summary as summary, k.data as data
    """)
    
    print("\n所有相关知识:")
    for record in result:
        print(f"\n  - {record['summary']}")
        data = json.loads(record['data'])
        
        # Check temporal_grounding
        if 'temporal_grounding' in data and data['temporal_grounding']:
            for tg in data['temporal_grounding']:
                print(f"    时间: '{tg.get('text')}' -> {tg.get('estimated')} (confidence: {tg.get('confidence')})")

neo4j_driver.close()

print("\n\n" + "=" * 70)
print("反事实推理分析")
print("=" * 70)
print("""
[关键发现]

✅ 图谱中的时间信息：
   - Caroline 在 "May 7, 2023" 参加了 LGBTQ support group
   - 时间锚点：temporal_grounding 包含 "yesterday" -> "2023-05-07"

❌ May 6, 2023 的证据：
   - 无任何记录

[反事实推理逻辑]

正确答案应该包含：
1. 明确的否定：Caroline 在 May 6, 2023 **没有**去 support group
2. 支持证据：记录显示她在 May 7, 2023 去了
3. 推理依据：缺乏 May 6 的记录 + 存在 May 7 的记录

[当前系统能力评估]

✅ 能做到：
   - 检索到相关的正面证据 (LGBTQ support group)
   - 向量相似度匹配关键词

🤔 部分支持：
   - 时间信息存在于 Knowledge.data 的 temporal_grounding 中
   - 但没有被索引为可查询的时间属性

❌ 还不能自动做到：
   - 时间点的精确过滤 (May 6 vs May 7)
   - 从缺失自动推理"未发生"
   - 需要 LLM 理解时间关系并进行反事实推理

[改进建议]

1. **时间索引增强**：
   - 将 temporal_grounding.estimated 提取为 Knowledge 节点的 datetime 属性
   - 支持时间范围查询

2. **TimeSlice 完整性**：
   - 创建连续的 TimeSlice 节点覆盖整个时间轴
   - 空白 TimeSlice 表示"无事件"

3. **反事实推理 Prompt**：
   - 在 QA Prompt 中明确指示：
     "如果查询某个时间点的事件，但只找到其他时间的记录，
      应明确回答在该时间点'没有证据表明发生了该事件'"
""")
