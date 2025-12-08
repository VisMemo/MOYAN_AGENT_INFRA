#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx[socks]",
#     "requests",
# ]
# ///
"""
LoCoMo 数据完整导入脚本 (端到端)

本脚本将 locomo_graph/events.jsonl 数据导入 MOYAN 系统，同时写入：
1. Qdrant (向量存储) - 通过 /write API
2. Neo4j (图谱存储) - 通过 /write API 的 links 参数

生成的边类型：
- TEMPORAL_NEXT: 时序链 (prev_event → event_id)
- SAID_BY: 说话者关系 (event_id → person:speaker)
- OCCURS_AT: 时间片归属 (event_id → ts:timeslice)

用法:
-----
# 1. 确保 MOYAN 服务已启动 (http://localhost:8000)
# 2. 确保已生成 locomo_graph/events.jsonl (使用 convert_locomo_to_graph.py)
# 3. 运行本脚本

cd benchmark && python scripts/import_locomo_full.py

# 可选参数：
python scripts/import_locomo_full.py \\
    --events datasets/converted/locomo_graph/events.jsonl \\
    --base-url http://localhost:8000 \\
    --tenant-id locomo_bench \\
    --batch-size 10 \\
    --clear-existing  # 清空已有数据（谨慎使用）

数据链路：
---------
locomo10.json
    ↓ convert_locomo_to_graph.py
locomo_graph/events.jsonl (prev_event + timeslice 字段)
    ↓ 本脚本 (import_locomo_full.py)
    ├── Qdrant: 向量存储 (text embedding)
    └── Neo4j: 图谱存储 (TEMPORAL_NEXT, SAID_BY, OCCURS_AT 边)
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import httpx


def load_events(events_path: Path) -> tuple[list[dict], list[dict]]:
    """加载 events.jsonl，分离 timeslice 和 event 记录"""
    events = []
    timeslices = []
    
    with events_path.open() as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("kind") == "timeslice":
                timeslices.append(record)
            elif record.get("kind") == "event" or record.get("text"):
                events.append(record)
    
    return events, timeslices


def build_entry_and_links(event: dict, tenant_id: str) -> tuple[dict, list[dict]]:
    """将单个事件转换为 /write API 的 entry 和 links"""
    event_id = event.get("id") or event.get("event_id")
    if not event_id or not event.get("text"):
        return None, []
    
    # 构建 MemoryEntry
    entry = {
        "id": event_id,  # 使用原始 ID，保持一致性
        "kind": "episodic",
        "modality": "text",
        "contents": [event.get("text", "")],
        "metadata": {
            "event_id": event_id,
            "tenant_id": tenant_id,
            "user_id": event.get("user_id", "locomo_user"),
            "timestamp": event.get("timestamp") or event.get("t_abs_start_unix"),
            "t_abs_start": event.get("t_abs_start"),
            "timeslice": event.get("timeslice"),
            "prev_event": event.get("prev_event"),
            "participants": event.get("participants", []),
            "source": "locomo",
        },
    }
    
    # 构建边
    links = []
    
    # 1. TEMPORAL_NEXT 边 (prev_event → event_id)
    prev_event = event.get("prev_event")
    if prev_event:
        links.append({
            "src_id": prev_event,
            "dst_id": event_id,
            "rel_type": "TEMPORAL_NEXT",
            "weight": 1.0,
        })
    
    # 2. SAID_BY 边 (event_id → person:speaker)
    participants = event.get("participants", [])
    for p in participants:
        if p:
            links.append({
                "src_id": event_id,
                "dst_id": f"person:{p}",
                "rel_type": "SAID_BY",
                "weight": 1.0,
            })
    
    # 3. OCCURS_AT 边 (event_id → ts:timeslice)
    timeslice = event.get("timeslice")
    if timeslice:
        links.append({
            "src_id": event_id,
            "dst_id": f"ts:{timeslice}",
            "rel_type": "OCCURS_AT",
            "weight": 1.0,
        })
    
    return entry, links


def import_batch(
    client: httpx.Client,
    base_url: str,
    entries: list[dict],
    links: list[dict],
) -> tuple[int, int]:
    """批量导入一批数据"""
    if not entries:
        return 0, 0
    
    payload = {"entries": entries}
    if links:
        payload["links"] = links
    
    try:
        resp = client.post(f"{base_url}/write", json=payload)
        if resp.status_code == 200:
            return len(entries), 0
        else:
            print(f"    ⚠️ HTTP {resp.status_code}: {resp.text[:200]}")
            return 0, len(entries)
    except Exception as e:
        print(f"    ❌ Error: {e}")
        return 0, len(entries)


def check_service(client: httpx.Client, base_url: str) -> bool:
    """检查 MOYAN 服务是否可用"""
    try:
        resp = client.get(f"{base_url}/health")
        if resp.status_code == 200:
            return True
    except Exception:
        pass
    return False


def main():
    parser = argparse.ArgumentParser(description="Import LoCoMo data to MOYAN (Vector + Graph)")
    parser.add_argument(
        "--events",
        type=str,
        default="benchmark/datasets/converted/locomo_graph/events.jsonl",
        help="Path to events.jsonl (locomo_graph format)",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="http://localhost:8000",
        help="MOYAN API base URL",
    )
    parser.add_argument(
        "--tenant-id",
        type=str,
        default="locomo_bench",
        help="Tenant ID for data isolation",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10,
        help="Number of events per batch",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of events to import (for testing)",
    )
    parser.add_argument(
        "--clear-existing",
        action="store_true",
        help="Clear existing data before import (use with caution)",
    )
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("LoCoMo 数据完整导入 (Vector + Graph)")
    print("=" * 70)
    
    # 1. 检查输入文件
    events_path = Path(args.events)
    if not events_path.exists():
        print(f"❌ 事件文件不存在: {events_path}")
        print(f"   请先运行: python scripts/convert_locomo_to_graph.py")
        return 1
    
    # 2. 加载数据
    print(f"\n[1] 加载数据: {events_path}")
    events, timeslices = load_events(events_path)
    print(f"    事件数: {len(events)}")
    print(f"    时间片数: {len(timeslices)}")
    
    if args.limit:
        events = events[:args.limit]
        print(f"    限制导入: {args.limit} 条")
    
    # 3. 检查服务
    print(f"\n[2] 检查 MOYAN 服务: {args.base_url}")
    client = httpx.Client(timeout=60.0)
    
    if not check_service(client, args.base_url):
        print(f"    ❌ 服务不可用，请确保 MOYAN 已启动")
        return 1
    print(f"    ✅ 服务正常")
    
    # 4. 预处理数据
    print(f"\n[3] 预处理数据")
    all_entries = []
    all_links = []
    
    for event in events:
        entry, links = build_entry_and_links(event, args.tenant_id)
        if entry:
            all_entries.append(entry)
            all_links.extend(links)
    
    # 统计边类型
    link_counts = {}
    for link in all_links:
        rel_type = link["rel_type"]
        link_counts[rel_type] = link_counts.get(rel_type, 0) + 1
    
    print(f"    有效事件: {len(all_entries)}")
    print(f"    总边数: {len(all_links)}")
    for rel_type, count in sorted(link_counts.items()):
        print(f"      - {rel_type}: {count}")
    
    # 5. 批量导入
    print(f"\n[4] 开始导入 (batch_size={args.batch_size})")
    
    total_success = 0
    total_failed = 0
    start_time = time.time()
    
    batch_size = args.batch_size
    for i in range(0, len(all_entries), batch_size):
        batch_entries = all_entries[i:i + batch_size]
        batch_entry_ids = {e["id"] for e in batch_entries}
        
        # 筛选当前批次相关的边
        batch_links = [
            link for link in all_links
            if link["src_id"] in batch_entry_ids or link["dst_id"] in batch_entry_ids
        ]
        
        success, failed = import_batch(client, args.base_url, batch_entries, batch_links)
        total_success += success
        total_failed += failed
        
        # 进度
        progress = (i + len(batch_entries)) / len(all_entries) * 100
        if (i // batch_size) % 50 == 0 or i + batch_size >= len(all_entries):
            elapsed = time.time() - start_time
            rate = total_success / elapsed if elapsed > 0 else 0
            print(f"    进度: {i + len(batch_entries)}/{len(all_entries)} ({progress:.1f}%) - {rate:.1f}/s")
    
    # 6. 完成统计
    elapsed = time.time() - start_time
    print(f"\n[5] 导入完成")
    print(f"    成功: {total_success}")
    print(f"    失败: {total_failed}")
    print(f"    耗时: {elapsed:.1f}s")
    
    # 7. 验证
    print(f"\n[6] 验证结果")
    try:
        import requests
        qdrant_resp = requests.get("http://localhost:6333/collections/memory_text", timeout=5)
        if qdrant_resp.status_code == 200:
            info = qdrant_resp.json()
            vectors_count = info.get("result", {}).get("vectors_count", 0)
            print(f"    Qdrant 向量数: {vectors_count}")
    except Exception as e:
        print(f"    Qdrant 检查失败: {e}")
    
    print(f"\n    提示: 运行以下命令验证 Neo4j 图谱:")
    print(f"    python scripts/tools/verify_locomo_graph_neo4j.py")
    
    print("\n" + "=" * 70)
    
    client.close()
    return 0


if __name__ == "__main__":
    exit(main())
