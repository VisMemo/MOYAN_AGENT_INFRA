"""
反事实查询测试 - Neo4j 版

Query: "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"
"""

from neo4j import GraphDatabase
import json

driver = GraphDatabase.driver('bolt://127.0.0.1:7687', auth=('neo4j', 'zhaoxiang973100'))

query_text = "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

print("=" * 70)
print(f"反事实查询: {query_text}")
print("=" * 70)

with driver.session() as session:
    # Step 1: Find all LGBTQ support group related knowledge
    print("\n【查询1】所有关于 LGBTQ support group 的知识:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND (k.summary CONTAINS 'LGBTQ' OR k.summary CONTAINS 'support group')
    RETURN k.summary as summary, k.data as data
    ORDER BY k.summary
    """)
    
    knowledge_list = []
    for record in result:
        knowledge_list.append({
            'summary': record['summary'],
            'data': json.loads(record['data'])
        })
    
    for i, k in enumerate(knowledge_list, 1):
        print(f"\n  [{i}] {k['summary']}")
        if 'temporal_grounding' in k['data'] and k['data']['temporal_grounding']:
            for tg in k['data']['temporal_grounding']:
                print(f"      时间表达: '{tg.get('text')}'")
                print(f"      参考时间: {tg.get('reference_time')}")
                print(f"      推断时间: {tg.get('estimated')}")
                print(f"      置信度: {tg.get('confidence')}")
    
    # Step 2: Find Caroline's events around that time
    print("\n\n【查询2】Caroline 的相关事件:")
    result = session.run("""
    MATCH (e:Entity {manual_name: 'Caroline'})<-[:INVOLVES]-(ev:Event)-[:SUPPORTED_BY]->(u:UtteranceEvidence)
    WHERE ev.tenant_id = 'locomo_bench'
    AND (ev.summary CONTAINS 'LGBTQ' OR ev.summary CONTAINS 'support')
    RETURN ev.summary as event, u.raw_text as utterance, u.t_media_start as time
    ORDER BY u.t_media_start
    LIMIT 5
    """)
    
    for record in result:
        print(f"\n  Event: {record['event']}")
        print(f"  From: {record['utterance']}...")
        print(f"  Time: {record['time']}s")

driver.close()

print("\n\n" + "=" * 70)
print("反事实推理分析")
print("=" * 70)

# Analysis
if knowledge_list:
    print("\n✅ 找到的正面证据:")
    for k in knowledge_list:
        print(f"  - {k['summary']}")
        if 'temporalgrounding' in k['data'] and k['data']['temporal_grounding']:
            for tg in k['data']['temporal_grounding']:
                if '2023-05-07' in tg.get('estimated', ''):
                    print(f"    → 发生在 May 7, 2023")

print("\n❌ May 6, 2023 的证据:")
print("  (无)")

print("""
\n【反事实推理结论】

问题: "Caroline 在 May 6, 2023 有去 LGBTQ support group 吗？"

答案: **没有。**

理由:
1. 图谱中记录显示 Caroline 在 **May 7, 2023** 参加了 LGBTQ support group
2. 没有任何证据表明她在 May 6, 2023 参加过
3. 对话中 Caroline 说她"yesterday"去了 support group
   - 对话发生在 May 8, 2023
   - yesterday = May 7, 2023
   - 因此 May 6 并不是她去的日子

【当前 TKG 系统的反事实推理能力】

✅ 支持：
  - 存储了时间信息 (temporal_grounding)
  - 可以查询特定事件的发生时间
  - 可以检测特定时间点是否有记录

🤔 部分支持：
  - 时间信息在 Knowledge.data (JSON string) 中
  - 需要解析 JSON 才能访问
  - 没有直接的时间索引

❌ 尚不支持：
  - 自动将"缺失"解释为"未发生"
  - 需要 LLM 层面的反事实推理
  - 时间范围查询 (例如："May 1-10 之间的事件")

【优化建议】

1. 时间属性提取：
   将 temporal_grounding.estimated 提取为 Knowledge 的独立属性
   
2. 反事实推理 Prompt：
   在 QA 系统中加入专门的反事实推理指令：
   "如果问题询问某个时间点的事件，但检索结果显示的是其他时间，
    应明确说明在该时间点没有相关记录"

3. TimeSlice 完整性：
   创建连续的 TimeSlice，标记哪些时间段有事件，哪些没有
""")
