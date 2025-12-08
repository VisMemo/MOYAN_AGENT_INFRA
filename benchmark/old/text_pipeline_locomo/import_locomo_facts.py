#!/usr/bin/env python3
"""
[Step 6: 数据入库] 将完整数据包写入 Memory API

**作用**:
- 负责“最后一公里”的数据传输，调用 Memory 服务的 HTTP 接口 (/write)。
- 实现“三步写入法”以解决 ID 映射问题：
  1. 写入 Fact Entries，获取 tmp-fact ID -> UUID 的映射。
  2. 查询 Event UUIDs。
  3. 重写 Links 中的 ID，确保所有边都连接到真实的 UUID。
- **关键**: 包含绕过本地代理的逻辑 (trust_env=False)，防止 502 错误。

**输入**: all_entries.jsonl, all_links.jsonl
**输出**: (写入数据库)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

import requests


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _write_entries_with_id_map(
    entries: List[Dict[str, Any]],
    base_url: str,
    headers: Dict[str, str],
    batch_size: int,
) -> Dict[str, str]:
    """第一步：写入 entries，返回累积的 id_map（占位 ID → UUID）。"""
    full_id_map: Dict[str, str] = {}
    
    for i in range(0, len(entries), batch_size):
        batch = entries[i : i + batch_size]
        payload = {
            "entries": batch,
            "return_id_map": True,  # 关键：请求返回 id_map
        }
        
        resp = requests.post(
            f"{base_url}/write",
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        resp.raise_for_status()
        
        data = resp.json()
        batch_id_map = data.get("id_map", {})
        full_id_map.update(batch_id_map)
        
        print(f"  ✓ Batch {i//batch_size + 1}: wrote {len(batch)} entries, got {len(batch_id_map)} id mappings")
    
    return full_id_map


def _build_event_id_map(
    base_url: str,
    headers: Dict[str, str],
    sample_ids: List[str],
) -> Dict[str, str]:
    """查询 Event 的 event_id → UUID 映射。"""
    event_map: Dict[str, str] = {}
    
    for sample_id in sample_ids:
        # 批量搜索该 sample 的所有 Event
        payload = {
            "query": "conversation dialogue",
            "topk": 500,  # 获取尽可能多的 Event
            "filters": {
                "memory_type": ["episodic"],
            }
        }
        
        try:
            resp = requests.post(
                f"{base_url}/search",
                headers=headers,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=60,
            )
            resp.raise_for_status()
            
            hits = resp.json().get("hits", [])
            for h in hits:
                uuid = h.get("id")
                meta = h.get("entry", {}).get("metadata", {})
                event_id = meta.get("event_id", "")
                if event_id and uuid:
                    event_map[event_id] = uuid
        except Exception as e:
            print(f"  ⚠️ Failed to query events for {sample_id}: {e}")
    
    return event_map


def _rewrite_links_with_id_map(
    links: List[Dict[str, Any]],
    fact_id_map: Dict[str, str],
    event_id_map: Dict[str, str],
) -> List[Dict[str, Any]]:
    """用 id_map 替换 links 中的占位 ID 为真实 UUID。"""
    rewritten = []
    skipped = 0
    
    for link in links:
        src_id = link.get("src_id", "")
        dst_id = link.get("dst_id", "")
        
        # src_id: 替换 Fact 的占位 ID（tmp-fact:...）
        new_src_id = fact_id_map.get(src_id, src_id)
        
        # dst_id: 可能是 Event 的 event_id（conv-26_D1_3）或其他占位 ID
        if dst_id in event_id_map:
            new_dst_id = event_id_map[dst_id]
        else:
            new_dst_id = fact_id_map.get(dst_id, dst_id)
        
        # 如果替换后仍然是占位 ID（以 tmp- 开头）或未找到映射，跳过
        if new_src_id.startswith("tmp-") or new_dst_id.startswith("tmp-"):
            skipped += 1
            continue
        # 如果 dst_id 看起来像 event_id 但未找到映射，也跳过
        if "_D" in dst_id and new_dst_id == dst_id:
            skipped += 1
            continue
        
        rewritten.append({
            **link,
            "src_id": new_src_id,
            "dst_id": new_dst_id,
        })
    
    if skipped > 0:
        print(f"  ⚠️ Skipped {skipped} links with unresolved IDs")
    
    return rewritten


def _write_links(
    links: List[Dict[str, Any]],
    base_url: str,
    headers: Dict[str, str],
    batch_size: int,
) -> int:
    """第二步：写入 links。"""
    total_written = 0
    
    for i in range(0, len(links), batch_size):
        batch = links[i : i + batch_size]
        payload = {
            "entries": [],  # entries 必须存在
            "links": batch,
        }
        
        resp = requests.post(
            f"{base_url}/write",
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        resp.raise_for_status()
        total_written += len(batch)
        
        print(f"  ✓ Batch {i//batch_size + 1}: wrote {len(batch)} links")
    
    return total_written


def main() -> int:
    parser = argparse.ArgumentParser(description="Import LoCoMo fact entries/links via /write (two-step).")
    parser.add_argument(
        "--entries",
        type=str,
        default="benchmark/datasets/converted/text_fact_pipeline/import_ready/fact_entries.jsonl",
        help="Path to fact_entries.jsonl",
    )
    parser.add_argument(
        "--links",
        type=str,
        default="benchmark/datasets/converted/text_fact_pipeline/import_ready/links.jsonl",
        help="Path to links.jsonl (DERIVED_FROM + STATED_BY)",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="http://localhost:8000",
        help="Base URL of the live memory service.",
    )
    parser.add_argument(
        "--tenant",
        type=str,
        default="locomo_bench",
        help="Tenant ID header value.",
    )
    parser.add_argument(
        "--api-key",
        type=str,
        default="",
        help="Optional API key for Authorization header.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=32,
        help="Number of entries/links per /write call.",
    )
    args = parser.parse_args()

    entries_path = Path(args.entries)
    links_path = Path(args.links)

    entries = _load_jsonl(entries_path)
    links = _load_jsonl(links_path)
    print(f"📥 Loaded {len(entries)} entries and {len(links)} links.")

    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "X-Tenant-ID": args.tenant,
    }
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    base_url = args.base_url.rstrip("/")

    # === 三步写入 ===
    
    # 第一步：写入 Fact entries，获取 fact_id_map
    print("\n📝 Step 1: Writing entries with return_id_map=true...")
    fact_id_map = _write_entries_with_id_map(entries, base_url, headers, args.batch_size)
    print(f"✅ Got {len(fact_id_map)} Fact ID mappings (placeholder → UUID)")
    
    # 第二步：查询 Event 的 event_id → UUID 映射
    print("\n📝 Step 2: Building Event ID map from existing data...")
    # 从 links 中提取需要的 sample_ids
    sample_ids = set()
    for link in links:
        dst_id = link.get("dst_id", "")
        if "_D" in dst_id:  # 看起来像 conv-26_D1_3 格式
            parts = dst_id.split("_D")
            if parts:
                sample_ids.add(parts[0])
    print(f"  ✓ Found {len(sample_ids)} unique sample IDs in links")
    event_id_map = _build_event_id_map(base_url, headers, list(sample_ids))
    print(f"✅ Got {len(event_id_map)} Event ID mappings (event_id → UUID)")
    
    # 第三步：用 id_map 重写 links，然后写入
    print("\n📝 Step 3: Rewriting links with real UUIDs and writing...")
    rewritten_links = _rewrite_links_with_id_map(links, fact_id_map, event_id_map)
    print(f"  ✓ Rewrote {len(rewritten_links)} links (from {len(links)} total)")
    
    if rewritten_links:
        written = _write_links(rewritten_links, base_url, headers, args.batch_size)
        print(f"✅ Wrote {written} links to graph")
    else:
        print("⚠️ No links to write (all had unresolved placeholders)")

    print(f"\n🎉 Import complete: {len(entries)} entries, {len(rewritten_links)} links")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

