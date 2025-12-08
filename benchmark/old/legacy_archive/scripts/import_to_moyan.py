#!/usr/bin/env python3
"""
将转换后的 LifeLog-Bench 数据导入 MOYAN 内存系统。

用法:
-----
# 导入 LoCoMo 数据集
python import_to_moyan.py \
    --events datasets/converted/locomo/events.jsonl \
    --batch-size 100 \
    --base-url http://localhost:8888

# 导入 LongMemEval 数据集  
python import_to_moyan.py \
    --events datasets/converted/longmemeval/events.jsonl \
    --batch-size 200 \
    --base-url http://localhost:8888
"""

from __future__ import annotations

import argparse
import json
import time
import uuid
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


def convert_to_moyan_entry(event: dict[str, Any]) -> dict[str, Any]:
    """将 LifeLog Event 转换为 MOYAN MemoryEntry 格式"""
    # 使用 UUID 格式的 ID (Qdrant 要求 unsigned int 或 UUID)
    entry_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, event["event_id"]))
    
    return {
        "id": entry_id,
        "kind": "episodic",
        "modality": "text",
        "contents": event["text"],
        "vectors": {},  # 由服务端生成
        "metadata": {
            "original_event_id": event["event_id"],  # 保留原始ID用于关联
            "timestamp": event["timestamp"],
            "participants": event.get("participants", []),
            "session_id": event.get("session_id", ""),
            "source": event.get("source", "benchmark"),
            **event.get("states", {}),
            **event.get("metadata", {}),
        }
    }


def batch_import(
    base_url: str,
    events: list[dict[str, Any]],
    user_id: str,
    memory_domain: str,
    batch_size: int = 100,
    delay: float = 0.1,
) -> dict[str, Any]:
    """批量导入事件到 MOYAN"""
    
    total = len(events)
    imported = 0
    failed = 0
    errors = []
    
    client = httpx.Client(timeout=120.0)  # 较长超时以处理大批量
    
    print(f"\n📥 Starting import: {total} events to MOYAN")
    print(f"   Base URL: {base_url}")
    print(f"   User ID: {user_id}")
    print(f"   Memory Domain: {memory_domain}")
    print(f"   Batch Size: {batch_size}")
    print("-" * 60)
    
    start_time = time.time()
    
    for i in range(0, total, batch_size):
        batch = events[i:i + batch_size]
        batch_entries = [convert_to_moyan_entry(ev) for ev in batch]
        
        payload = {
            "entries": batch_entries,
            "user_id": user_id,
            "memory_domain": memory_domain,
        }
        
        try:
            resp = client.post(
                f"{base_url}/write",
                json=payload,
            )
            
            if resp.status_code == 200:
                imported += len(batch)
            else:
                failed += len(batch)
                errors.append({
                    "batch_start": i,
                    "status": resp.status_code,
                    "error": resp.text[:500],
                })
        except Exception as e:
            failed += len(batch)
            errors.append({
                "batch_start": i,
                "error": str(e),
            })
        
        # 进度显示
        progress = (i + len(batch)) / total * 100
        elapsed = time.time() - start_time
        rate = (i + len(batch)) / elapsed if elapsed > 0 else 0
        eta = (total - i - len(batch)) / rate if rate > 0 else 0
        
        print(f"\r   Progress: {progress:5.1f}% | Imported: {imported} | Failed: {failed} | Rate: {rate:.1f} ev/s | ETA: {eta:.0f}s", end="", flush=True)
        
        time.sleep(delay)
    
    elapsed = time.time() - start_time
    print(f"\n\n✅ Import complete in {elapsed:.1f}s")
    print(f"   Imported: {imported} ({imported/total*100:.1f}%)")
    print(f"   Failed: {failed}")
    
    if errors:
        print(f"\n⚠️ Errors ({len(errors)} batches):")
        for err in errors[:5]:
            print(f"   - Batch {err.get('batch_start', '?')}: {err.get('error', 'unknown')[:100]}")
        if len(errors) > 5:
            print(f"   ... and {len(errors) - 5} more")
    
    client.close()
    
    return {
        "total": total,
        "imported": imported,
        "failed": failed,
        "elapsed_seconds": elapsed,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description="Import LifeLog events to MOYAN")
    parser.add_argument("--events", required=True, help="Path to events.jsonl")
    parser.add_argument("--base-url", default="http://localhost:8888", help="MOYAN API base URL")
    parser.add_argument("--user-id", default="benchmark_user", help="User ID for memory scoping")
    parser.add_argument("--memory-domain", default="benchmark", help="Memory domain for scoping")
    parser.add_argument("--batch-size", type=int, default=100, help="Batch size for import")
    parser.add_argument("--delay", type=float, default=0.1, help="Delay between batches (seconds)")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of events to import")
    
    args = parser.parse_args()
    
    events_path = Path(args.events)
    if not events_path.exists():
        raise FileNotFoundError(f"Events file not found: {events_path}")
    
    events = load_events(events_path)
    print(f"📂 Loaded {len(events)} events from {events_path}")
    
    if args.limit:
        events = events[:args.limit]
        print(f"   Limited to first {args.limit} events")
    
    # 检查 MOYAN 服务是否可用
    print(f"\n🔍 Checking MOYAN service at {args.base_url}...")
    try:
        resp = httpx.get(f"{args.base_url}/health", timeout=5.0)
        if resp.status_code == 200:
            print(f"   ✅ Service is healthy")
        else:
            print(f"   ⚠️ Service returned status {resp.status_code}")
    except Exception as e:
        print(f"   ❌ Service not reachable: {e}")
        print(f"\n💡 Make sure MOYAN server is running:")
        print(f"   cd modules/memory && python -m api.server")
        return
    
    # 执行导入
    result = batch_import(
        base_url=args.base_url,
        events=events,
        user_id=args.user_id,
        memory_domain=args.memory_domain,
        batch_size=args.batch_size,
        delay=args.delay,
    )
    
    # 保存导入报告
    report_path = events_path.parent / "import_report.json"
    with open(report_path, "w") as f:
        json.dump(result, f, indent=2)
    print(f"\n📊 Report saved to {report_path}")


if __name__ == "__main__":
    main()
