#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""
[Step 1: 转换 Event/TimeSlice] 原始对话 → Event + TimeSlice 节点

**职责**:
- 将 LoCoMo 原始对话数据转换为结构化的 Event 和 TimeSlice 节点
- 生成评测用的 QA 查询数据集

**设计原则**:
1. ID 一致性: events 和 queries 使用完全相同的 ID 格式
2. 可追溯性: ID 格式为 `{sample_id}_{dia_id}`，如 `conv-26_D1_3`
3. 图谱友好: 每个 event 包含 prev_event、timeslice、participants 字段
4. 目录标准化: 默认输出为 `<output_root>/<sample_id>/events.jsonl|queries.jsonl`

**输入**: locomo10.json (原始 LoCoMo 数据)
**输出**:
  - `<output_root>/<sample_id>/events.jsonl`
  - `<output_root>/<sample_id>/queries.jsonl`

**用法**:
    python scripts/step1_convert_events.py \\
        --input data/raw/locomo10.json \\
        --output-dir data/step1_events

    python scripts/step1_convert_events.py \\
        --input data/raw/locomo10.json \\
        --output-dir data/step1_events \\
        --sample-filter conv-26
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


def parse_datetime(dt_str: str) -> tuple[float, str]:
    """解析 LoCoMo 的日期时间格式，返回 (unix_timestamp, iso_string)"""
    # 格式: "1:56 pm on 8 May, 2023"
    try:
        # 尝试解析
        match = re.match(r'(\d+):(\d+)\s*(am|pm)\s+on\s+(\d+)\s+(\w+),?\s*(\d{4})', dt_str, re.I)
        if match:
            hour, minute, ampm, day, month_name, year = match.groups()
            hour = int(hour)
            if ampm.lower() == 'pm' and hour != 12:
                hour += 12
            elif ampm.lower() == 'am' and hour == 12:
                hour = 0
            
            months = {'january': 1, 'february': 2, 'march': 3, 'april': 4, 
                      'may': 5, 'june': 6, 'july': 7, 'august': 8,
                      'september': 9, 'october': 10, 'november': 11, 'december': 12}
            month = months.get(month_name.lower(), 1)
            
            dt = datetime(int(year), month, int(day), hour, int(minute))
            return dt.timestamp(), dt.isoformat()
    except Exception:
        pass
    
    # 默认时间
    default_dt = datetime(2023, 5, 1, 12, 0)
    return default_dt.timestamp(), default_dt.isoformat()


def normalize_dia_id(dia_id: str) -> str:
    """标准化 dia_id 格式: D1:3 -> D1_3"""
    return dia_id.replace(':', '_')


def make_event_id(sample_id: str, dia_id: str) -> str:
    """生成统一的 event ID: conv-0_D1_3"""
    return f"{sample_id}_{normalize_dia_id(dia_id)}"


def make_timeslice_id(sample_id: str, session_num: int) -> str:
    """生成 timeslice ID: conv-0_session_1_ts"""
    return f"{sample_id}_session_{session_num}_ts"


