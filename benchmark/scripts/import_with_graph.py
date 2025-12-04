#!/usr/bin/env python3
"""
将 LifeLog 数据完整导入 MOYAN（向量 + TKG 图谱）

正确的导入流程：
1. 写入 MemoryEntry → Qdrant (向量检索)
2. 写入 GraphUpsertRequest → Neo4j (TKG 图谱)

这样才能测试 MOYAN 的真正优势：
- 向量相似度 (alpha_vector: 0.35)
- BM25 关键词 (beta_bm25: 0.50)  
- 图扩展 (gamma_graph: 0.15) ← 需要图谱才能生效
- 时间衰减 (delta_recency: 0.05)

用法:
-----
cd benchmark && unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY && \
uv run python scripts/import_with_graph.py \
    --events datasets/converted/locomo/events.jsonl \
    --base-url http://localhost:8000 \
    --user-id locomo \
    --memory-domain benchmark \
    --batch-size 50
"""

from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx


def load_events(events_path: Path) -> list[dict[str, Any]]:
    """加载JSONL格式的事件数据"""
    events = []
    with open(events_path) as f:
        for line in f:
            if line.strip():
                events.append(json.loads(line))
    return events


def parse_timestamp(ts: str) -> datetime | None:
    """解析时间戳"""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except:
        return None


def extract_entities_from_event(event: dict[str, Any]) -> list[dict[str, Any]]:
    """从事件中抽取实体"""
    entities = []
    
    # 参与者作为人物实体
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
    
    # 从 metadata 中提取 speaker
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


def extract_simple_entities_from_text(text: str) -> list[str]:
    """从文本中简单抽取可能的实体（地点、事件关键词）"""
    # 常见地点关键词
    place_patterns = [
        r'\b(hospital|restaurant|park|school|office|home|cafe|gym|church|museum)\b',
        r'\b(New York|San Francisco|Los Angeles|Chicago|Boston)\b',
    ]
    
    entities = []
    for pattern in place_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        entities.extend(matches)
    
    return list(set(entities))


def build_graph_upsert_request(
    events: list[dict[str, Any]],
    tenant_id: str = "benchmark",
) -> dict[str, Any]:
    """构建完整的图谱数据"""
    
    # 收集所有实体
    all_entities: dict[str, dict] = {}
    all_events: list[dict] = []
    all_edges: list[dict] = []
    all_time_slices: list[dict] = []
    
    # 按 session 分组
    sessions: dict[str, list[dict]] = defaultdict(list)
    
    for event in events:
        session_id = event.get("session_id", "default")
        sessions[session_id].append(event)
    
    # 处理每个 session
    for session_id, session_events in sessions.items():
        # 按时间排序
        session_events.sort(key=lambda e: e.get("timestamp", ""))
        
        if not session_events:
            continue
        
        # 创建 session 的时间切片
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
            
            # 创建事件节点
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
            
            # 抽取并添加实体
            entities = extract_entities_from_event(event)
            for ent in entities:
                if ent["id"] not in all_entities:
                    all_entities[ent["id"]] = ent
                
                # 创建 PARTICIPATED_IN 边
                all_edges.append({
                    "src_id": ent["id"],
                    "dst_id": f"event:{event_id}",
                    "rel_type": "PARTICIPATED_IN",
                    "weight": 1.0,
                    "tenant_id": tenant_id,
                })
            
            # 创建时序边 TEMPORAL_NEXT
            if prev_event_node_id:
                all_edges.append({
                    "src_id": prev_event_node_id,
                    "dst_id": f"event:{event_id}",
                    "rel_type": "TEMPORAL_NEXT",
                    "weight": 1.0,
                    "tenant_id": tenant_id,
                })
            
            # 创建 session 包含边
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
        "segments": [],
        "evidences": [],
        "utterances": [],
        "places": [],
        "regions": [],
        "states": [],
        "knowledge": [],
        "pending_equivs": [],
    }


def convert_to_moyan_entry(event: dict[str, Any]) -> dict[str, Any]:
    """将 LifeLog Event 转换为 MOYAN MemoryEntry 格式"""
    entry_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, event["event_id"]))
    
    return {
        "id": entry_id,
        "kind": "episodic",
        "modality": "text",
        "contents": event["text"],
        "vectors": {},
        "metadata": {
            "original_event_id": event["event_id"],
            "timestamp": event["timestamp"],
            "participants": event.get("participants", []),
            "session_id": event.get("session_id", ""),
            "source": event.get("source", "benchmark"),
            **event.get("states", {}),
            **event.get("metadata", {}),
        }
    }


