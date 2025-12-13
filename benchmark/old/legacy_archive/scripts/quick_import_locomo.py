# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx[socks]",
#     "requests",
# ]
# ///
"""
快速导入 LoCoMo 数据到 MOYAN（使用 /write API）
"""

import json
import time
import httpx
from pathlib import Path

BASE_URL = "http://localhost:8000"
# 使用 locomo_graph 格式 (包含 prev_event + timeslice 字段)
# 注意: locomo/events.jsonl 使用 relations 数组格式，与本脚本不兼容
EVENTS_FILE = Path("benchmark/datasets/converted/locomo_graph/events.jsonl")

def load_events():
    events = []
    with EVENTS_FILE.open() as f:
        for line in f:
            if line.strip():
                events.append(json.loads(line))
    return events

def main():
    events = load_events()
    print(f"📦 加载 {len(events)} 条 events")
    
    # 所有有 text 的记录都是 event
    event_records = [e for e in events if e.get("text")]
    print(f"📊 过滤后: {len(event_records)} 条有效记录")
    
    client = httpx.Client(timeout=60.0)
    
    batch_size = 5
    success = 0
    failed = 0
    
    start_time = time.time()
    
    for i in range(0, len(event_records), batch_size):
        chunk = event_records[i:i+batch_size]
        
        entries = []
        links = []
        
        for ev in chunk:
            if not ev.get("text"):
                continue
            
            event_id = ev.get("id") or ev.get("event_id")
            
            entries.append({
                "kind": "episodic",
                "modality": "text",
                "contents": [ev.get("text", "")],
                "metadata": {
                    "event_id": event_id,
                    "tenant_id": "locomo_bench",
                    "user_id": ev.get("user_id", "locomo_user"),
                    "timestamp": ev.get("timestamp") or ev.get("t_abs_start_unix"),
                    "timeslice": ev.get("timeslice"),
                    "prev_event": ev.get("prev_event"),
                    "participants": ev.get("participants", []),
                    "dia_id": ev.get("metadata", {}).get("dia_id") if isinstance(ev.get("metadata"), dict) else None,
                },
            })
            
            # 构建边
            prev_event = ev.get("prev_event")
            if prev_event and event_id:
                links.append({
                    "src_id": prev_event,
                    "dst_id": event_id,
                    "rel_type": "TEMPORAL_NEXT",
                    "weight": 1.0,
                })
            
            participants = ev.get("participants", [])
            for p in participants:
                if p and event_id:
                    links.append({
                        "src_id": event_id,
                        "dst_id": f"person:{p}",
                        "rel_type": "SAID_BY",
                        "weight": 1.0,
                    })
            
            timeslice = ev.get("timeslice")
            if timeslice and event_id:
                links.append({
                    "src_id": event_id,
                    "dst_id": f"ts:{timeslice}",
                    "rel_type": "OCCURS_AT",
                    "weight": 1.0,
                })
        
        if not entries:
            continue
        
        payload = {"entries": entries}
        if links:
            payload["links"] = links
        
        try:
            resp = client.post(f"{BASE_URL}/write", json=payload)
            if resp.status_code == 200:
                success += len(entries)
            else:
                failed += len(entries)
                print(f"  ⚠️ Batch {i//batch_size}: {resp.status_code}")
        except Exception as e:
            failed += len(entries)
            print(f"  ❌ Batch {i//batch_size}: {e}")
        
        # 进度
        if (i // batch_size) % 100 == 0:
            elapsed = time.time() - start_time
            rate = success / elapsed if elapsed > 0 else 0
            print(f"  📈 进度: {i}/{len(event_records)} ({success} 成功, {failed} 失败, {rate:.1f}/s)")
    
    elapsed = time.time() - start_time
    print(f"\n✅ 完成: {success} 成功, {failed} 失败, 耗时 {elapsed:.1f}s")
    
    # 验证
    resp = client.get(f"{BASE_URL}/health")
    print(f"📊 健康检查: {resp.json()}")
    
    # 检查向量数量
    import requests
    qdrant_resp = requests.get("http://localhost:6333/collections/memory_text")
    if qdrant_resp.status_code == 200:
        info = qdrant_resp.json()
        vectors_count = info.get("result", {}).get("vectors_count", 0)
        print(f"📊 Qdrant 向量数: {vectors_count}")


if __name__ == "__main__":
    main()
