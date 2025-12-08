#!/usr/bin/env python3
"""
实验脚本：验证 locomo_graph/events.jsonl + quick_import_locomo.py 逻辑 → Neo4j 的一致性

步骤：
1. 读取 locomo_graph/events.jsonl 中的事件数据
2. 用 quick_import_locomo.py 的逻辑生成边
3. 连接 Neo4j 查询实际存储的数据
4. 对比两者是否一致
"""
import json
import os
from pathlib import Path
from collections import defaultdict

os.environ["no_proxy"] = "localhost,127.0.0.1"
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

from neo4j import GraphDatabase


def load_locomo_graph_events(limit: int = 50):
    """加载 locomo_graph/events.jsonl 中的事件（跳过 timeslice）"""
    events_path = Path("benchmark/datasets/converted/locomo_graph/events.jsonl")
    events = []
    timeslices = []
    
    with events_path.open() as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("kind") == "timeslice":
                timeslices.append(record)
            elif record.get("kind") == "event":
                events.append(record)
                if len(events) >= limit:
                    break
    
    return events, timeslices


def simulate_quick_import_logic(events):
    """
    模拟 quick_import_locomo.py 的边生成逻辑
    
    返回预期生成的边列表
    """
    expected_links = []
    
    for ev in events:
        event_id = ev.get("id") or ev.get("event_id")
        if not event_id or not ev.get("text"):
            continue
        
        # 1. TEMPORAL_NEXT 边 (prev_event → event_id)
        prev_event = ev.get("prev_event")
        if prev_event and event_id:
            expected_links.append({
                "src_id": prev_event,
                "dst_id": event_id,
                "rel_type": "TEMPORAL_NEXT",
            })
        
        # 2. SAID_BY 边 (event_id → person:participant)
        participants = ev.get("participants", [])
        for p in participants:
            if p and event_id:
                expected_links.append({
                    "src_id": event_id,
                    "dst_id": f"person:{p}",
                    "rel_type": "SAID_BY",
                })
        
        # 3. OCCURS_AT 边 (event_id → ts:timeslice)
        timeslice = ev.get("timeslice")
        if timeslice and event_id:
            expected_links.append({
                "src_id": event_id,
                "dst_id": f"ts:{timeslice}",
                "rel_type": "OCCURS_AT",
            })
    
    return expected_links


def query_neo4j_data(driver, sample_event_ids: list, limit: int = 100):
    """从 Neo4j 查询实际存储的数据"""
    results = {
        "nodes": [],
        "edges_by_type": defaultdict(list),
        "edge_counts": {},
    }
    
    with driver.session() as session:
        # 1. 查询节点（按 ID 前缀匹配）
        for event_id in sample_event_ids[:5]:
            node_result = session.run("""
                MATCH (n)
                WHERE n.id CONTAINS $id_part
                RETURN n.id AS id, labels(n) AS labels, n.text AS text
                LIMIT 5
            """, id_part=event_id[:16])
            
            for rec in node_result:
                results["nodes"].append({
                    "id": rec["id"],
                    "labels": rec["labels"],
                    "text": (rec["text"] or "")[:50],
                })
        
        # 2. 统计各类型边的数量
        for rel_type in ["TEMPORAL_NEXT", "SAID_BY", "OCCURS_AT", "PARTICIPATED_IN", "CONTAINS"]:
            count_result = session.run(f"""
                MATCH ()-[r:{rel_type}]->()
                RETURN count(r) AS cnt
            """)
            results["edge_counts"][rel_type] = count_result.single()["cnt"]
        
        # 3. 查询 TEMPORAL_NEXT 边的样本
        temporal_result = session.run("""
            MATCH (a)-[r:TEMPORAL_NEXT]->(b)
            RETURN a.id AS src, b.id AS dst, type(r) AS rel
            LIMIT 10
        """)
        for rec in temporal_result:
            results["edges_by_type"]["TEMPORAL_NEXT"].append({
                "src": rec["src"],
                "dst": rec["dst"],
            })
        
        # 4. 查询 SAID_BY 边的样本
        said_by_result = session.run("""
            MATCH (a)-[r:SAID_BY]->(b)
            RETURN a.id AS src, b.id AS dst, type(r) AS rel
            LIMIT 10
        """)
        for rec in said_by_result:
            results["edges_by_type"]["SAID_BY"].append({
                "src": rec["src"],
                "dst": rec["dst"],
            })
        
        # 5. 查询 OCCURS_AT 边的样本
        occurs_at_result = session.run("""
            MATCH (a)-[r:OCCURS_AT]->(b)
            RETURN a.id AS src, b.id AS dst, type(r) AS rel
            LIMIT 10
        """)
        for rec in occurs_at_result:
            results["edges_by_type"]["OCCURS_AT"].append({
                "src": rec["src"],
                "dst": rec["dst"],
            })
    
    return results


