#!/usr/bin/env python3
"""
[Step 4: 导入数据库] 简化版 - 直接写入 entries + links

**改进点**:
- 不使用 return_id_map，因为 Step 3 已经生成了 UUID
- 分两步写入：先 entries，后 links
- 添加代理绕过
- 更好的错误处理

**输入**:
- all_entries.jsonl (from Step 3)
- all_links.jsonl   (from Step 3)

**注意**: 运行前确保设置 NO_PROXY="*" 或 no_proxy="*"
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List

import requests

# 绕过代理
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _write_entries(
    entries: List[Dict[str, Any]],
    base_url: str,
    headers: Dict[str, str],
    batch_size: int = 50,
) -> int:
    """写入 entries，返回成功写入的数量。"""
    total_written = 0
    total_batches = (len(entries) + batch_size - 1) // batch_size
    
    for i in range(0, len(entries), batch_size):
        batch = entries[i : i + batch_size]
        batch_num = i // batch_size + 1
        
        payload = {
            "entries": batch,
            "upsert": True,
            "return_id_map": False,  # 禁用 id_map
        }
        
        try:
            resp = requests.post(
                f"{base_url}/write",
                headers=headers,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=120,
            )
            resp.raise_for_status()
            total_written += len(batch)
            print(f"  ✓ Batch {batch_num}/{total_batches}: wrote {len(batch)} entries")
        except requests.exceptions.RequestException as e:
            print(f"  ✗ Batch {batch_num}/{total_batches} failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"    Response: {e.response.text[:500]}")
            continue
    
    return total_written


def _write_links(
    links: List[Dict[str, Any]],
    base_url: str,
    headers: Dict[str, str],
    batch_size: int = 100,
) -> int:
    """写入 links，返回成功写入的数量。"""
    total_written = 0
    total_batches = (len(links) + batch_size - 1) // batch_size
    
    for i in range(0, len(links), batch_size):
        batch = links[i : i + batch_size]
        batch_num = i // batch_size + 1
        
        payload = {
            "entries": [],  # 不写入 entries
            "links": batch,
            "upsert": True,
            "return_id_map": False,
        }
        
        try:
            resp = requests.post(
                f"{base_url}/write",
                headers=headers,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=120,
            )
            resp.raise_for_status()
            total_written += len(batch)
            print(f"  ✓ Batch {batch_num}/{total_batches}: wrote {len(batch)} links")
        except requests.exceptions.RequestException as e:
            print(f"  ✗ Batch {batch_num}/{total_batches} failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"    Response: {e.response.text[:500]}")
            continue
    
    return total_written


def main() -> int:
    parser = argparse.ArgumentParser(
        description="[Step 4] Import entries and links to Memory API (Simplified)."
    )
    parser.add_argument("--entries", type=str, required=True, help="Path to all_entries.jsonl")
    parser.add_argument("--links", type=str, required=True, help="Path to all_links.jsonl")
    parser.add_argument("--base-url", type=str, default="http://127.0.0.1:8000", help="Memory API base URL")
    parser.add_argument("--tenant", type=str, default="locomo_bench", help="Tenant ID")
    parser.add_argument("--api-key", type=str, default=None, help="API key (optional)")
    parser.add_argument("--batch-size", type=int, default=50, help="Batch size for writes")
    parser.add_argument("--skip-links", action="store_true", help="Skip writing links")
    args = parser.parse_args()

    entries_path = Path(args.entries)
    links_path = Path(args.links)

    entries = _load_jsonl(entries_path)
    links = _load_jsonl(links_path) if not args.skip_links else []

    print(f"📥 Loaded {len(entries)} entries and {len(links)} links")

    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "X-Tenant-ID": args.tenant,
    }
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    # 检查服务健康
    print(f"\n🔍 Checking service at {args.base_url}...")
    try:
        health_resp = requests.get(f"{args.base_url}/health", timeout=10)
        health_resp.raise_for_status()
        print(f"  ✓ Service healthy: {health_resp.json()}")
    except Exception as e:
        print(f"  ✗ Service check failed: {e}")
        return 1

    # Step 1: 写入 entries
    print(f"\n📝 Step 1: Writing {len(entries)} entries...")
    entries_written = _write_entries(entries, args.base_url, headers, args.batch_size)
    print(f"  Total: {entries_written}/{len(entries)} entries written")

    # Step 2: 写入 links
    if links and not args.skip_links:
        print(f"\n🔗 Step 2: Writing {len(links)} links...")
        links_written = _write_links(links, args.base_url, headers, args.batch_size * 2)
        print(f"  Total: {links_written}/{len(links)} links written")
    else:
        print(f"\n🔗 Step 2: Skipped (no links or --skip-links)")

    print(f"\n✅ Import complete!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
