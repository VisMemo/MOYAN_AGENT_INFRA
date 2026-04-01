#!/usr/bin/env python3
"""
从 Neo4j 拉取完整的节点和关系样本，用于与本地 graph 数据对比。
"""
import json
import os

# 绕过代理
os.environ["no_proxy"] = "localhost,127.0.0.1"
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

from neo4j import GraphDatabase

NEO4J_URI = "bolt://localhost:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "zhaoxiang973100"


def main():
    print("=" * 70)
    print("Neo4j Full Graph Sample Extraction (locomo_user)")
    print("=" * 70)

    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    with driver.session() as session:
        # 1. 获取所有 Label 类型及其数量
        print("\n[1] Node Labels Distribution")
        print("-" * 50)
        result = session.run("CALL db.labels() YIELD label RETURN label")
        labels = [rec["label"] for rec in result]
        for label in labels:
            count = session.run(f"MATCH (n:{label}) RETURN count(n) as c").single()["c"]
            print(f"    {label}: {count}")

        # 2. 获取所有关系类型及其数量
        print("\n[2] Relationship Types Distribution")
        print("-" * 50)
        result = session.run("CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType")
        rel_types = [rec["relationshipType"] for rec in result]
        for rt in rel_types:
            count = session.run(f"MATCH ()-[r:{rt}]->() RETURN count(r) as c").single()["c"]
            print(f"    {rt}: {count}")

        # 3. 获取 locomo_user 相关节点的完整样本
        print("\n[3] Sample Nodes with 'locomo_user' (first 3)")
        print("-" * 50)
        result = session.run("""
            MATCH (n)
            WHERE 'locomo_user' IN n.user_id
            RETURN labels(n) as labels, properties(n) as props
            ORDER BY n.timestamp ASC
            LIMIT 3
        """)
        for i, rec in enumerate(result):
            print(f"\n  --- Node {i+1} ---")
            print(f"  Labels: {rec['labels']}")
            props = rec["props"]
            for k, v in props.items():
                v_str = str(v)[:80] if len(str(v)) > 80 else str(v)
                print(f"    {k}: {v_str}")

        # 4. 获取 locomo_user 相关的关系样本
        print("\n[4] Sample Relationships involving 'locomo_user' nodes (first 5)")
        print("-" * 50)
        result = session.run("""
            MATCH (a)-[r]->(b)
            WHERE 'locomo_user' IN a.user_id OR 'locomo_user' IN b.user_id
            RETURN type(r) as rel_type, 
                   labels(a) as a_labels, a.id as a_id, a.text as a_text,
                   labels(b) as b_labels, b.id as b_id, b.text as b_text,
                   properties(r) as rel_props
            LIMIT 5
        """)
        for i, rec in enumerate(result):
            print(f"\n  --- Relationship {i+1} ---")
            print(f"  ({rec['a_labels']}) -[{rec['rel_type']}]-> ({rec['b_labels']})")
            print(f"  From: {rec['a_id']} | {(rec['a_text'] or '')[:40]}...")
            print(f"  To:   {rec['b_id']} | {(rec['b_text'] or '')[:40]}...")
            if rec["rel_props"]:
                print(f"  RelProps: {rec['rel_props']}")

        # 5. 检查 TimeSlice 节点
        print("\n[5] TimeSlice Nodes (first 3)")
        print("-" * 50)
        result = session.run("""
            MATCH (t:TimeSlice)
            RETURN properties(t) as props
            LIMIT 3
        """)
        count = 0
        for rec in result:
            count += 1
            print(f"  TimeSlice: {rec['props']}")
        if count == 0:
            print("  (No TimeSlice nodes found)")

        # 6. 检查 Entity 节点（独立的人物实体）
        print("\n[6] Entity Nodes (Person type, first 3)")
        print("-" * 50)
        result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON' OR e.type = 'Person'
            RETURN properties(e) as props
            LIMIT 3
        """)
        count = 0
        for rec in result:
            count += 1
            print(f"  Entity: {rec['props']}")
        if count == 0:
            print("  (No Person Entity nodes found)")

    driver.close()
    print("\n" + "=" * 70)
    print("Extraction Complete")
    print("=" * 70)


if __name__ == "__main__":
    main()