def main():
    print("=" * 70)
    print("实验: locomo_graph/events.jsonl + quick_import_locomo.py → Neo4j 验证")
    print("=" * 70)
    
    # 1. 加载 locomo_graph 数据
    print("\n[1] 加载 locomo_graph/events.jsonl")
    events, timeslices = load_locomo_graph_events(limit=30)
    print(f"    加载了 {len(events)} 条事件, {len(timeslices)} 条时间片")
    
    # 显示样本数据结构
    if events:
        sample = events[1] if len(events) > 1 else events[0]  # 取第二条（第一条通常 prev_event=None）
        print(f"\n    样本事件字段:")
        print(f"      - id: {sample.get('id')}")
        print(f"      - prev_event: {sample.get('prev_event')}")
        print(f"      - timeslice: {sample.get('timeslice')}")
        print(f"      - participants: {sample.get('participants')}")
        print(f"      - text: {sample.get('text', '')[:50]}...")
    
    # 2. 模拟 quick_import_locomo.py 的边生成逻辑
    print("\n[2] 模拟 quick_import_locomo.py 边生成逻辑")
    expected_links = simulate_quick_import_logic(events)
    
    # 按类型统计
    link_counts = defaultdict(int)
    for link in expected_links:
        link_counts[link["rel_type"]] += 1
    
    print(f"    预期生成的边:")
    for rel_type, count in sorted(link_counts.items()):
        print(f"      - {rel_type}: {count} 条")
    
    # 显示样本边
    print(f"\n    样本边 (前5条):")
    for link in expected_links[:5]:
        print(f"      ({link['src_id'][:30]}...) -[{link['rel_type']}]-> ({link['dst_id'][:30]}...)")
    
    # 3. 连接 Neo4j 查询实际数据
    print("\n[3] 从 Neo4j 查询实际存储的数据")
    
    try:
        driver = GraphDatabase.driver(
            "bolt://localhost:7687",
            auth=("neo4j", "zhaoxiang973100")
        )
        
        sample_event_ids = [e.get("id") for e in events if e.get("id")]
        neo4j_data = query_neo4j_data(driver, sample_event_ids)
        
        print(f"\n    Neo4j 边类型统计:")
        for rel_type, count in sorted(neo4j_data["edge_counts"].items()):
            print(f"      - {rel_type}: {count} 条")
        
        print(f"\n    Neo4j TEMPORAL_NEXT 边样本:")
        for edge in neo4j_data["edges_by_type"]["TEMPORAL_NEXT"][:3]:
            print(f"      ({edge['src'][:30]}...) -> ({edge['dst'][:30]}...)")
        
        print(f"\n    Neo4j SAID_BY 边样本:")
        for edge in neo4j_data["edges_by_type"]["SAID_BY"][:3]:
            print(f"      ({edge['src'][:30]}...) -> ({edge['dst'][:30]}...)")
        
        print(f"\n    Neo4j OCCURS_AT 边样本:")
        for edge in neo4j_data["edges_by_type"]["OCCURS_AT"][:3]:
            print(f"      ({edge['src'][:30]}...) -> ({edge['dst'][:30]}...)")
        
        driver.close()
        
    except Exception as e:
        print(f"    ❌ Neo4j 连接失败: {e}")
        neo4j_data = None
    
    # 4. 对比分析
    print("\n[4] 对比分析")
    print("-" * 60)
    
    if neo4j_data:
        print("""
┌─────────────────────────────────────────────────────────────────────────┐
│                      数据对比表                                          │
├──────────────────┬──────────────────────┬──────────────────────────────┤
│ 边类型            │ quick_import 预期     │ Neo4j 实际                    │
├──────────────────┼──────────────────────┼──────────────────────────────┤""")
        
        for rel_type in ["TEMPORAL_NEXT", "SAID_BY", "OCCURS_AT"]:
            expected = link_counts.get(rel_type, 0)
            actual = neo4j_data["edge_counts"].get(rel_type, 0)
            match = "✅" if actual > 0 else "❌"
            print(f"│ {rel_type:<16} │ {expected:<20} │ {actual:<20} {match:<8} │")
        
        # 检查被丢弃的边类型
        for rel_type in ["PARTICIPATED_IN", "CONTAINS"]:
            actual = neo4j_data["edge_counts"].get(rel_type, 0)
            if actual == 0:
                print(f"│ {rel_type:<16} │ {'(不生成)':<20} │ {actual:<20} {'N/A':<8} │")
        
        print("└──────────────────┴──────────────────────┴──────────────────────────────┘")
        
        # 验证 ID 格式是否匹配
        print("\n[5] ID 格式对比")
        print("-" * 60)
        
        if events:
            locomo_graph_id = events[1].get("id") if len(events) > 1 else events[0].get("id")
            print(f"    locomo_graph ID 格式: {locomo_graph_id}")
        
        if neo4j_data["edges_by_type"]["TEMPORAL_NEXT"]:
            neo4j_src = neo4j_data["edges_by_type"]["TEMPORAL_NEXT"][0]["src"]
            neo4j_dst = neo4j_data["edges_by_type"]["TEMPORAL_NEXT"][0]["dst"]
            print(f"    Neo4j src ID 格式: {neo4j_src}")
            print(f"    Neo4j dst ID 格式: {neo4j_dst}")
            
            # 检查 ID 是否相同格式
            if locomo_graph_id and neo4j_src:
                if "sample_" in locomo_graph_id and "sample_" in neo4j_src:
                    print(f"\n    ✅ ID 格式匹配 (都使用 sample_X_session_Y_DZ_N 格式)")
                else:
                    print(f"\n    ⚠️ ID 格式不同!")
                    print(f"       locomo_graph: {locomo_graph_id[:40]}...")
                    print(f"       Neo4j: {neo4j_src[:40]}...")
    
    print("\n" + "=" * 70)
    print("实验完成")
    print("=" * 70)


if __name__ == "__main__":
    main()
