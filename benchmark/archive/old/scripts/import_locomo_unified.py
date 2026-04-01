#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
"""
LoCoMo 统一数据导入脚本

将 events_unified.jsonl 导入 MOYAN 系统:
1. Qdrant (向量存储) - 通过 /write API
2. Neo4j (图谱存储) - 通过 /write API 的 links 参数

生成的边类型:
- TEMPORAL_NEXT: 时序链 (prev_event → event_id)
- SAID_BY: 说话者关系 (event_id → person:speaker)
- OCCURS_AT: 时间片归属 (event_id → ts:timeslice)

用法:
    python scripts/import_locomo_unified.py \\
        --events datasets/converted/unified/events_unified.jsonl \\
        --base-url http://localhost:8000 \\
        --batch-size 20
"""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

import requests

# 禁用代理
for key in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY']:
    os.environ.pop(key, None)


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
            elif record.get("kind") == "event":
                events.append(record)
    
    return events, timeslices


def generate_deterministic_uuid(event_id: str) -> str:
    """从 event_id 生成确定性 UUID（使用 namespace UUID5）"""
    namespace = uuid.UUID('6ba7b810-9dad-11d1-80b4-00c04fd430c8')  # DNS namespace
    return str(uuid.uuid5(namespace, event_id))


def build_entry_and_links(event: dict, id_mapping: dict) -> tuple[dict, list[dict]]:
    """将单个事件转换为 /write API 的 entry 和 links
    
    Qdrant 要求 point ID 必须是 UUID 或整数，所以我们使用确定性 UUID。
    原始的 event_id 保存在 metadata 中。
    id_mapping 用于在构建边时将原始 ID 转换为 UUID。
    """
    event_id = event.get("id")
    text = event.get("text", "")
    
    if not event_id or not text:
        return None, []
    
    # 生成确定性 UUID
    qdrant_id = generate_deterministic_uuid(event_id)
    id_mapping[event_id] = qdrant_id
    
    # 提取 sample_id (从 event_id 如 conv-26_D1_3 中提取 conv-26)
    sample_id = None
    if "_" in event_id:
        sample_id = event_id.split("_")[0]  # conv-26
    
    # 构建 user_id: 用于对话隔离过滤 (如 locomo_user_conv-26)
    user_id = f"locomo_user_{sample_id}" if sample_id else "locomo_user"
    
    # 构建 MemoryEntry
    entry = {
        "id": qdrant_id,  # 使用 UUID 作为 Qdrant point ID
        "kind": "episodic",
        "modality": "text",
        "contents": [text],
        "metadata": {
            "event_id": event_id,  # 保留原始 ID
            "sample_id": sample_id,  # 对话标识（备用）
            "tenant_id": event.get("tenant_id", "locomo_bench"),
            "user_id": user_id,  # 用于对话隔离过滤
            "timestamp": event.get("timestamp"),
            "timestamp_iso": event.get("timestamp_iso"),
            "timeslice": event.get("timeslice"),
            "prev_event": event.get("prev_event"),
            "participants": event.get("participants", []),
            "source": "locomo_unified",
        },
    }
    
    # 构建边 (使用 UUID)
    links = []
    
    # 1. TEMPORAL_NEXT 边 (prev_event → event_id)
    prev_event = event.get("prev_event")
    if prev_event:
        # prev_event 的 UUID 需要在后续处理时解析
        links.append({
            "src_id": prev_event,  # 原始 ID，后续转换
            "dst_id": qdrant_id,
            "rel_type": "TEMPORAL_NEXT",
            "weight": 1.0,
            "_needs_src_conversion": True,
        })
    
    # 2. SAID_BY 边 (event_id → person:speaker)
    participants = event.get("participants", [])
    for p in participants:
        if p:
            person_id = f"person:{p}"
            links.append({
                "src_id": qdrant_id,
                "dst_id": person_id,
                "rel_type": "SAID_BY",
                "weight": 1.0,
            })
    
    # 3. OCCURS_AT 边 (event_id → timeslice UUID)
    timeslice = event.get("timeslice")
    if timeslice:
        # 时间片节点在图层按需创建；这里仅使用稳定 UUID 作为 dst_id
        ts_uuid = generate_deterministic_uuid(timeslice)
        links.append({
            "src_id": qdrant_id,
            "dst_id": ts_uuid,
            "rel_type": "OCCURS_AT",
            "weight": 1.0,
        })
    
    return entry, links


def import_batch(
    session: requests.Session,
    base_url: str,
    entries: list[dict],
    links: list[dict],
    tenant_id: str = "locomo_bench",
) -> tuple[int, int, str]:
    """批量导入一批数据，返回 (成功数, 失败数, 错误信息)"""
    if not entries:
        return 0, 0, ""
    
    payload = {"entries": entries}
    if links:
        payload["links"] = links
    
    headers = {"X-Tenant-ID": tenant_id}
    
    try:
        resp = session.post(f"{base_url}/write", json=payload, headers=headers, timeout=60.0)
        if resp.status_code == 200:
            return len(entries), 0, ""
        else:
            return 0, len(entries), f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as e:
        return 0, len(entries), str(e)


