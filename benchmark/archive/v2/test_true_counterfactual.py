"""
反事实查询测试 - 地点缺失推理

基于对话内容的真正反事实查询：
"Caroline 在 May 8, 2023 (对话当天) 有去 LGBTQ support group 吗？"

对话事实：
- 对话发生在 May 8, 2023
- Caroline 说她 "yesterday" (May 7) 去了 LGBTQ support group
- May 8 当天她在和 Melanie 聊天，没有去 support group

这是典型的"某人在某天没去某地"的反事实查询。
"""

from neo4j import GraphDatabase
import json

driver = GraphDatabase.driver('bolt://127.0.0.1:7687', auth=('neo4j', 'zhaoxiang973100'))

# 反事实查询
query_text = "Caroline 在 May 8, 2023 (对话当天) 有去 LGBTQ support group 吗？"

print("=" * 80)
print(f"反事实查询 (地点缺失推理): {query_text}")
print("=" * 80)

with driver.session() as session:
    # Step 1: 找所有关于 Caroline 和 support group 的 Knowledge
    print("\n【步骤1】检索 Caroline 去 support group 的所有记录:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND k.summary CONTAINS 'Caroline'
    AND (k.summary CONTAINS 'support group' OR k.summary CONTAINS 'LGBTQ')
    RETURN k.summary as summary, k.data as data
    """)
    
    records_found = []
    for record in result:
        summary = record['summary']
        data = json.loads(record['data'])
        records_found.append({'summary': summary, 'data': data})
        
        print(f"\n  ✅ {summary}")
        
        # 提取时间信息
        if 'temporal_grounding' in data and data['temporal_grounding']:
            for tg in data['temporal_grounding']:
                print(f"     时间表达: '{tg.get('text')}'")
                print(f"     参考时间: {tg.get('reference_time')}")
                print(f"     推断日期: {tg.get('estimated')}")
    
    # Step 2: 查找 May 8 的任何事件
    print("\n\n【步骤2】查找 May 8, 2023 (对话当天) 的所有事件:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND (k.data CONTAINS '2023-05-08' OR k.summary CONTAINS 'May 8')
    RETURN k.summary as summary
    """)
    
    may_8_events = list(result)
    if may_8_events:
        print("  找到以下记录:")
        for record in may_8_events:
            print(f"    - {record['summary']}")
    else:
        print("  ❌ 无任何 May 8 的记录")
    
    # Step 3: 查找对话当天 Caroline 在做什么
    print("\n\n【步骤3】对话当天 (May 8) Caroline 实际在做什么:")
    result = session.run("""
    MATCH (e:Entity {manual_name: 'Caroline'})<-[:INVOLVES]-(ev:Event)-[:SUPPORTED_BY]->(u:UtteranceEvidence)
    WHERE ev.tenant_id = 'locomo_bench'
    RETURN ev.summary as event, u.raw_text as utterance
    ORDER BY u.t_media_start
    LIMIT 5
    """)
    
    print("  Caroline 在对话中的行为:")
    for record in result:
        print(f"    - {record['event'][:80]}...")

driver.close()

print("\n\n" + "=" * 80)
print("反事实推理分析")
print("=" * 80)

print("""
【查询问题】
"Caroline 在 May 8, 2023 (对话当天) 有去 LGBTQ support group 吗？"

【证据分析】

✅ 正面证据 (May 7):
  - Caroline attended an LGBTQ support group on May 7, 2023
  - 她说 "yesterday" 去了 → yesterday = May 7
  - reference_time: 2023-05-08 (对话当天)

❌ May 8 的证据:
  - 无任何关于 Caroline 在 May 8 去 support group 的记录
  - May 8 她在和 Melanie 对话
  - 对话中她谈论的是 May 7 去的经历（过去时）

【反事实推理逻辑】

1. 时间对比:
   - May 7: 有明确的 "attended support group" 记录
   - May 8: 无相关记录

2. 语境推理:
   - 对话发生在 May 8
   - Caroline 使用过去时 "yesterday" 描述去 support group
   - 说明 May 8 当天她没有去，是在回忆 May 7 的经历

3. 缺失即否定:
   - 如果 May 8 去了，应该有相应的 Knowledge 记录
   - 但图谱中没有，因此可以推断她没去

【正确答案】

**没有。**

Caroline 在 May 8, 2023 (对话当天) **没有**去 LGBTQ support group。

理由:
1. 她在 May 7, 2023 去了 support group
2. May 8 当天她在和 Melanie 对话，谈论 May 7 的经历
3. 没有任何证据表明她在 May 8 去过

【当前 TKG 系统的能力评估】

✅ 能做到:
  1. 存储时间信息 (temporal_grounding)
  2. 查询特定日期的事件记录
  3. 检测特定日期是否有相关记录

🤔 部分支持:
  1. 时间信息存在但不易查询 (在 JSON string 中)
  2. 需要解析才能做时间对比
  3. 缺少"在场证明"的显式标记

❌ 需要 LLM 推理:
  1. 理解"缺失 = 未发生"的语义
  2. 时间对比推理 (May 7 vs May 8)
  3. 从语境判断 (yesterday 表示过去，不是当天)

【优化建议】

1. **时间索引增强**:
   ```cypher
   // 为每个 Knowledge 添加明确的时间属性
   CREATE INDEX ON :Knowledge(event_date)
   ```

2. **在场/缺席标记**:
   ```
   为每个 Entity 在每个 TimeSlice 中创建 PRESENT_AT 或 ABSENT_FROM 关系
   ```

3. **反事实推理 Prompt**:
   ```
   系统指令：当问题询问"某人在某天是否去了某地"时：
   1. 检索该人去该地的所有记录
   2. 检查日期是否匹配
   3. 如果只有其他日期的记录，明确说明"在该日期没有去"
   4. 提供实际去的日期作为对比
   ```

【测试查询模板】

可以用于测试的其他反事实查询：
1. "Caroline 在 May 6 有去 support group 吗？" (May 7 之前)
2. "Caroline 在 May 9 有去 support group 吗？" (May 7 之后)  
3. "Melanie 在 May 7 有去游泳吗？" (她说要去，但可能还没去)
4. "Jon 在 Jan 20, 2023 有去银行上班吗？" (他 Jan 19 失业了)
""")
