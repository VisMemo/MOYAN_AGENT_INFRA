#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""
[Step 1] LoCoMo 原始数据标准化

职责：
- 将原始 `locomo10.json` 转成当前 benchmark 使用的标准事件格式
- 为每个 sample 输出独立目录：
  - `<output_root>/<sample_id>/events.jsonl`
  - `<output_root>/<sample_id>/queries.jsonl`

默认输入：
- `benchmark/data/locomo/raw/locomo10.json`

默认输出：
- `benchmark/suites/locomo/data`
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


def parse_datetime(dt_str: str) -> tuple[float, str]:
    """解析 LoCoMo 日期时间格式，返回 (unix_ts, iso_string)。"""
    try:
        match = re.match(r"(\d+):(\d+)\s*(am|pm)\s+on\s+(\d+)\s+(\w+),?\s*(\d{4})", dt_str, re.I)
        if match:
            hour, minute, ampm, day, month_name, year = match.groups()
            hour = int(hour)
            if ampm.lower() == "pm" and hour != 12:
                hour += 12
            elif ampm.lower() == "am" and hour == 12:
                hour = 0

            months = {
                "january": 1,
                "february": 2,
                "march": 3,
                "april": 4,
                "may": 5,
                "june": 6,
                "july": 7,
                "august": 8,
                "september": 9,
                "october": 10,
                "november": 11,
                "december": 12,
            }
            month = months.get(month_name.lower(), 1)
            dt = datetime(int(year), month, int(day), hour, int(minute))
            return dt.timestamp(), dt.isoformat()
    except Exception:
        pass

    default_dt = datetime(2023, 5, 1, 12, 0)
    return default_dt.timestamp(), default_dt.isoformat()


def normalize_dia_id(dia_id: str) -> str:
    return dia_id.replace(":", "_")


def make_event_id(sample_id: str, dia_id: str) -> str:
    return f"{sample_id}_{normalize_dia_id(dia_id)}"


def make_timeslice_id(sample_id: str, session_num: int) -> str:
    return f"{sample_id}_session_{session_num}_ts"


def convert_sample(sample: dict, tenant_id: str, user_id_prefix: str) -> tuple[list[dict], list[dict]]:
    events = []
    queries = []

    sample_id = sample.get("sample_id", "conv-0")
    base_user = (user_id_prefix or "locomo_user").rstrip("_")
    if base_user.endswith(f"_{sample_id}"):
        user_id = base_user
    else:
        user_id = f"{base_user}_{sample_id}"

    conv = sample.get("conversation", {})
    qa_list = sample.get("qa", [])

    sessions = {}
    for key in conv.keys():
        if key.startswith("session_") and not key.endswith("_date_time"):
            match = re.match(r"session_(\d+)", key)
            if match:
                session_num = int(match.group(1))
                sessions[session_num] = {
                    "turns": conv[key],
                    "datetime": conv.get(f"{key}_date_time", ""),
                }

    prev_event_id = None
    for session_num in sorted(sessions.keys()):
        session_data = sessions[session_num]
        turns = session_data["turns"]
        dt_str = session_data["datetime"]

        base_ts, base_iso = parse_datetime(dt_str)
        timeslice_id = make_timeslice_id(sample_id, session_num)

        ts_record = {
            "kind": "timeslice",
            "id": timeslice_id,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "label": f"{sample_id} Session {session_num}",
            "start_at": base_ts,
            "end_at": base_ts + len(turns) * 60,
            "start_iso": base_iso,
        }
        events.append(ts_record)

        for i, turn in enumerate(turns):
            dia_id = turn.get("dia_id", f"D{session_num}:{i + 1}")
            event_id = make_event_id(sample_id, dia_id)

            speaker = turn.get("speaker", "Unknown")
            text = turn.get("text", "")
            if turn.get("blip_caption"):
                text = f"{text} [Image: {turn['blip_caption']}]"

            event = {
                "kind": "event",
                "id": event_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
                "text": text,
                "timestamp": base_ts + i * 60,
                "timestamp_iso": datetime.fromtimestamp(base_ts + i * 60).isoformat(),
                "timeslice": timeslice_id,
                "prev_event": prev_event_id,
                "participants": [speaker],
                "metadata": {
                    "dia_id": dia_id,
                    "session": session_num,
                    "turn": i + 1,
                    "speaker": speaker,
                    "sample_id": sample_id,
                },
            }
            events.append(event)
            prev_event_id = event_id

    for qi, qa in enumerate(qa_list):
        question = qa.get("question", "")
        answer = qa.get("answer", "")
        evidence_refs = qa.get("evidence", [])
        category = qa.get("category", 1)

        evidence_ids = []
        for ref in evidence_refs:
            sub_refs = ref.replace(";", " ").split()
            for sub_ref in sub_refs:
                sub_ref = sub_ref.strip()
                match = re.match(r"^D(\d+):(\d+)$", sub_ref)
                if match:
                    evidence_ids.append(make_event_id(sample_id, sub_ref))

        query = {
            "query_id": f"{sample_id}_q{qi}",
            "text": question,
            "ground_truth": answer,
            "evidence_ids": evidence_ids,
            "task": f"L{category}",
            "temporal_hint": None,
            "source": "locomo",
            "metadata": {
                "category": category,
                "raw_evidence": evidence_refs,
                "sample_id": sample_id,
            },
        }
        queries.append(query)

    return events, queries


