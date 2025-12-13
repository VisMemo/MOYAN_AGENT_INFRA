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

**输入**: locomo10.json (原始 LoCoMo 数据)
**输出**:
  - events.jsonl (Event + TimeSlice 节点)
  - queries.jsonl (QA 评测数据集)

**用法**:
    python scripts/step1_convert_events.py \\
        --input data/raw/locomo10.json \\
        --output-dir data/step1_events/conv26 \\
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


def main():
    parser = argparse.ArgumentParser(description="[Step 1] Convert LoCoMo to Event/TimeSlice nodes")
    parser.add_argument("--input", type=str, 
                        default="data/raw/locomo10.json",
                        help="Input LoCoMo JSON file")
    parser.add_argument("--output-dir", type=str,
                        default="data/step1_events/conv26",
                        help="Output directory")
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
    all_events = []
    all_queries = []
    
    # 过滤 sample (如果指定)
    sample_filter = args.sample_filter
    if sample_filter:
        print(f"    过滤: 只处理 {sample_filter}")
    
    for sample in data:
        sample_id = sample.get("sample_id", "")
        if sample_filter and sample_id != sample_filter:
            continue
        events, queries = convert_sample(sample, args.tenant, args.user)
        all_events.extend(events)
        all_queries.extend(queries)
        print(f"    {sample.get('sample_id', '?')}: {len(events)} events, {len(queries)} queries")
    
    # 统计
    event_count = sum(1 for e in all_events if e.get('kind') == 'event')
    ts_count = sum(1 for e in all_events if e.get('kind') == 'timeslice')
    prev_event_count = sum(1 for e in all_events if e.get('prev_event'))
    
    print(f"\n[3] 统计")
    print(f"    总事件数: {event_count}")
    print(f"    时间片数: {ts_count}")
    print(f"    有 prev_event: {prev_event_count}")
    print(f"    总查询数: {len(all_queries)}")
    
    # 验证 ID 一致性
    print(f"\n[4] 验证 ID 一致性")
    event_ids = {e['id'] for e in all_events if e.get('kind') == 'event'}
    missing_evidence = []
    for q in all_queries:
        for eid in q.get('evidence_ids', []):
            if eid not in event_ids:
                missing_evidence.append((q['query_id'], eid))
    
    if missing_evidence:
        print(f"    ⚠️ 发现 {len(missing_evidence)} 个无法匹配的 evidence_ids:")
        for qid, eid in missing_evidence[:5]:
            print(f"       {qid} -> {eid}")
    else:
        print(f"    ✅ 所有 evidence_ids 都能匹配到 events")
    
    # 写入输出
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    events_path = output_dir / "events.jsonl"
    queries_path = output_dir / "queries.jsonl"
    
    print(f"\n[5] 写入输出")
    with events_path.open('w') as f:
        for e in all_events:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    print(f"    ✅ {events_path}")
    
    with queries_path.open('w') as f:
        for q in all_queries:
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print(f"    ✅ {queries_path}")
    
    # 显示样例
    print(f"\n[6] 样例输出")
    print(f"\n    Event 样例:")
    sample_event = next((e for e in all_events if e.get('kind') == 'event'), None)
    if sample_event:
        print(f"    {json.dumps(sample_event, indent=2, ensure_ascii=False)[:500]}...")
    
    print(f"\n    Query 样例:")
    if all_queries:
        print(f"    {json.dumps(all_queries[0], indent=2, ensure_ascii=False)}")
    
    print("\n" + "=" * 70)
    print("✅ 转换完成")
    print("=" * 70)
    
    return 0


if __name__ == "__main__":
    exit(main())
