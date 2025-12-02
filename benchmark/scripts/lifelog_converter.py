"""
将公开基准（LoCoMo/LongMemEval/BAMBOO/InfiniteBench 等）的原始格式
转换为统一的 LifeLog 事件 JSONL。

默认提供 LOCOMO 与通用文本列表的解析示例，其余数据源可按相同模板扩展。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List


def parse_locomo(record: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
    """将 LoCoMo 单条样本拆解为事件列表."""

    dialogue = record.get("dialogue") or record.get("history") or []
    events: List[Dict[str, Any]] = []
    for idx, turn in enumerate(dialogue):
        events.append(
            {
                "event_id": f"{record.get('id', 'locomo')}-{idx}",
                "timestamp": turn.get("timestamp") or turn.get("time") or record.get("timestamp"),
                "text": turn.get("text") or turn.get("content") or "",
                "participants": [turn.get("role", "user")],
                "relations": [],
                "states": {"source_task": task},
                "tenant_id": record.get("tenant_id", "benchmark"),
                "user_id": record.get("user_id", "locomo_user"),
            }
        )
    return events


def parse_generic(record: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
    """通用文本记录转事件：保留时间与文本."""

    return [
        {
            "event_id": record.get("id") or record.get("event_id") or "placeholder",
            "timestamp": record.get("timestamp"),
            "text": record.get("text") or record.get("content", ""),
            "participants": record.get("participants", []),
            "relations": record.get("relations", []),
            "states": {**record.get("states", {}), "source_task": task},
            "tenant_id": record.get("tenant_id", "benchmark"),
            "user_id": record.get("user_id", "user"),
        }
    ]


def parse_longmemeval(record: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
    """LongMemEval 样本：history/dialogue + queries，按对话轮拆分."""

    dialogue = record.get("dialogue") or record.get("history") or []
    events: List[Dict[str, Any]] = []
    for idx, turn in enumerate(dialogue):
        events.append(
            {
                "event_id": f"{record.get('id', 'longmemeval')}-{idx}",
                "timestamp": turn.get("timestamp") or turn.get("time"),
                "text": turn.get("text") or turn.get("content") or "",
                "participants": [turn.get("role", "user")],
                "relations": [],
                "states": {"source_task": task},
                "tenant_id": record.get("tenant_id", "benchmark"),
                "user_id": record.get("user_id", "longmemeval_user"),
            }
        )
    return events


def parse_source(record: Dict[str, Any], task: str, source: str) -> List[Dict[str, Any]]:
    if source == "locomo":
        return parse_locomo(record, task)
    if source == "longmemeval":
        return parse_longmemeval(record, task)
    return parse_generic(record, task)


def convert(source: Iterable[Dict[str, Any]], task: str, source_name: str) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for record in source:
        events.extend(parse_source(record, task, source=source_name))
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert raw benchmark data to LifeLog JSONL")
    parser.add_argument("--input", required=True, help="Path to raw dataset (json/jsonl)")
    parser.add_argument("--output", required=True, help="Path to output JSONL")
    parser.add_argument("--task", required=True, help="Task label, e.g., L2 or L5")
    parser.add_argument("--source", default="generic", help="Source dataset name (locomo/generic)")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    with input_path.open() as f:
        records = [json.loads(line) if line.strip() else {} for line in f]

    events = convert(records, task=args.task, source_name=args.source)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