def _sample_output_dir(root: Path, sample_id: str, flat_output: bool) -> Path:
    if flat_output:
        return root
    if root.name == sample_id:
        return root
    return root / sample_id


def _validate_sample(events: list[dict], queries: list[dict]) -> list[tuple[str, str]]:
    event_ids = {e["id"] for e in events if e.get("kind") == "event"}
    missing_evidence: list[tuple[str, str]] = []
    for q in queries:
        for eid in q.get("evidence_ids", []):
            if eid not in event_ids:
                missing_evidence.append((q["query_id"], eid))
    return missing_evidence


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="[Step 1] Convert LoCoMo to standardized events/queries")
    parser.add_argument(
        "--input",
        type=str,
        default="benchmark/data/locomo/raw/locomo10.json",
        help="Input raw LoCoMo JSON file",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="benchmark/suites/locomo/data",
        help="Output root directory. Layout: <output-dir>/<sample_id>/events.jsonl|queries.jsonl",
    )
    parser.add_argument("--sample-filter", type=str, default=None, help="Only process one sample, e.g. conv-26")
    parser.add_argument("--tenant", type=str, default="locomo_bench", help="Tenant ID")
    parser.add_argument(
        "--user",
        type=str,
        default="locomo_user",
        help="User ID prefix. Actual user_id becomes '{prefix}_{sample_id}'.",
    )
    parser.add_argument(
        "--flat-output",
        action="store_true",
        help="Legacy mode: write all selected samples into a single output directory.",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("LoCoMo 数据统一转换")
    print("=" * 70)

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"❌ 输入文件不存在: {input_path}")
        return 1

    print(f"\n[1] 读取输入: {input_path}")
    with input_path.open(encoding="utf-8") as f:
        data = json.load(f)
    print(f"    样本数: {len(data)}")

    print("\n[2] 转换数据")
    sample_filter = args.sample_filter
    if sample_filter:
        print(f"    过滤: 只处理 {sample_filter}")

    selected_samples = []
    for sample in data:
        sample_id = sample.get("sample_id", "")
        if sample_filter and sample_id != sample_filter:
            continue
        selected_samples.append(sample)

    if not selected_samples:
        print("    ❌ 没有匹配到任何样本")
        return 1

    output_root = Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    total_event_count = 0
    total_timeslice_count = 0
    total_prev_event_count = 0
    total_query_count = 0
    first_event_sample: dict[str, Any] | None = None
    first_query_sample: dict[str, Any] | None = None

    print("\n[3] 逐样本写入")
    for sample in selected_samples:
        sample_id = sample.get("sample_id", "conv-0")
        events, queries = convert_sample(sample, args.tenant, args.user)
        missing_evidence = _validate_sample(events, queries)

        sample_dir = _sample_output_dir(output_root, sample_id, bool(args.flat_output))
        sample_dir.mkdir(parents=True, exist_ok=True)
        events_path = sample_dir / "events.jsonl"
        queries_path = sample_dir / "queries.jsonl"

        _write_jsonl(events_path, events)
        _write_jsonl(queries_path, queries)

        event_count = sum(1 for e in events if e.get("kind") == "event")
        ts_count = sum(1 for e in events if e.get("kind") == "timeslice")
        prev_event_count = sum(1 for e in events if e.get("prev_event"))

        total_event_count += event_count
        total_timeslice_count += ts_count
        total_prev_event_count += prev_event_count
        total_query_count += len(queries)

        if first_event_sample is None:
            first_event_sample = next((e for e in events if e.get("kind") == "event"), None)
        if first_query_sample is None and queries:
            first_query_sample = queries[0]

        print(f"    {sample_id}: {event_count} events, {ts_count} timeslices, {len(queries)} queries")
        print(f"      events  -> {events_path}")
        print(f"      queries -> {queries_path}")
        if missing_evidence:
            print(f"      ⚠️ missing evidence refs: {len(missing_evidence)}")
            for qid, eid in missing_evidence[:5]:
                print(f"         {qid} -> {eid}")
        else:
            print("      ✅ evidence_ids 全部可映射")

    print("\n[4] 汇总统计")
    print(f"    样本数: {len(selected_samples)}")
    print(f"    总事件数: {total_event_count}")
    print(f"    时间片数: {total_timeslice_count}")
    print(f"    有 prev_event: {total_prev_event_count}")
    print(f"    总查询数: {total_query_count}")

    print("\n[5] 样例输出")
    print("\n    Event 样例:")
    if first_event_sample:
        print(f"    {json.dumps(first_event_sample, indent=2, ensure_ascii=False)[:500]}...")

    print("\n    Query 样例:")
    if first_query_sample:
        print(f"    {json.dumps(first_query_sample, indent=2, ensure_ascii=False)}")

    print("\n" + "=" * 70)
    print("✅ 转换完成")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
