"""
反事实查询测试：验证 TKG 是否能支持否定推理

基于 conv-26 对话内容：
- Caroline 在 May 7, 2023 (yesterday) 参加了 LGBTQ support group
- 对话发生在 May 8, 2023

反事实查询设计：
Q: "Caroline 在 May 6, 2023 有参加 LGBTQ support group 吗？"
Expected Answer: "没有证据表明 Caroline 在 May 6, 2023 参加了 support group。
                  根据记录，她在 May 7, 2023 参加了。"

这类查询需要：
1. 时间推理能力
2. 否定证据的识别
3. 从缺失信息中得出结论
"""

from neo4j import GraphDatabase
import os

uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
user = os.environ.get("NEO4J_USER", "neo4j")
password = os.environ.get("NEO4J_PASSWORD", "zhaoxiang973100")

driver = GraphDatabase.driver(uri, auth=(user, password))

print("=" * 60)
print("反事实查询测试：Caroline 在 May 6 有参加 support group 吗？")
print("=" * 60)

with driver.session() as session:
    # Query 1: 查找所有关于 LGBTQ support group 的 Knowledge
    print("\n【查询1】所有关于 LGBTQ support group 的知识:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND (k.summary CONTAINS 'LGBTQ' OR k.summary CONTAINS 'support group')
    RETURN k.summary as summary, k.data as data
    ORDER BY k.summary
    """)
    
    for i, record in enumerate(result, 1):
        print(f"\n  [{i}] {record['summary']}")
        import json
        data = json.loads(record['data'])
        if 'temporal_grounding' in data and data['temporal_grounding']:
            for tg in data['temporal_grounding']:
                print(f"      时间: {tg.get('text')} -> {tg.get('estimated')}")
        if 'source_turn_ids' in data:
            print(f"      来源: {data['source_turn_ids']}")
    
    # Query 2: 查找 Caroline 作为 Entity 参与的所有 Event
    print("\n\n【查询2】Caroline 参与的所有事件 (按时间排序):")
    result = session.run("""
    MATCH (e:Entity {manual_name: 'Caroline'})<-[:INVOLVES]-(ev:Event)
    WHERE ev.tenant_id = 'locomo_bench'
    RETURN ev.summary as event_summary
    ORDER BY ev.id
    LIMIT 10
    """)
    
    for i, record in enumerate(result, 1):
        print(f"  [{i}] {record['event_summary']}")
    
    # Query 3: 反事实推理 - 查找 May 6, 2023 的事件
    print("\n\n【查询3】May 6, 2023 (estimated date: 2023-05-06) 的证据:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND k.data CONTAINS '2023-05-06'
    RETURN k.summary as summary, k.data as data
    """)
    
    count = 0
    for record in result:
        count += 1
        print(f"  找到: {record['summary']}")
    
    if count == 0:
        print("  ❌ 无结果 - 没有 May 6, 2023 的记录")
    
    # Query 4: 验证 May 7, 2023 的证据
    print("\n\n【查询4】May 7, 2023 (estimated date: 2023-05-07) 的证据:")
    result = session.run("""
    MATCH (k:Knowledge)
    WHERE k.tenant_id = 'locomo_bench'
    AND k.data CONTAINS '2023-05-07'
    RETURN k.summary as summary
    """)
    
    for record in result:
        print(f"  ✅ 找到: {record['summary']}")

driver.close()

print("\n" + "=" * 60)
print("结论分析：")
print("=" * 60)
print("""
当前 TKG 的反事实推理能力：

✅ 支持的查询类型：
1. 正向查询：找到明确记录的事件 (May 7)
2. 时间点缺失检测：May 6 无记录

❌ 尚未完全支持：
1. 自动推理"未发生"的语义
2. 需要 LLM 层介入解释缺失 = 未发生

优化方向：
1. 在 Knowledge 中添加显式的"未发生"标记
2. 使用 TimeSlice 的完整覆盖来推理空白期
3. LLM 根据时间序列缺口进行反事实推理
""")
