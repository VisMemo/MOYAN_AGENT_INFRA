"""
将公开基准（LoCoMo/LongMemEval/BAMBOO/InfiniteBench 以及内部 LifeLog）
转换为统一的事件/查询 JSONL Schema：

事件（events.jsonl）
----------------------------------
{
  "event_id": str,            # 唯一 ID（保持原始 ID 或自动生成）
  "timestamp": str|int|null,  # 时间戳或可解析时间字符串
  "text": str,                # 描述/原文
  "participants": [str],
  "relations": [str],
  "states": object,           # 结构化状态或空对象
  "tenant_id": "benchmark",
  "user_id": "user",
  "source": "locomo|longmemeval|bamboo|infinitebench|lifelog",
  "metadata": {...}           # 保留未使用字段
}

查询（queries.jsonl）
----------------------------------
{
  "id": str,
  "text": str,               # 问题文本
  "task": "L1"-"L5",
  "metadata": {
    "ground_truth": str|[str]|null,
    "temporal": str|null,    # 时间约束
    "source": str,           # 数据集来源
    ...                       # 其他原始字段
  }
}
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence


@dataclass
class ConversionResult:
    events: List[Dict[str, Any]]
    queries: List[Dict[str, Any]]


def _load_records(path: Path) -> List[Dict[str, Any]]:
    if not path:
        return []
    if path.suffix.lower() in {".jsonl", ".ndjson"}:
        with path.open() as f:
            return [json.loads(line) for line in f if line.strip()]
    with path.open() as f:
        data = json.load(f)
    if isinstance(data, dict):
        return list(data.get("data", [])) or [data]
    if isinstance(data, list):
        return data
    raise ValueError(f"Unsupported JSON structure in {path}")


def _first_non_empty(record: Dict[str, Any], keys: Sequence[str], default: str = "") -> str:
    for key in keys:
        value = record.get(key)
        if value:
            return str(value)
    return default


def _base_event(record: Dict[str, Any], source: str) -> Dict[str, Any]:
    event_id = _first_non_empty(
        record,
        ["event_id", "id", "uid", "index", "turn_id", "doc_id"],
        default=str(hash(json.dumps(record, ensure_ascii=False)))
    )
    timestamp = record.get("timestamp") or record.get("time") or record.get("datetime")
    if timestamp is None:
        timestamp = record.get("order") or record.get("turn_id")

    participants: List[str] = []
    for key in ("participants", "speakers", "actors"):
        if isinstance(record.get(key), list):
            participants.extend([str(p) for p in record[key]])
    if "speaker" in record and record["speaker"]:
        participants.append(str(record["speaker"]))

    text = _first_non_empty(
        record,
        ["text", "content", "sentence", "utterance", "summary", "description"],
        default=json.dumps(record, ensure_ascii=False),
    )

    relations = record.get("relations") or record.get("relation") or []
    states = record.get("states") or record.get("state") or {}
    metadata_candidates = {k: v for k, v in record.items() if k not in {
        "event_id", "id", "uid", "index", "turn_id", "doc_id", "timestamp", "time",
        "datetime", "order", "text", "content", "sentence", "utterance", "summary",
        "description", "participants", "speakers", "actors", "speaker", "relations",
        "relation", "states", "state",
    }}

    return {
        "event_id": event_id,
        "timestamp": timestamp,
        "text": text,
        "participants": participants,
        "relations": relations if isinstance(relations, list) else [relations],
        "states": states if isinstance(states, dict) else {"value": states},
        "tenant_id": "benchmark",
        "user_id": str(record.get("user_id", "user")),
        "source": source,
        "metadata": metadata_candidates,
    }


def _base_query(record: Dict[str, Any], source: str, default_task: str) -> Dict[str, Any]:
    query_id = _first_non_empty(record, ["id", "query_id", "qid", "question_id"], default="")
    if not query_id:
        query_id = f"{source}_q_{hash(json.dumps(record, ensure_ascii=False))}"
    text = _first_non_empty(record, ["question", "query", "text", "instruction", "q"], "")
    task = _first_non_empty(record, ["task", "level", "type"], default_task) or default_task

    ground_truth = record.get("answer") or record.get("answers") or record.get("ground_truth")
    temporal = record.get("temporal") or record.get("time") or record.get("timestamp")
    metadata = {
        "ground_truth": ground_truth,
        "temporal": temporal,
        "source": source,
    }
    for key, value in record.items():
        if key not in {
            "id", "query_id", "qid", "question_id", "question", "query", "text",
            "instruction", "q", "task", "level", "type", "answer", "answers",
            "ground_truth", "temporal", "time", "timestamp",
        }:
            metadata[key] = value

    return {"id": query_id, "text": text, "task": task, "metadata": metadata}


def convert_locomo(events: Iterable[Dict[str, Any]], queries: Iterable[Dict[str, Any]], task: str) -> ConversionResult:
    locomo_events = []
    for record in events:
        event = _base_event(record, source="locomo")
        if "scene" in record:
            event["metadata"]["scene"] = record["scene"]
        if "relative_time" in record:
            event["metadata"]["relative_time"] = record["relative_time"]
        locomo_events.append(event)

    locomo_queries = [_base_query(record, source="locomo", default_task=task) for record in queries]
    return ConversionResult(events=locomo_events, queries=locomo_queries)


def convert_longmemeval(events: Iterable[Dict[str, Any]], queries: Iterable[Dict[str, Any]], task: str) -> ConversionResult:
    parsed_events = []
    for record in events:
        event = _base_event(record, source="longmemeval")
        if "chunk_id" in record:
            event["metadata"]["chunk_id"] = record["chunk_id"]
        parsed_events.append(event)

    parsed_queries = []
    for record in queries:
        query = _base_query(record, source="longmemeval", default_task=task)
        if "supporting_facts" in record:
            query["metadata"]["supporting_facts"] = record["supporting_facts"]
        parsed_queries.append(query)
    return ConversionResult(events=parsed_events, queries=parsed_queries)


def convert_bamboo(events: Iterable[Dict[str, Any]], queries: Iterable[Dict[str, Any]], task: str) -> ConversionResult:
    parsed_events = []
    for record in events:
        event = _base_event(record, source="bamboo")
        if "topic" in record:
            event["metadata"]["topic"] = record["topic"]
        parsed_events.append(event)

    parsed_queries = []
    for record in queries:
        query = _base_query(record, source="bamboo", default_task=task)
        if "options" in record:
            query["metadata"]["options"] = record["options"]
        parsed_queries.append(query)
    return ConversionResult(events=parsed_events, queries=parsed_queries)


def convert_infinitebench(events: Iterable[Dict[str, Any]], queries: Iterable[Dict[str, Any]], task: str) -> ConversionResult:
    parsed_events = []
    for record in events:
        event = _base_event(record, source="infinitebench")
        if "episode" in record:
            event["metadata"]["episode"] = record["episode"]
        parsed_events.append(event)

    parsed_queries = []
    for record in queries:
        query = _base_query(record, source="infinitebench", default_task=task)
        if "evidence" in record:
            query["metadata"]["evidence"] = record["evidence"]
        parsed_queries.append(query)
    return ConversionResult(events=parsed_events, queries=parsed_queries)


def convert_lifelog(events: Iterable[Dict[str, Any]], queries: Iterable[Dict[str, Any]], task: str) -> ConversionResult:
    parsed_events = [_base_event(record, source="lifelog") for record in events]
    parsed_queries = [_base_query(record, source="lifelog", default_task=task) for record in queries]
    return ConversionResult(events=parsed_events, queries=parsed_queries)


CONVERTERS = {
    "locomo": convert_locomo,
    "longmemeval": convert_longmemeval,
    "bamboo": convert_bamboo,
    "infinitebench": convert_infinitebench,
    "lifelog": convert_lifelog,
}


def convert(
    source: str,
    event_records: Iterable[Dict[str, Any]],
    query_records: Iterable[Dict[str, Any]],
    task: str,
) -> ConversionResult:
    converter = CONVERTERS.get(source)
    if not converter:
        raise ValueError(f"Unknown source: {source}")
    return converter(event_records, query_records, task)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert raw benchmark data to LifeLog JSONL")
    parser.add_argument(
        "--source",
        required=True,
        choices=sorted(CONVERTERS),
        help="源数据集，locomo/longmemeval/bamboo/infinitebench/lifelog",
    )
    parser.add_argument("--events-input", required=True, help="原始事件文件（json/jsonl）")
    parser.add_argument("--queries-input", required=True, help="原始查询文件（json/jsonl）")
    parser.add_argument("--events-output", required=True, help="输出事件 JSONL 路径")
    parser.add_argument("--queries-output", required=True, help="输出查询 JSONL 路径")
    parser.add_argument("--task", default="L3", help="默认任务标签，若原始记录未携带")
    args = parser.parse_args()

    events_raw = _load_records(Path(args.events_input))
    queries_raw = _load_records(Path(args.queries_input))

    converted = convert(args.source, events_raw, queries_raw, task=args.task)

    events_output = Path(args.events_output)
    events_output.parent.mkdir(parents=True, exist_ok=True)
    with events_output.open("w") as f:
        for ev in converted.events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    queries_output = Path(args.queries_output)
    queries_output.parent.mkdir(parents=True, exist_ok=True)
    with queries_output.open("w") as f:
        for q in converted.queries:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
