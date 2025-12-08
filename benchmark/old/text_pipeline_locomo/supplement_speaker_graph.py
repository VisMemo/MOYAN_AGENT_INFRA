#!/usr/bin/env python3
"""
[Step 4: 补充图谱结构] 构建 Speaker 节点与 STATED_BY 关系

**作用**:
- Fact 抽取器（Step 1）只关注“发生了什么事”，不关注“谁说了这句话”。
- 本脚本通过反查 source_turn_ids，找到对应的 Speaker。
- 创建 Speaker Entity 节点（如 "Caroline"）。
- 创建 STATED_BY 边（Fact -> Speaker），实现“事实归属”。
- 同时补充 metadata（provenance, time_origin）以满足生产环境 Schema 要求。

**输入**: facts_raw.jsonl, events_unified.jsonl
**输出**: speaker_entities.jsonl, stated_by_links.jsonl, fact_entries_v2.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _load_json(path: Path) -> Any:
    with path.open() as f:
        return json.load(f)


def _build_event_speaker_index(events: List[Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """构建 (sample_id, dia_id) -> speaker 的索引。"""
    index: Dict[Tuple[str, str], str] = {}
    for e in events:
        if e.get("kind") != "event":
            continue
        meta = e.get("metadata") or {}
        sample_id = str(meta.get("sample_id") or "").strip()
        dia_id = str(meta.get("dia_id") or "").strip()
        speaker = str(meta.get("speaker") or "").strip()
        if sample_id and dia_id and speaker:
            index[(sample_id, dia_id)] = speaker
    return index


def _build_sample_speakers(locomo_raw: List[Dict[str, Any]]) -> Dict[str, Tuple[str, str]]:
    """从 locomo 原始数据构建 sample_id -> (speaker_a, speaker_b) 映射。"""
    index: Dict[str, Tuple[str, str]] = {}
    for sample in locomo_raw:
        sample_id = sample.get("sample_id")
        conv = sample.get("conversation") or {}
        speaker_a = conv.get("speaker_a") or "Speaker_A"
        speaker_b = conv.get("speaker_b") or "Speaker_B"
        if sample_id:
            index[sample_id] = (speaker_a, speaker_b)
    return index


def _parse_dia_id(dia_id: str) -> Optional[Tuple[int, int]]:
    """解析 dia_id 格式，返回 (session_num, turn_num) 或 None。"""
    match = re.match(r"^D(\d+):(\d+)$", dia_id.strip())
    if match:
        return int(match.group(1)), int(match.group(2))
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Supplement Speaker Entity and STATED_BY edges.")
    parser.add_argument(
        "--facts-raw",
        type=str,
        default="benchmark/datasets/converted/text_fact_pipeline/v2_full_batch/facts_raw.jsonl",
        help="Path to facts_raw.jsonl",
    )
    parser.add_argument(
        "--fact-entries",
        type=str,
        default="benchmark/datasets/converted/text_fact_pipeline/v2_full_batch/fact_entries.jsonl",
        help="Path to existing fact_entries.jsonl",
    )
    parser.add_argument(
        "--events",
        type=str,
        default="benchmark/datasets/converted/unified/events_unified.jsonl",
        help="Path to events_unified.jsonl",
    )
    parser.add_argument(
        "--locomo-raw",
        type=str,
        default="benchmark/datasets/raw/locomo/dataset/locomo10.json",
        help="Path to locomo raw JSON",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="benchmark/datasets/converted/text_fact_pipeline/v2_full_batch",
        help="Output directory",
    )
    parser.add_argument(
        "--tenant",
        type=str,
        default="locomo_bench",
        help="Tenant ID",
    )
    parser.add_argument(
        "--model-version",
        type=str,
        default="google/gemini-2.5-flash-lite",
        help="Model version used for extraction",
    )
    args = parser.parse_args()

    # Load data
    facts_raw = _load_jsonl(Path(args.facts_raw))
    fact_entries = _load_jsonl(Path(args.fact_entries))
    events_raw = _load_jsonl(Path(args.events))
    locomo_raw = _load_json(Path(args.locomo_raw))

    print(f"📥 Loaded {len(facts_raw)} facts_raw, {len(fact_entries)} fact_entries")
    print(f"   {len(events_raw)} events, {len(locomo_raw)} locomo samples")

    # Build indices
    speaker_index = _build_event_speaker_index(events_raw)
    sample_speakers = _build_sample_speakers(locomo_raw)
    print(f"   Speaker index size={len(speaker_index)}, Sample speakers={len(sample_speakers)}")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ============================================
    # 1. Generate Speaker Entity nodes
    # ============================================
    entities_path = out_dir / "speaker_entities.jsonl"
    entities_count = 0
    entity_id_map: Dict[Tuple[str, str], str] = {}  # (sample_id, speaker_name) -> entity_id

    with entities_path.open("w", encoding="utf-8") as fe:
        for sample_id, (speaker_a, speaker_b) in sample_speakers.items():
            for role, speaker_name in [("speaker_a", speaker_a), ("speaker_b", speaker_b)]:
                entity_id = f"entity:{sample_id}:{role}"
                entity_id_map[(sample_id, speaker_name)] = entity_id

                entity = {
                    "kind": "semantic",
                    "modality": "text",
                    "contents": [f"{speaker_name} ({role} of {sample_id})"],
                    "id": entity_id,
                    "tenant_id": args.tenant,
                    "metadata": {
                        "memory_domain": "dialog",
                        "source": "locomo_text_pipeline",
                        "entity_type": "person",
                        "entity_role": role,
                        "entity_name": speaker_name,
                        "sample_id": sample_id,
                        "time_origin": "logical",
                        "provenance": {
                            "source": "locomo_raw",
                            "model_version": None,
                            "confidence": 1.0,
                        },
                    },
                }
                fe.write(json.dumps(entity, ensure_ascii=False) + "\n")
                entities_count += 1

    print(f"\n✅ Generated {entities_count} Speaker Entity nodes → {entities_path}")

    # ============================================
    # 2. Generate STATED_BY edges
    # ============================================
    stated_by_path = out_dir / "stated_by_links.jsonl"
    stated_by_count = 0
    unknown_speaker_count = 0

    with stated_by_path.open("w", encoding="utf-8") as fl:
        for i, rec in enumerate(facts_raw):
            op = str(rec.get("op", "ADD")).upper()
            if op in ("KEEP", "DELETE"):
                continue

            sample_id = str(rec.get("source_sample_id") or rec.get("sample_id") or "").strip()
            if not sample_id:
                continue

            fact_id = f"fact:{sample_id}:{i}"
            turn_ids = rec.get("source_turn_ids") or []

            # Collect all speakers for this fact
            speakers_found: Set[str] = set()
            for tid in turn_ids:
                tid_str = str(tid).strip()
                speaker = speaker_index.get((sample_id, tid_str))
                if speaker:
                    speakers_found.add(speaker)

            if not speakers_found:
                unknown_speaker_count += 1
                # Create link to UnknownSpeaker
                link = {
                    "src_id": fact_id,
                    "dst_id": f"entity:{sample_id}:unknown",
                    "rel_type": "STATED_BY",
                    "weight": 0.5,
                    "metadata": {
                        "provenance": {
                            "source": "rule_mapping",
                            "confidence": 0.0,
                            "note": "speaker_not_found",
                        },
                    },
                }
                fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                stated_by_count += 1
                continue

            # Create STATED_BY edge for each speaker
            for speaker_name in speakers_found:
                entity_id = entity_id_map.get((sample_id, speaker_name))
                if not entity_id:
                    # Speaker name doesn't match speaker_a or speaker_b exactly
                    # Try to find the closest match
                    speakers_tuple = sample_speakers.get(sample_id, ("", ""))
                    if speaker_name == speakers_tuple[0]:
                        entity_id = f"entity:{sample_id}:speaker_a"
                    elif speaker_name == speakers_tuple[1]:
                        entity_id = f"entity:{sample_id}:speaker_b"
                    else:
                        # Unknown speaker for this sample
                        entity_id = f"entity:{sample_id}:unknown"

                link = {
                    "src_id": fact_id,
                    "dst_id": entity_id,
                    "rel_type": "STATED_BY",
                    "weight": 1.0,
                    "metadata": {
                        "provenance": {
                            "source": "rule_mapping",
                            "confidence": 1.0,
                        },
                    },
                }
                fl.write(json.dumps(link, ensure_ascii=False) + "\n")
                stated_by_count += 1

    print(f"✅ Generated {stated_by_count} STATED_BY edges → {stated_by_path}")
    if unknown_speaker_count > 0:
        print(f"   ⚠️  {unknown_speaker_count} facts with unknown speaker")

    # ============================================
    # 3. Supplement provenance/time_origin to fact_entries
    # ============================================
    entries_v2_path = out_dir / "fact_entries_v2.jsonl"
    entries_v2_count = 0

    with entries_v2_path.open("w", encoding="utf-8") as fe:
        for entry in fact_entries:
            meta = entry.get("metadata") or {}

            # Add time_origin
            if "time_origin" not in meta:
                meta["time_origin"] = "logical"

            # Add provenance
            if "provenance" not in meta:
                meta["provenance"] = {
                    "source": "llm_extraction",
                    "model_version": args.model_version,
                    "prompt_version": "v2_full_batch",
                    "confidence": 0.9,
                }

            # Add importance based on fact_type
            if "importance" not in meta:
                fact_type = meta.get("fact_type", "fact")
                importance_map = {
                    "fact": "medium",
                    "preference": "high",
                    "task": "high",
                    "rule": "high",
                }
                meta["importance"] = importance_map.get(fact_type, "medium")

            entry["metadata"] = meta
            fe.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_v2_count += 1

    print(f"✅ Supplemented {entries_v2_count} fact entries → {entries_v2_path}")

    # ============================================
    # Summary
    # ============================================
    print("\n" + "=" * 60)
    print("📊 Summary")
    print("=" * 60)
    print(f"  Speaker Entities: {entities_count}")
    print(f"  STATED_BY edges:  {stated_by_count}")
    print(f"  Fact entries v2:  {entries_v2_count}")
    print()
    print("📁 Output files:")
    print(f"  - {entities_path}")
    print(f"  - {stated_by_path}")
    print(f"  - {entries_v2_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