def convert_sample(sample: dict, tenant_id: str, user_id_prefix: str) -> tuple[list[dict], list[dict]]:
    """转换单个样本，返回 (events, queries)。

    注意：为了支持全量导入 + 按 sample_id 隔离检索，
    本模块默认将 user_id 设为 `{user_id_prefix}_{sample_id}`；
    若传入的 `user_id_prefix` 已经以 `_{sample_id}` 结尾，则视为完整 user_id 并保持原样。
    """
    events = []
    queries = []
    
    sample_id = sample.get('sample_id', 'conv-0')
    base_user = (user_id_prefix or "locomo_user").rstrip("_")
    if base_user.endswith(f"_{sample_id}"):
        user_id = base_user
    else:
        user_id = f"{base_user}_{sample_id}"
    conv = sample.get('conversation', {})
    qa_list = sample.get('qa', [])
    
    speaker_a = conv.get('speaker_a', 'Speaker_A')
    speaker_b = conv.get('speaker_b', 'Speaker_B')
    
    # 收集所有 session
    sessions = {}
    for key in conv.keys():
        if key.startswith('session_') and not key.endswith('_date_time'):
            match = re.match(r'session_(\d+)', key)
            if match:
                session_num = int(match.group(1))
                sessions[session_num] = {
                    'turns': conv[key],
                    'datetime': conv.get(f'{key}_date_time', ''),
                }
    
    # 按 session 顺序处理
    prev_event_id = None
    
    for session_num in sorted(sessions.keys()):
        session_data = sessions[session_num]
        turns = session_data['turns']
        dt_str = session_data['datetime']
        
        base_ts, base_iso = parse_datetime(dt_str)
        timeslice_id = make_timeslice_id(sample_id, session_num)
        
        # 创建 TimeSlice 记录
        ts_record = {
            "kind": "timeslice",
            "id": timeslice_id,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "label": f"{sample_id} Session {session_num}",
            "start_at": base_ts,
            "end_at": base_ts + len(turns) * 60,  # 假设每轮 1 分钟
            "start_iso": base_iso,
        }
        events.append(ts_record)
        
        # 处理每个 turn
        for i, turn in enumerate(turns):
            dia_id = turn.get('dia_id', f'D{session_num}:{i+1}')
            event_id = make_event_id(sample_id, dia_id)
            
            speaker = turn.get('speaker', 'Unknown')
            text = turn.get('text', '')
            
            # 添加图片描述（如有）
            if turn.get('blip_caption'):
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
    
    # 转换 queries
    for qi, qa in enumerate(qa_list):
        question = qa.get('question', '')
        answer = qa.get('answer', '')
        evidence_refs = qa.get('evidence', [])
        category = qa.get('category', 1)
        
        # 转换 evidence 引用为统一的 event IDs
        evidence_ids = []
        for ref in evidence_refs:
            # 处理各种异常格式
            # 格式1: "D8:6; D9:17" (分号分隔)
            # 格式2: "D9:1 D4:4 D4:6" (空格分隔)
            # 格式3: "D:11:26" (格式错误)
            # 格式4: "D" (不完整)
            
            # 先按分号分割
            sub_refs = ref.replace(';', ' ').split()
            for sub_ref in sub_refs:
                sub_ref = sub_ref.strip()
                # 验证格式: D{num}:{num}
                match = re.match(r'^D(\d+):(\d+)$', sub_ref)
                if match:
                    event_id = make_event_id(sample_id, sub_ref)
                    evidence_ids.append(event_id)
        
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


def main():
    parser = argparse.ArgumentParser(description="[Step 1] Convert LoCoMo to Event/TimeSlice nodes")
    parser.add_argument("--input", type=str, 
                        default="data/raw/locomo10.json",
                        help="Input LoCoMo JSON file")
    parser.add_argument("--output-dir", type=str,
                        default="data/step1_events",
                        help="Output root directory. Default layout is <output-dir>/<sample_id>/...")
    parser.add_argument("--sample-filter", type=str, default=None,
                        help="Only process specific sample (e.g., conv-26)")
    parser.add_argument("--tenant", type=str, default="locomo_bench",
                        help="Tenant ID")
    parser.add_argument(
        "--user",
        type=str,
        default="locomo_user",
        help="User ID prefix. Actual user_id will be '{prefix}_{sample_id}'.",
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
    
    # 读取输入
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"❌ 输入文件不存在: {input_path}")
        return 1
    
    print(f"\n[1] 读取输入: {input_path}")
    with input_path.open() as f:
        data = json.load(f)
    print(f"    样本数: {len(data)}")
    
    # 转换
    print(f"\n[2] 转换数据")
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

    print(f"\n[3] 逐样本写入")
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

    print(f"\n[4] 汇总统计")
    print(f"    样本数: {len(selected_samples)}")
    print(f"    总事件数: {total_event_count}")
    print(f"    时间片数: {total_timeslice_count}")
    print(f"    有 prev_event: {total_prev_event_count}")
    print(f"    总查询数: {total_query_count}")

    # 显示样例
    print(f"\n[5] 样例输出")
    print(f"\n    Event 样例:")
    if first_event_sample:
        print(f"    {json.dumps(first_event_sample, indent=2, ensure_ascii=False)[:500]}...")
    
    print(f"\n    Query 样例:")
    if first_query_sample:
        print(f"    {json.dumps(first_query_sample, indent=2, ensure_ascii=False)}")
    
    print("\n" + "=" * 70)
    print("✅ 转换完成")
    print("=" * 70)
    
    return 0


if __name__ == "__main__":
    exit(main())
