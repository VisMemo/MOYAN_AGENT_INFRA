#!/usr/bin/env python3
"""
[Step 2: 图结构转换] 将 FactItems 映射为图结构草稿

**作用**:
- 负责将抽取的“扁平”Fact 数据转换为 Memory 系统的“图谱”格式 (Entry + Link)。
- 生成稳定的 UUID (通过 uuid5 + namespace)，确保多次运行结果一致。
- 建立基础连接：
  - DERIVED_FROM: Fact -> Event (溯源)
  - CONTAINS: TimeSlice -> Fact (时空归属)

**输入**: 
- facts_locomo.jsonl (from Step 1)
- events_unified.jsonl (from convert_locomo_unified.py)
**输出**:
- fact_entries.jsonl (节点)
- fact_links.jsonl (边)
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def _generate_uuid(namespace: str, name: str) -> str:
    # Use a fixed namespace for reproducibility
    ns = uuid.uuid5(uuid.NAMESPACE_DNS, namespace)
    return str(uuid.uuid5(ns, name))

def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _build_event_index(events: List[Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """构建 (sample_id, dia_id) -> event_id 的索引。

    unified events 中：
    - id 形如 conv-26_D2_4
    - metadata.sample_id = "conv-26"
    - metadata.dia_id    = "D2:4"
    """

    index: Dict[Tuple[str, str], str] = {}
    for e in events:
        if e.get("kind") != "event":
            continue
        meta = e.get("metadata") or {}
        sample_id = str(meta.get("sample_id") or "").strip()
        dia_id = str(meta.get("dia_id") or "").strip()
        if not sample_id or not dia_id:
            continue
        index[(sample_id, dia_id)] = str(e.get("id"))
    return index


def _build_timeslice_index(events: List[Dict[str, Any]]) -> Dict[Tuple[str, int], str]:
    """构建 (sample_id, session_num) -> timeslice_id 的索引。

    unified events 中 timeslice 节点：
    - kind = "timeslice"
    - id 形如 "conv-26_session_1_ts"
    - 从 id 中解析 sample_id 和 session_num
    """
    index: Dict[Tuple[str, int], str] = {}
    pattern = re.compile(r"^(.+)_session_(\d+)_ts$")
    for e in events:
        if e.get("kind") != "timeslice":
            continue
        ts_id = str(e.get("id") or "")
        match = pattern.match(ts_id)
        if match:
            sample_id = match.group(1)
            session_num = int(match.group(2))
            index[(sample_id, session_num)] = ts_id
    return index


def _parse_dia_id(dia_id: str) -> Optional[Tuple[int, int]]:
    """解析 dia_id 格式，返回 (session_num, turn_num) 或 None。
    
    支持格式：
    - "D2:4" -> (2, 4)
    - "D10:15" -> (10, 15)
    """
    match = re.match(r"^D(\d+):(\d+)$", dia_id.strip())
    if match:
        return int(match.group(1)), int(match.group(2))
    return None


def _validate_turn_ids(turn_ids: List[Any], sample_id: str, fact_idx: int) -> List[str]:
    """校验并规范化 turn_ids，返回有效的 dia_id 列表，打印警告。"""
    valid_ids: List[str] = []
    invalid_ids: List[str] = []
    
    for tid in turn_ids:
        tid_str = str(tid).strip()
        # 尝试解析
        parsed = _parse_dia_id(tid_str)
        if parsed:
            valid_ids.append(tid_str)
        else:
            invalid_ids.append(tid_str)
    
    if invalid_ids:
        print(f"  ⚠️  Fact {fact_idx} (sample={sample_id}): invalid turn_ids format: {invalid_ids}")
    
    return valid_ids


def main() -> int:
    parser = argparse.ArgumentParser(description="Map LoCoMo FactItems to graph-friendly entries/edges.")
    parser.add_argument(
        "--facts",
        type=str,
        default="benchmark/datasets/converted/text_pipeline/facts_locomo.jsonl",
        help="Path to facts_locomo.jsonl",
    )
    parser.add_argument(
        "--events",
        type=str,
        default="benchmark/datasets/converted/unified/events_unified.jsonl",
        help="Path to events_unified.jsonl",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="benchmark/datasets/converted/text_pipeline",
        help="Output directory for fact_entries.jsonl / fact_links.jsonl",
    )
    parser.add_argument(
        "--tenant",
        type=str,
        default="locomo_bench",
        help="Tenant ID for generated entries.",
    )
    parser.add_argument(
        "--user-prefix",
        type=str,
        default="locomo_user_",
        help="Prefix to build user_id from sample_id.",
    )
    args = parser.parse_args()

    facts_path = Path(args.facts)
    events_path = Path(args.events)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    facts_raw = _load_jsonl(facts_path)
    events_raw = _load_jsonl(events_path)

    ev_index = _build_event_index(events_raw)
    ts_index = _build_timeslice_index(events_raw)
    print(f"📥 Loaded {len(facts_raw)} fact records, {len(events_raw)} events")
    print(f"   Event index size={len(ev_index)}, TimeSlice index size={len(ts_index)}")

    entries_path = out_dir / "fact_entries.jsonl"
    links_path = out_dir / "fact_links.jsonl"

    entries_count = 0
    links_count = 0
    derived_from_count = 0
    contains_count = 0
    missing_event_warnings = 0
    missing_timeslice_warnings = 0
    linked_sessions: Set[Tuple[str, int]] = set()  # 记录已关联的 (sample, session)

    with entries_path.open("w", encoding="utf-8") as fe, links_path.open("w", encoding="utf-8") as fl:
        for i, rec in enumerate(facts_raw):
            op = str(rec.get("op", "ADD")).upper()
            if op == "KEEP":
                continue
            if op == "DELETE":
                # 删除流程暂不在实验管线中实现，跳过
                continue

            fact_type = rec.get("type") or rec.get("fact_type") or "fact"
            statement = (rec.get("statement") or "").strip()
            if not statement:
                continue

            sample_id = rec.get("source_sample_id") or rec.get("sample_id")
            sample_id = str(sample_id or "").strip()
            user_id = args.user_prefix + sample_id if sample_id else None

            logical_id = f"fact:{sample_id}:{i}"
            # Generate a real UUID based on logical_id to avoid server-side mapping issues
            fact_uuid = _generate_uuid("locomo.facts", logical_id)

            # 校验 turn_ids 格式
            raw_turn_ids = rec.get("source_turn_ids") or []
            valid_turn_ids = _validate_turn_ids(raw_turn_ids, sample_id, i)

            metadata: Dict[str, Any] = {
                "memory_domain": "dialog",
                "source": "locomo_text_pipeline",
                "fact_type": fact_type,
                "scope": rec.get("scope") or "until_changed",
                "status": rec.get("status") or "n/a",
                "source_sample_id": sample_id,
                "source_session_id": rec.get("source_session_id"),
                "source_turn_ids": valid_turn_ids,
                "rationale": rec.get("rationale"),
            }

            entry = {
                "kind": "semantic",
                "modality": "text",
                "contents": [statement],
                "metadata": metadata,
                # 使用生成的 UUID
                "id": fact_uuid,
                "tenant_id": args.tenant,
            }
            if user_id:
                entry["metadata"]["user_id"] = user_id

            fe.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_count += 1

            # DERIVED_FROM: Fact -> Event(s)
            for turn_id in valid_turn_ids:
                eid = ev_index.get((sample_id, turn_id))
                if not eid:
                    missing_event_warnings += 1
                    if missing_event_warnings <= 5:  # 只打印前5个警告
                        print(f"  ⚠️  Fact {i}: event not found for ({sample_id}, {turn_id})")
                    continue
                link = {
                    "src_id": fact_uuid,
                    "dst_id": eid,
                    "rel_type": "DERIVED_FROM",
                    "weight": 1.0,
                }
                fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                links_count += 1
                derived_from_count += 1

            # CONTAINS: TimeSlice -> Fact（使用真实的 timeslice 节点）
            # 从 turn_ids 解析出所有涉及的 session，为每个 session 创建 CONTAINS 边
            sessions_for_fact: Set[int] = set()
            for turn_id in valid_turn_ids:
                parsed = _parse_dia_id(turn_id)
                if parsed:
                    sessions_for_fact.add(parsed[0])  # session_num

            for session_num in sessions_for_fact:
                ts_id = ts_index.get((sample_id, session_num))
                if not ts_id:
                    if (sample_id, session_num) not in linked_sessions:
                        missing_timeslice_warnings += 1
                        if missing_timeslice_warnings <= 3:
                            print(f"  ⚠️  Fact {i}: timeslice not found for ({sample_id}, session_{session_num})")
                    continue
                # 避免重复写同一个 CONTAINS 边
                if (sample_id, session_num) not in linked_sessions or True:  # 每个 fact 都要建边
                    link = {
                        "src_id": ts_id,
                        "dst_id": fact_uuid,
                        "rel_type": "CONTAINS",
                        "weight": 1.0,
                    }
                    fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                    links_count += 1
                    contains_count += 1
                    linked_sessions.add((sample_id, session_num))

    print(f"\n✅ Wrote {entries_count} fact entries to {entries_path}")
    print(f"✅ Wrote {links_count} links to {links_path}")
    print(f"   - DERIVED_FROM edges: {derived_from_count}")
    print(f"   - CONTAINS edges: {contains_count}")
    if missing_event_warnings > 5:
        print(f"   ⚠️  {missing_event_warnings} total missing event warnings (only first 5 shown)")
    if missing_timeslice_warnings > 3:
        print(f"   ⚠️  {missing_timeslice_warnings} total missing timeslice warnings (only first 3 shown)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

