#!/usr/bin/env python3
"""
实验脚本：验证 import_with_graph.py 的转换逻辑是否与 Neo4j 中的数据一致。

步骤：
1. 读取本地 events.jsonl（convert_datasets.py 生成的）
2. 使用 import_with_graph.py 的逻辑构建图谱数据
3. 与 Neo4j 中的实际数据进行对比
"""
import json
import os
import sys
from pathlib import Path

# 绕过代理
os.environ["no_proxy"] = "localhost,127.0.0.1"
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

# 添加路径以导入 import_with_graph
sys.path.insert(0, str(Path(__file__).parent.parent))

from neo4j import GraphDatabase

# 复用 import_with_graph.py 的核心逻辑
from collections import defaultdict
from datetime import datetime
import uuid


def parse_timestamp(ts: str):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except:
        return None


def extract_entities_from_event(event):
    entities = []
    participants = event.get("participants", [])
    for p in participants:
        if p and isinstance(p, str):
            entity_id = f"person:{p.lower().replace(' ', '_')}"
            entities.append({
                "id": entity_id,
                "type": "Person",
                "cluster_label": p,
                "manual_name": p,
                "tenant_id": event.get("tenant_id", "benchmark"),
            })
    metadata = event.get("metadata", {})
    speaker = metadata.get("speaker", "")
    if speaker and speaker not in participants:
        entity_id = f"person:{speaker.lower().replace(' ', '_')}"
        entities.append({
            "id": entity_id,
            "type": "Person",
            "cluster_label": speaker,
            "manual_name": speaker,
            "tenant_id": event.get("tenant_id", "benchmark"),
        })
    return entities


def build_graph_upsert_request(events, tenant_id="benchmark"):
    """复制自 import_with_graph.py 的核心逻辑"""
    all_entities = {}
    all_events = []
    all_edges = []
    all_time_slices = []

    sessions = defaultdict(list)
    for event in events:
        session_id = event.get("session_id", "default")
        sessions[session_id].append(event)

    for session_id, session_events in sessions.items():
        session_events.sort(key=lambda e: e.get("timestamp", ""))
        if not session_events:
            continue

        first_ts = parse_timestamp(session_events[0].get("timestamp", ""))
        last_ts = parse_timestamp(session_events[-1].get("timestamp", ""))

        if first_ts and last_ts:
            time_slice = {
                "id": f"ts:{session_id}",
                "kind": "session",
                "t_abs_start": first_ts.isoformat(),
                "t_abs_end": last_ts.isoformat(),
                "tenant_id": tenant_id,
            }
            all_time_slices.append(time_slice)

        prev_event_node_id = None

        for idx, event in enumerate(session_events):
            event_id = event.get("event_id", str(uuid.uuid4()))
            text = event.get("text", "")
            timestamp = event.get("timestamp")

            event_node = {
                "id": f"event:{event_id}",
                "summary": text[:200] if text else "",
                "source": event.get("source", "locomo"),
                "tenant_id": tenant_id,
            }

            if timestamp:
                ts = parse_timestamp(timestamp)
                if ts:
                    event_node["t_abs_start"] = ts.isoformat()
                    event_node["t_abs_end"] = ts.isoformat()

            all_events.append(event_node)

            entities = extract_entities_from_event(event)
            for ent in entities:
                if ent["id"] not in all_entities:
                    all_entities[ent["id"]] = ent
                all_edges.append({
                    "src_id": ent["id"],
                    "dst_id": f"event:{event_id}",
                    "rel_type": "PARTICIPATED_IN",
                    "weight": 1.0,
                    "tenant_id": tenant_id,
                })

            if prev_event_node_id:
                all_edges.append({
                    "src_id": prev_event_node_id,
                    "dst_id": f"event:{event_id}",
                    "rel_type": "TEMPORAL_NEXT",
                    "weight": 1.0,
                    "tenant_id": tenant_id,
                })

            all_edges.append({
                "src_id": f"ts:{session_id}",
                "dst_id": f"event:{event_id}",
                "rel_type": "CONTAINS",
                "weight": 1.0,
                "tenant_id": tenant_id,
            })

            prev_event_node_id = f"event:{event_id}"

    return {
        "entities": list(all_entities.values()),
        "events": all_events,
        "edges": all_edges,
        "time_slices": all_time_slices,
    }


