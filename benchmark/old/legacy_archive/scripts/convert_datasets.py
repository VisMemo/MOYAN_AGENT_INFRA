#!/usr/bin/env python3
"""
将 LoCoMo 和 LongMemEval 公开数据集转换为 LifeLog-Bench 统一格式。

LifeLog-Bench Schema:
======================

Events (events.jsonl):
{
    "event_id": str,           # 唯一事件ID
    "timestamp": str,          # ISO时间戳
    "text": str,               # 事件文本/对话内容
    "participants": [str],     # 参与者列表
    "relations": [             # 事件关系 (用于图谱构建)
        {"type": str, "target": str, "weight": float}
    ],
    "states": {},              # 结构化状态
    "tenant_id": str,          # 租户ID (benchmark)
    "user_id": str,            # 用户ID
    "session_id": str,         # 会话ID
    "source": str,             # 数据来源
    "metadata": {}             # 其他元数据
}

Queries (queries.jsonl):
{
    "query_id": str,           # 唯一查询ID
    "text": str,               # 问题文本
    "task": str,               # 任务类型 (L1-L5 / single-session / multi-session)
    "ground_truth": str|[str], # 标准答案
    "evidence_ids": [str],     # 支持证据的event_ids
    "temporal_hint": str|null, # 时间约束提示
    "source": str,             # 数据来源
    "metadata": {}             # 其他元数据
}

用法:
-----
python convert_datasets.py --dataset locomo --output-dir datasets/converted/locomo
python convert_datasets.py --dataset longmemeval --output-dir datasets/converted/longmemeval
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


@dataclass
class Event:
    """统一事件模型"""
    event_id: str
    timestamp: str
    text: str
    participants: list[str] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    states: dict[str, Any] = field(default_factory=dict)
    tenant_id: str = "benchmark"
    user_id: str = "user"
    session_id: str = ""
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Query:
    """统一查询模型"""
    query_id: str
    text: str
    task: str
    ground_truth: str | list[str] = ""
    evidence_ids: list[str] = field(default_factory=list)
    temporal_hint: str | None = None
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


def generate_event_id(content: str, session_id: str = "", index: int = 0) -> str:
    """生成稳定的事件ID"""
    key = f"{session_id}:{index}:{content[:100]}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def parse_datetime(date_str: str | None) -> str:
    """解析时间字符串为ISO格式"""
    if not date_str:
        return datetime.now().isoformat()
    
    # 尝试多种格式
    formats = [
        "%Y/%m/%d (%a) %H:%M",  # LongMemEval: 2023/05/30 (Tue) 23:40
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d %B %Y",            # 7 May 2023
        "%B %Y",               # June 2023
    ]
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt).isoformat()
        except ValueError:
            continue
    
    # 如果解析失败，返回原始字符串
    return date_str


class LoCoMoConverter:
    """LoCoMo 数据集转换器"""
    
    def __init__(self, raw_path: Path):
        self.raw_path = raw_path
        self.events: list[Event] = []
        self.queries: list[Query] = []
        self.event_id_map: dict[str, str] = {}  # dia_id -> event_id
    
    def convert(self) -> tuple[list[Event], list[Query]]:
        """执行转换"""
        with open(self.raw_path) as f:
            data = json.load(f)
        
        for sample_idx, sample in enumerate(data):
            sample_id = sample.get("sample_id", f"sample_{sample_idx}")
            self._convert_conversations(sample, sample_id)
            self._convert_qa(sample, sample_id)
        
        return self.events, self.queries
    
    def _convert_conversations(self, sample: dict, sample_id: str) -> None:
        """转换对话为事件"""
        conversation = sample.get("conversation", {})
        speaker_a = conversation.get("speaker_a", "Speaker A")
        speaker_b = conversation.get("speaker_b", "Speaker B")
        
        # 收集所有session
        sessions = []
        for key in conversation:
            if key.startswith("session_") and not key.endswith("_date_time"):
                session_num = key.split("_")[1]
                date_key = f"session_{session_num}_date_time"
                session_date = conversation.get(date_key)
                session_turns = conversation.get(key, [])
                if session_turns:  # 只处理有内容的session
                    sessions.append((int(session_num), session_date, session_turns))
        
        # 按session编号排序
        sessions.sort(key=lambda x: x[0])
        
        # 基准时间
        base_time = datetime(2023, 1, 1, 0, 0, 0)
        
        for session_num, session_date, turns in sessions:
            session_id = f"{sample_id}_session_{session_num}"
            
            # 解析session时间或生成模拟时间
            if session_date:
                try:
                    session_time = datetime.strptime(session_date, "%d %B %Y")
                except ValueError:
                    session_time = base_time + timedelta(days=session_num * 7)
            else:
                session_time = base_time + timedelta(days=session_num * 7)
            
            prev_event_id = None
            
            for turn_idx, turn in enumerate(turns):
                if not isinstance(turn, dict):
                    continue
                
                text = turn.get("text", "")
                if not text or len(text) < 2:  # 跳过空或太短的文本
                    continue
                
                speaker = turn.get("speaker", "unknown")
                dia_id = turn.get("dia_id", f"D{session_num}:{turn_idx + 1}")
                
                # 生成时间戳 (每轮对话间隔5分钟)
                turn_time = session_time + timedelta(minutes=turn_idx * 5)
                
                # 生成event_id
                event_id = generate_event_id(text, session_id, turn_idx)
                self.event_id_map[dia_id] = event_id
                
                # 构建关系
                relations = []
                if prev_event_id:
                    relations.append({
                        "type": "TEMPORAL_NEXT",
                        "target": prev_event_id,
                        "weight": 1.0
                    })
                
                # 处理图片信息
                img_urls = turn.get("img_url", [])
                blip_caption = turn.get("blip_caption", "")
                
                event = Event(
                    event_id=event_id,
                    timestamp=turn_time.isoformat(),
                    text=text,
                    participants=[speaker],
                    relations=relations,
                    states={
                        "session_num": session_num,
                        "turn_index": turn_idx,
                        "has_image": bool(img_urls),
                    },
                    tenant_id="benchmark",
                    user_id=f"locomo_{sample_id}",
                    session_id=session_id,
                    source="locomo",
                    metadata={
                        "dia_id": dia_id,
                        "speaker": speaker,
                        "speaker_a": speaker_a,
                        "speaker_b": speaker_b,
                        "img_urls": img_urls,
                        "blip_caption": blip_caption,
                        "query": turn.get("query", ""),
                        "session_date": session_date,
                    }
                )
                
                self.events.append(event)
                prev_event_id = event_id
    
    def _convert_qa(self, sample: dict, sample_id: str) -> None:
        """转换问答对为查询"""
        qa_list = sample.get("qa", [])
        
        # 任务类型映射 (LoCoMo的category)
        category_map = {
            1: "L1",  # 单一事实
            2: "L2",  # 时间推理
            3: "L3",  # 多事件推理
            4: "L4",  # 知识整合
            5: "L5",  # 反事实推理
        }
        
        for qa_idx, qa in enumerate(qa_list):
            question = qa.get("question", "")
            answer = qa.get("answer", "")
            evidence = qa.get("evidence", [])
            category = qa.get("category", 1)
            
            # 解析evidence为event_ids
            evidence_ids = []
            for ev in evidence:
                if ev in self.event_id_map:
                    evidence_ids.append(self.event_id_map[ev])
            
            query = Query(
                query_id=f"{sample_id}_q{qa_idx}",
                text=question,
                task=category_map.get(category, "L3"),
                ground_truth=str(answer),
                evidence_ids=evidence_ids,
                temporal_hint=self._extract_temporal_hint(question),
                source="locomo",
                metadata={
                    "category": category,
                    "raw_evidence": evidence,
                    "sample_id": sample_id,
                }
            )
            
            self.queries.append(query)
    
    def _extract_temporal_hint(self, question: str) -> str | None:
        """从问题中提取时间提示"""
        patterns = [
            r"when did",
            r"what time",
            r"how long",
            r"before",
            r"after",
            r"during",
            r"last week",
            r"next week",
            r"\d+ (days?|weeks?|months?|years?) ago",
        ]
        
        for pattern in patterns:
            if re.search(pattern, question.lower()):
                return "temporal"
        return None


class LongMemEvalConverter:
    """LongMemEval 数据集转换器"""
    
    def __init__(self, raw_path: Path):
        self.raw_path = raw_path
        self.events: list[Event] = []
        self.queries: list[Query] = []
    
    def convert(self) -> tuple[list[Event], list[Query]]:
        """执行转换"""
        with open(self.raw_path) as f:
            data = json.load(f)
        
        for item_idx, item in enumerate(data):
            question_id = item.get("question_id", f"q_{item_idx}")
            self._convert_sessions(item, question_id)
            self._convert_question(item, question_id)
        
        return self.events, self.queries
    
    def _convert_sessions(self, item: dict, question_id: str) -> None:
        """转换haystack_sessions为事件"""
        sessions = item.get("haystack_sessions", [])
        session_ids = item.get("haystack_session_ids", [])
        dates = item.get("haystack_dates", [])
        answer_session_ids = item.get("answer_session_ids", [])
        
        for sess_idx, session in enumerate(sessions):
            session_id = session_ids[sess_idx] if sess_idx < len(session_ids) else f"session_{sess_idx}"
            session_date = dates[sess_idx] if sess_idx < len(dates) else None
            is_answer_session = session_id in answer_session_ids
            
            # 解析session时间
            base_time = datetime(2023, 5, 20, 0, 0, 0)
            if session_date:
                try:
                    base_time = datetime.strptime(session_date, "%Y/%m/%d (%a) %H:%M")
                except ValueError:
                    pass
            
            prev_event_id = None
            
            for turn_idx, turn in enumerate(session):
                if not isinstance(turn, dict):
                    continue
                
                content = turn.get("content", "")
                role = turn.get("role", "unknown")
                has_answer = turn.get("has_answer", False)
                
                if not content:
                    continue
                
                # 生成时间戳
                turn_time = base_time + timedelta(minutes=turn_idx * 2)
                
                # 生成event_id
                event_id = generate_event_id(content, session_id, turn_idx)
                
                # 构建关系
                relations = []
                if prev_event_id:
                    relations.append({
                        "type": "TEMPORAL_NEXT",
                        "target": prev_event_id,
                        "weight": 1.0
                    })
                
                event = Event(
                    event_id=event_id,
                    timestamp=turn_time.isoformat(),
                    text=content,
                    participants=[role],
                    relations=relations,
                    states={
                        "role": role,
                        "turn_index": turn_idx,
                        "has_answer": has_answer,
                        "is_answer_session": is_answer_session,
                    },
                    tenant_id="benchmark",
                    user_id=f"longmemeval_{question_id}",
                    session_id=session_id,
                    source="longmemeval",
                    metadata={
                        "session_date": session_date,
                        "question_id": question_id,
                    }
                )
                
                self.events.append(event)
                prev_event_id = event_id
    
    def _convert_question(self, item: dict, question_id: str) -> None:
        """转换问题为查询"""
        question = item.get("question", "")
        answer = item.get("answer", "")
        question_type = item.get("question_type", "unknown")
        question_date = item.get("question_date")
        
        # 任务类型映射
        type_map = {
            "single-session-user": "L1",
            "single-session-assistant": "L2",
            "multi-session-user": "L3",
            "multi-session-assistant": "L4",
            "temporal": "L2",
            "knowledge-update": "L4",
        }
        
        query = Query(
            query_id=question_id,
            text=question,
            task=type_map.get(question_type, "L3"),
            ground_truth=answer,
            evidence_ids=item.get("answer_session_ids", []),
            temporal_hint=question_date,
            source="longmemeval",
            metadata={
                "question_type": question_type,
                "question_date": question_date,
            }
        )
        
        self.queries.append(query)


def save_jsonl(data: list[Any], path: Path) -> None:
    """保存为JSONL格式"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for item in data:
            if hasattr(item, "__dict__"):
                obj = asdict(item)
            else:
                obj = item
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Convert public datasets to LifeLog-Bench format")
    parser.add_argument(
        "--dataset",
        required=True,
        choices=["locomo", "longmemeval"],
        help="Dataset to convert",
    )
    parser.add_argument(
        "--input",
        type=str,
        default=None,
        help="Input file path (default: auto-detect from datasets/raw/)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        required=True,
        help="Output directory for converted files",
    )
    args = parser.parse_args()
    
    # 确定输入路径
    base_path = Path(__file__).parent.parent / "datasets"
    
    if args.input:
        input_path = Path(args.input)
    elif args.dataset == "locomo":
        input_path = base_path / "raw" / "locomo" / "dataset" / "locomo10.json"
    elif args.dataset == "longmemeval":
        input_path = base_path / "raw" / "longmemeval" / "longmemeval_s_cleaned.json"
    else:
        raise ValueError(f"Unknown dataset: {args.dataset}")
    
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    
    output_dir = Path(args.output_dir)
    
    print(f"Converting {args.dataset} from {input_path}...")
    
    # 执行转换
    if args.dataset == "locomo":
        converter = LoCoMoConverter(input_path)
    else:
        converter = LongMemEvalConverter(input_path)
    
    events, queries = converter.convert()
    
    # 保存结果
    events_path = output_dir / "events.jsonl"
    queries_path = output_dir / "queries.jsonl"
    
    save_jsonl(events, events_path)
    save_jsonl(queries, queries_path)
    
    # 统计信息
    print(f"\n✅ Conversion complete!")
    print(f"   Events: {len(events)} -> {events_path}")
    print(f"   Queries: {len(queries)} -> {queries_path}")
    
    # 打印样本
    if events:
        print(f"\n📝 Sample event:")
        print(json.dumps(asdict(events[0]), ensure_ascii=False, indent=2)[:500] + "...")
    
    if queries:
        print(f"\n❓ Sample query:")
        print(json.dumps(asdict(queries[0]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
