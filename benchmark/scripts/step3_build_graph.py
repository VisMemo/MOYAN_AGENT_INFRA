#!/usr/bin/env python3
"""
[Step 3: 构建完整图谱] 合并所有节点 + 生成所有边

**职责**:
- 合并 Event + TimeSlice + Fact 节点到一个输出文件
- 生成完整的边关系 (DERIVED_FROM, BELONGS_TO, CONTAINS)
- 修复数据类型问题 (importance 字符串 → 数值)

**输入**:
- events.jsonl (from Step 1: Event + TimeSlice 节点)
- facts.jsonl  (from Step 2: LLM 抽取的 Fact)

**输出**:
- all_entries.jsonl (合并的节点: Fact + Event + TimeSlice)
- all_links.jsonl   (所有边)

**边类型**:
- DERIVED_FROM: Fact → Event (Fact 从哪轮对话抽取)
- BELONGS_TO:   Event → TimeSlice (Event 属于哪个 Session)
- CONTAINS:     TimeSlice → Fact (Session 包含哪些 Fact)
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


IMPORTANCE_MAP = {
    "low": 0.3,
    "medium": 0.5,
    "high": 0.8,
}


def _generate_uuid(namespace: str, name: str) -> str:
    ns = uuid.uuid5(uuid.NAMESPACE_DNS, namespace)
    return str(uuid.uuid5(ns, name))


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _normalize_importance(value: Any) -> float:
    if value is None:
        return 0.5
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return IMPORTANCE_MAP.get(value.lower(), 0.5)
    return 0.5


def _parse_dia_id(dia_id: str) -> Optional[Tuple[int, int]]:
    match = re.match(r"^D(\d+):(\d+)$", dia_id.strip())
    if match:
        return int(match.group(1)), int(match.group(2))
    return None


def _convert_event_to_entry(event: Dict[str, Any], tenant_id: str) -> Tuple[Dict[str, Any], str]:
    """将 Step 1 的 Event 转换为 Memory API 格式的 entry，返回 (entry, event_uuid)."""
    logical_id = event.get("id", "")
    event_uuid = _generate_uuid("locomo.events", logical_id)
    
    entry = {
        "kind": "episodic",
        "modality": "text",
        "contents": [event.get("text", "")],
        "id": event_uuid,
        "tenant_id": tenant_id,
        "metadata": {
            "memory_domain": "dialog",
            "source": "locomo_text_pipeline",
            "event_id": logical_id,  # 保留原始 logical ID
            "timestamp_iso": event.get("timestamp_iso"),
            "timeslice": event.get("timeslice"),
            "speaker": event.get("metadata", {}).get("speaker"),
            "session": event.get("metadata", {}).get("session"),
            "turn": event.get("metadata", {}).get("turn"),
            "sample_id": event.get("metadata", {}).get("sample_id"),
            "dia_id": event.get("metadata", {}).get("dia_id"),
            "user_id": event.get("user_id"),
        },
    }
    return entry, event_uuid


def _convert_timeslice_to_entry(ts: Dict[str, Any], tenant_id: str) -> Tuple[Dict[str, Any], str]:
    """将 Step 1 的 TimeSlice 转换为 Memory API 格式的 entry，返回 (entry, ts_uuid)."""
    logical_id = ts.get("id", "")
    ts_uuid = _generate_uuid("locomo.timeslices", logical_id)
    
    entry = {
        "kind": "semantic",
        "modality": "text",
        "contents": [ts.get("label", f"Session {logical_id}")],
        "id": ts_uuid,
        "tenant_id": tenant_id,
        "metadata": {
            "memory_domain": "dialog",
            "source": "locomo_text_pipeline",
            "node_type": "timeslice",
            "timeslice_id": logical_id,  # 保留原始 logical ID
            "start_iso": ts.get("start_iso"),
            "end_iso": ts.get("end_iso"),
            "user_id": ts.get("user_id"),
        },
    }
    return entry, ts_uuid


def _convert_fact_to_entry(
    fact: Dict[str, Any],
    fact_idx: int,
    tenant_id: str,
    user_prefix: str,
) -> Tuple[Dict[str, Any], str]:
    """将 Step 2 的 Fact 转换为 Memory API 格式的 entry，返回 (entry, fact_uuid)."""
    sample_id = str(fact.get("source_sample_id") or fact.get("sample_id") or "").strip()
    user_id = f"{user_prefix}{sample_id}" if sample_id else None
    
    logical_id = f"fact:{sample_id}:{fact_idx}"
    fact_uuid = _generate_uuid("locomo.facts", logical_id)
    
    importance = _normalize_importance(fact.get("importance"))
    
    entry = {
        "kind": "semantic",
        "modality": "text",
        "contents": [fact.get("statement", "")],
        "id": fact_uuid,
        "tenant_id": tenant_id,
        "metadata": {
            "memory_domain": "dialog",
            "source": "locomo_text_pipeline",
            "fact_type": fact.get("type") or fact.get("fact_type") or "fact",
            "scope": fact.get("scope") or "permanent",
            "status": fact.get("status") or "n/a",
            "importance": importance,
            "source_sample_id": sample_id,
            "source_turn_ids": fact.get("source_turn_ids") or [],
            "rationale": fact.get("rationale"),
            "user_id": user_id,
            # V3 新增字段：保留 speaker, mentions, temporal_grounding
            "speaker": fact.get("speaker"),
            "mentions": fact.get("mentions") or [],
            "temporal_grounding": fact.get("temporal_grounding") or [],
        },
    }
    return entry, fact_uuid


def main() -> int:
    parser = argparse.ArgumentParser(
        description="[Step 3] Build complete graph: merge all nodes + generate all edges."
    )
    parser.add_argument(
        "--events",
        type=str,
        required=True,
        help="Path to events.jsonl (from Step 1)",
    )
    parser.add_argument(
        "--facts",
        type=str,
        required=True,
        help="Path to facts.jsonl (from Step 2)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        required=True,
        help="Output directory for all_entries.jsonl / all_links.jsonl",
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

    events_path = Path(args.events)
    facts_path = Path(args.facts)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    events_raw = _load_jsonl(events_path)
    facts_raw = _load_jsonl(facts_path)

    print(f"📥 Loaded {len(events_raw)} events/timeslices, {len(facts_raw)} facts")

    # 分离 Event 和 TimeSlice
    events = [e for e in events_raw if e.get("kind") == "event"]
    timeslices = [e for e in events_raw if e.get("kind") == "timeslice"]
    print(f"   - Events: {len(events)}, TimeSlices: {len(timeslices)}")

    # 构建索引
    event_index: Dict[Tuple[str, str], str] = {}  # (sample_id, dia_id) -> event_id
    for e in events:
        meta = e.get("metadata") or {}
        sample_id = str(meta.get("sample_id") or "").strip()
        dia_id = str(meta.get("dia_id") or "").strip()
        if sample_id and dia_id:
            event_index[(sample_id, dia_id)] = str(e.get("id"))

    ts_index: Dict[Tuple[str, int], str] = {}  # (sample_id, session_num) -> ts_id
    ts_pattern = re.compile(r"^(.+)_session_(\d+)_ts$")
    for ts in timeslices:
        ts_id = str(ts.get("id") or "")
        match = ts_pattern.match(ts_id)
        if match:
            ts_index[(match.group(1), int(match.group(2)))] = ts_id

    print(f"   - Event index: {len(event_index)}, TimeSlice index: {len(ts_index)}")

    # 输出文件
    entries_path = out_dir / "all_entries.jsonl"
    links_path = out_dir / "all_links.jsonl"

    # 统计
    stats = {
        "events": 0,
        "timeslices": 0,
        "facts": 0,
        "derived_from": 0,
        "belongs_to": 0,
        "contains": 0,
    }

    # 构建 logical ID → UUID 映射
    ts_uuid_map: Dict[str, str] = {}  # ts_logical_id → ts_uuid
    event_uuid_map: Dict[str, str] = {}  # event_logical_id → event_uuid

    with entries_path.open("w", encoding="utf-8") as fe, \
         links_path.open("w", encoding="utf-8") as fl:

        # 1. 写入 TimeSlice entries
        for ts in timeslices:
            entry, ts_uuid = _convert_timeslice_to_entry(ts, args.tenant)
            ts_logical_id = ts.get("id", "")
            ts_uuid_map[ts_logical_id] = ts_uuid
            fe.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stats["timeslices"] += 1

        # 2. 写入 Event entries + BELONGS_TO edges
        for event in events:
            entry, event_uuid = _convert_event_to_entry(event, args.tenant)
            event_logical_id = event.get("id", "")
            event_uuid_map[event_logical_id] = event_uuid
            fe.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stats["events"] += 1

            # OCCURS_AT: Event → TimeSlice (使用 UUID)
            # 原 BELONGS_TO 映射到服务端支持的 OCCURS_AT
            ts_logical_id = event.get("timeslice")
            if ts_logical_id and ts_logical_id in ts_uuid_map:
                link = {
                    "src_id": event_uuid,
                    "dst_id": ts_uuid_map[ts_logical_id],
                    "rel_type": "OCCURS_AT",
                    "weight": 1.0,
                }
                fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                stats["belongs_to"] += 1

        # 3. 写入 Fact entries + DERIVED_FROM + CONTAINS edges
        for i, fact in enumerate(facts_raw):
            op = str(fact.get("op", "ADD")).upper()
            if op in ("KEEP", "DELETE"):
                continue

            statement = (fact.get("statement") or "").strip()
            if not statement:
                continue

            entry, fact_uuid = _convert_fact_to_entry(fact, i, args.tenant, args.user_prefix)
            fe.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stats["facts"] += 1

            sample_id = entry["metadata"]["source_sample_id"]
            turn_ids = entry["metadata"]["source_turn_ids"]

            # REFERENCES: Fact → Event(s) (使用 UUID)
            # 原 DERIVED_FROM 映射到服务端支持的 REFERENCES
            sessions_for_fact: Set[int] = set()
            for turn_id in turn_ids:
                parsed = _parse_dia_id(str(turn_id))
                if not parsed:
                    continue
                session_num, _ = parsed
                sessions_for_fact.add(session_num)

                event_logical_id = event_index.get((sample_id, turn_id))
                if event_logical_id and event_logical_id in event_uuid_map:
                    link = {
                        "src_id": fact_uuid,
                        "dst_id": event_uuid_map[event_logical_id],
                        "rel_type": "REFERENCES",
                        "weight": 1.0,
                    }
                    fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                    stats["derived_from"] += 1

            # PART_OF: Fact → TimeSlice (使用 UUID)
            # 原 CONTAINS (TimeSlice→Fact) 反转为 PART_OF (Fact→TimeSlice)
            for session_num in sessions_for_fact:
                ts_logical_id = ts_index.get((sample_id, session_num))
                if ts_logical_id and ts_logical_id in ts_uuid_map:
                    link = {
                        "src_id": fact_uuid,
                        "dst_id": ts_uuid_map[ts_logical_id],
                        "rel_type": "PART_OF",
                        "weight": 1.0,
                    }
                    fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                    stats["contains"] += 1

    # 输出统计
    print(f"\n✅ Output: {entries_path}")
    print(f"   - TimeSlices: {stats['timeslices']}")
    print(f"   - Events: {stats['events']}")
    print(f"   - Facts: {stats['facts']}")
    print(f"   - Total entries: {stats['timeslices'] + stats['events'] + stats['facts']}")

    print(f"\n✅ Output: {links_path}")
    print(f"   - BELONGS_TO (Event→TimeSlice): {stats['belongs_to']}")
    print(f"   - DERIVED_FROM (Fact→Event): {stats['derived_from']}")
    print(f"   - CONTAINS (TimeSlice→Fact): {stats['contains']}")
    print(f"   - Total links: {stats['belongs_to'] + stats['derived_from'] + stats['contains']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