def main():
    print("=" * 70)
    print("实验: import_with_graph.py 逻辑验证")
    print("=" * 70)

    # 1. 加载本地 events.jsonl (使用 convert_datasets.py 生成的)
    events_path = Path("benchmark/datasets/converted/locomo/events.jsonl")
    print(f"\n[1] 加载本地数据: {events_path}")
    
    events = []
    with events_path.open() as f:
        for i, line in enumerate(f):
            if i >= 20:  # 只取前 20 条做实验
                break
            events.append(json.loads(line))
    print(f"    加载了 {len(events)} 条事件")

    # 2. 使用 import_with_graph.py 的逻辑构建图谱
    print(f"\n[2] 使用 import_with_graph.py 逻辑构建图谱")
    graph_data = build_graph_upsert_request(events, tenant_id="benchmark")
    
    print(f"    生成的实体数: {len(graph_data['entities'])}")
    print(f"    生成的事件数: {len(graph_data['events'])}")
    print(f"    生成的边数: {len(graph_data['edges'])}")
    print(f"    生成的时间片数: {len(graph_data['time_slices'])}")

    # 3. 显示生成的样本数据
    print(f"\n[3] 生成的样本数据")
    print("-" * 50)
    print("实体样本 (前2个):")
    for ent in graph_data["entities"][:2]:
        print(f"    {json.dumps(ent, ensure_ascii=False)}")
    
    print("\n事件样本 (前2个):")
    for ev in graph_data["events"][:2]:
        print(f"    id: {ev['id']}")
        print(f"    summary: {ev['summary'][:50]}...")
        print()
    
    print("边样本 (前5个):")
    for edge in graph_data["edges"][:5]:
        print(f"    ({edge['src_id']}) -[{edge['rel_type']}]-> ({edge['dst_id']})")

    # 4. 连接 Neo4j 获取实际数据进行对比
    print(f"\n[4] 从 Neo4j 获取实际数据进行对比")
    print("-" * 50)
    
    driver = GraphDatabase.driver(
        "bolt://localhost:7687", 
        auth=("neo4j", "zhaoxiang973100")
    )
    
    with driver.session() as session:
        # 获取 Neo4j 中的样本节点
        result = session.run("""
            MATCH (n)
            WHERE 'locomo_user' IN n.user_id
            RETURN labels(n) as labels, n.id as id, n.text as text, n.timestamp as ts
            ORDER BY n.timestamp ASC
            LIMIT 3
        """)
        
        print("Neo4j 节点样本:")
        for rec in result:
            print(f"    Labels: {rec['labels']}, id: {rec['id'][:30]}..., text: {(rec['text'] or '')[:40]}...")
        
        # 获取 Neo4j 中的边类型统计
        print("\nNeo4j 边类型统计:")
        for rel_type in ["SAID_BY", "TEMPORAL_NEXT", "OCCURS_AT", "PARTICIPATED_IN", "CONTAINS"]:
            count = session.run(f"MATCH ()-[r:{rel_type}]->() RETURN count(r) as c").single()["c"]
            print(f"    {rel_type}: {count}")
    
    driver.close()

    # 5. 对比分析
    print(f"\n[5] 对比分析")
    print("-" * 50)
    print("""
┌────────────────────────────────────────────────────────────────────┐
│ import_with_graph.py 生成       vs       Neo4j 实际存储            │
├────────────────────────────────────────────────────────────────────┤
│ 边类型: PARTICIPATED_IN         ↔        边类型: SAID_BY           │
│ 边类型: TEMPORAL_NEXT           ≈        边类型: TEMPORAL_NEXT     │
│ 边类型: CONTAINS                ≈        边类型: OCCURS_AT (?)     │
│ 节点: event:xxx                 ↔        节点: Entity + Episodic   │
│ 节点: person:xxx                ↔        节点: (无独立 Person)     │
│ 节点: ts:xxx (TimeSlice)        ↔        节点: (无 TimeSlice)      │
└────────────────────────────────────────────────────────────────────┘

结论:
- import_with_graph.py 生成的结构与 Neo4j 实际存储有差异
- MOYAN API (/graph/v0/upsert) 可能在内部做了转换:
  - PARTICIPATED_IN → SAID_BY
  - CONTAINS → OCCURS_AT
  - event:xxx → Entity + Episodic 标签
  - TimeSlice 可能未被持久化或转换为其他形式
""")

    print("\n" + "=" * 70)
    print("实验完成")
    print("=" * 70)


if __name__ == "__main__":
    main()