def check_service(base_url: str) -> bool:
    """检查 MOYAN 服务是否可用"""
    try:
        resp = requests.get(f"{base_url}/health", timeout=10.0)
        return resp.status_code == 200
    except Exception as e:
        print(f"    检查失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Import unified LoCoMo data to MOYAN")
    parser.add_argument(
        "--events",
        type=str,
        default="benchmark/datasets/converted/unified/events_unified.jsonl",
        help="Path to events_unified.jsonl",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="http://localhost:8000",
        help="MOYAN API base URL",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Number of events per batch",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of events to import (for testing)",
    )
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("LoCoMo 统一数据导入")
    print("=" * 70)
    
    # 1. 检查服务
    print(f"\n[1] 检查 MOYAN 服务: {args.base_url}")
    if not check_service(args.base_url):
        print(f"    ❌ 服务不可用，请确保 MOYAN 已启动")
        return 1
    print(f"    ✅ 服务正常")
    
    # 2. 加载数据
    events_path = Path(args.events)
    if not events_path.exists():
        print(f"❌ 事件文件不存在: {events_path}")
        return 1
    
    print(f"\n[2] 加载数据: {events_path}")
    events, timeslices = load_events(events_path)
    print(f"    事件数: {len(events)}")
    print(f"    时间片数: {len(timeslices)}")
    
    if args.limit:
        events = events[:args.limit]
        print(f"    限制导入: {args.limit} 条")
    
    # 3. 预处理数据
    print(f"\n[3] 预处理数据")
    all_entries: list[dict] = []
    all_links: list[dict] = []
    id_mapping: dict[str, str] = {}  # 原始 ID -> UUID

    # 仅为事件创建 MemoryEntry；TimeSlice/Person 节点由 links 在图层按需创建
    for event in events:
        entry, links = build_entry_and_links(event, id_mapping)
        if entry:
            all_entries.append(entry)
            all_links.extend(links)

    # 转换 TEMPORAL_NEXT 边的 src_id（从原始 ID 到 UUID）
    for link in all_links:
        if link.get("_needs_src_conversion"):
            original_src = link["src_id"]
            if original_src in id_mapping:
                link["src_id"] = id_mapping[original_src]
            else:
                # 如果找不到映射，使用确定性 UUID
                link["src_id"] = generate_deterministic_uuid(original_src)
            del link["_needs_src_conversion"]
    
    # 统计边类型
    link_counts = {}
    for link in all_links:
        rel_type = link["rel_type"]
        link_counts[rel_type] = link_counts.get(rel_type, 0) + 1
    
    print(f"    有效事件: {len(all_entries)}")
    print(f"    总边数: {len(all_links)}")
    for rel_type, count in sorted(link_counts.items()):
        print(f"      - {rel_type}: {count}")
    
    # 4. 批量导入
    print(f"\n[4] 开始导入 (batch_size={args.batch_size})")
    
    http_session = requests.Session()
    total_success = 0
    total_failed = 0
    start_time = time.time()
    errors = []
    
    batch_size = args.batch_size
    for i in range(0, len(all_entries), batch_size):
        batch_entries = all_entries[i:i + batch_size]
        batch_entry_ids = {e["id"] for e in batch_entries}
        
        # 筛选当前批次相关的边
        batch_links = [
            link for link in all_links
            if link["src_id"] in batch_entry_ids or link["dst_id"] in batch_entry_ids
        ]
        
        success, failed, error = import_batch(http_session, args.base_url, batch_entries, batch_links)
        total_success += success
        total_failed += failed
        
        if error:
            errors.append(error)
        
        # 进度显示
        progress = (i + len(batch_entries)) / len(all_entries) * 100
        if (i // batch_size) % 20 == 0 or i + batch_size >= len(all_entries):
            elapsed = time.time() - start_time
            rate = total_success / elapsed if elapsed > 0 else 0
            print(f"    进度: {i + len(batch_entries)}/{len(all_entries)} ({progress:.1f}%) - {rate:.1f}/s")
    
    http_session.close()
    
    # 5. 完成统计
    elapsed = time.time() - start_time
    print(f"\n[5] 导入完成")
    print(f"    成功: {total_success}")
    print(f"    失败: {total_failed}")
    print(f"    耗时: {elapsed:.1f}s")
    
    if errors:
        print(f"\n    错误信息 (前3条):")
        for err in errors[:3]:
            print(f"      - {err[:100]}")
    
    # 6. 验证
    print(f"\n[6] 验证数据")
    
    # 验证 Qdrant
    try:
        qdrant_resp = requests.get("http://localhost:6333/collections/memory_text", timeout=5)
        if qdrant_resp.status_code == 200:
            info = qdrant_resp.json()
            vectors_count = info.get("result", {}).get("vectors_count", 0)
            print(f"    Qdrant 向量数: {vectors_count}")
        else:
            print(f"    Qdrant: 无法获取信息")
    except Exception as e:
        print(f"    Qdrant 检查失败: {e}")
    
    # 验证 Neo4j
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "zhaoxiang973100"))
        with driver.session() as session:
            node_count = session.run("MATCH (n) RETURN count(n) as cnt").single()['cnt']
            edge_result = session.run("""
                MATCH ()-[r]->()
                RETURN type(r) as rel_type, count(*) as cnt
                ORDER BY cnt DESC
            """)
            print(f"    Neo4j 节点数: {node_count}")
            print(f"    Neo4j 边分布:")
            for rec in edge_result:
                print(f"      - {rec['rel_type']}: {rec['cnt']}")
        driver.close()
    except Exception as e:
        print(f"    Neo4j 检查失败: {e}")
    
    print("\n" + "=" * 70)
    
    return 0 if total_failed == 0 else 1


if __name__ == "__main__":
    exit(main())
