"""
占位转换脚本：将公开基准（LoCoMo/LongMemEval/BAMBOO/InfiniteBench 等）的原始格式
转换为统一的 LifeLog 事件 JSONL。当前仅提供接口与示例结构，需要按数据源补充解析逻辑。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List


def parse_source(record: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
    """
    将单条原始记录解析为一个或多个标准化事件。

    TODO:
    - 为不同数据源实现分支（locomo/longmemeval/...）
    - 解析相对时间并归一化到物理时间轴
    - 为人物/实体做别名归并
    """
    _ = task
    return [
        {
            "event_id": record.get("id", "placeholder"),
            "timestamp": record.get("timestamp"),
            "text": record.get("text"),
            "participants": [],
            "relations": [],
            "states": {},
            "tenant_id": "benchmark",
            "user_id": "user",
        }
    ]


def convert(source: Iterable[Dict[str, Any]], task: str) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for record in source:
        events.extend(parse_source(record, task))
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert raw benchmark data to LifeLog JSONL")
    parser.add_argument("--input", required=True, help="Path to raw dataset (json/jsonl)")
    parser.add_argument("--output", required=True, help="Path to output JSONL")
    parser.add_argument("--task", required=True, help="Task label, e.g., L2 or L5")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    with input_path.open() as f:
        records = [json.loads(line) if line.strip() else {} for line in f]

    events = convert(records, task=args.task)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