def batch_import_vectors(
    client: httpx.Client,
    base_url: str,
    events: list[dict[str, Any]],
    user_id: str,
    memory_domain: str,
    batch_size: int = 100,
) -> dict[str, Any]:
    """批量导入向量"""
    
    total = len(events)
    imported = 0
    failed = 0
    
    print(f"\n📥 Phase 1: Importing vectors to Qdrant...")
    
    for i in range(0, total, batch_size):
        batch = events[i:i + batch_size]
        batch_entries = [convert_to_moyan_entry(ev) for ev in batch]
        
        payload = {
            "entries": batch_entries,
            "user_id": user_id,
            "memory_domain": memory_domain,
        }
        
        try:
            resp = client.post(f"{base_url}/write", json=payload)
            if resp.status_code == 200:
                imported += len(batch)
            else:
                failed += len(batch)
        except Exception as e:
            failed += len(batch)
        
        progress = (i + len(batch)) / total * 100
        print(f"\r   [{i + len(batch)}/{total}] {progress:.1f}%", end="", flush=True)
    
    print(f"\n   ✓ Vectors: {imported} imported, {failed} failed")
    
    return {"imported": imported, "failed": failed}


def import_graph(
    client: httpx.Client,
    base_url: str,
    graph_data: dict[str, Any],
    tenant_id: str = "benchmark",
) -> dict[str, Any]:
    """导入图谱数据"""
    
    print(f"\n📥 Phase 2: Importing graph to Neo4j...")
    print(f"   Entities: {len(graph_data.get('entities', []))}")
    print(f"   Events: {len(graph_data.get('events', []))}")
    print(f"   Edges: {len(graph_data.get('edges', []))}")
    print(f"   TimeSlices: {len(graph_data.get('time_slices', []))}")
    
    try:
        resp = client.post(
            f"{base_url}/graph/v0/upsert",
            json=graph_data,
            headers={"X-Tenant-ID": tenant_id},
            timeout=300.0,  # 较长超时
        )
        
        if resp.status_code == 200:
            result = resp.json()
            print(f"   ✓ Graph import complete: {result}")
            return {"ok": True, "result": result}
        else:
            print(f"   ✗ Graph import failed: {resp.status_code} - {resp.text[:500]}")
            return {"ok": False, "error": resp.text}
    
    except Exception as e:
        print(f"   ✗ Graph import error: {e}")
        return {"ok": False, "error": str(e)}


def main():
    parser = argparse.ArgumentParser(description="Import LifeLog events with graph to MOYAN")
    parser.add_argument("--events", required=True, help="Path to events.jsonl")
    parser.add_argument("--base-url", default="http://localhost:8000", help="MOYAN API base URL")
    parser.add_argument("--user-id", default="benchmark_user", help="User ID for memory scoping")
    parser.add_argument("--memory-domain", default="benchmark", help="Memory domain for scoping")
    parser.add_argument("--batch-size", type=int, default=100, help="Batch size for vector import")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of events")
    parser.add_argument("--skip-vectors", action="store_true", help="Skip vector import (only graph)")
    parser.add_argument("--skip-graph", action="store_true", help="Skip graph import (only vectors)")
    
    args = parser.parse_args()
    
    events_path = Path(args.events)
    if not events_path.exists():
        raise FileNotFoundError(f"Events file not found: {events_path}")
    
    events = load_events(events_path)
    print(f"📂 Loaded {len(events)} events from {events_path}")
    
    if args.limit:
        events = events[:args.limit]
        print(f"   Limited to first {args.limit} events")
    
    # 检查服务
    print(f"\n🔍 Checking MOYAN service at {args.base_url}...")
    client = httpx.Client(timeout=60.0)
    
    try:
        resp = client.get(f"{args.base_url}/health")
        if resp.status_code == 200:
            print(f"   ✓ Service is healthy")
        else:
            print(f"   ⚠ Service returned {resp.status_code}")
    except Exception as e:
        print(f"   ✗ Service not reachable: {e}")
        return
    
    start_time = time.time()
    
    # Phase 1: 导入向量
    if not args.skip_vectors:
        vector_result = batch_import_vectors(
            client, args.base_url, events,
            args.user_id, args.memory_domain, args.batch_size
        )
    
    # Phase 2: 构建并导入图谱
    if not args.skip_graph:
        graph_data = build_graph_upsert_request(events, tenant_id=args.memory_domain)
        graph_result = import_graph(client, args.base_url, graph_data, tenant_id=args.memory_domain)
    
    elapsed = time.time() - start_time
    
    print(f"\n{'=' * 60}")
    print(f"✅ Import complete in {elapsed:.1f}s")
    print(f"   Events processed: {len(events)}")
    print(f"{'=' * 60}")
    
    # 保存图谱数据用于调试
    if not args.skip_graph:
        graph_debug_path = events_path.parent / "graph_data_debug.json"
        with open(graph_debug_path, "w") as f:
            # 只保存摘要信息
            summary = {
                "entities_count": len(graph_data.get("entities", [])),
                "events_count": len(graph_data.get("events", [])),
                "edges_count": len(graph_data.get("edges", [])),
                "sample_entities": graph_data.get("entities", [])[:5],
                "sample_events": graph_data.get("events", [])[:5],
                "sample_edges": graph_data.get("edges", [])[:10],
            }
            json.dump(summary, f, indent=2, ensure_ascii=False)
        print(f"\n📊 Graph debug info saved to: {graph_debug_path}")
    
    client.close()


if __name__ == "__main__":
    main()
