#!/usr/bin/env python3
"""
Convert Public Benchmark Datasets to MOYAN LifeLog Format

Supports:
- LongMemEval: 500 questions across 6 types
- LoCoMo: 1986 QA pairs across 5 categories

Output:
- events.jsonl: Conversation turns as memory events
- queries.jsonl: Questions with ground truth for evaluation
"""

from __future__ import annotations

import json
import hashlib
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any
from dataclasses import dataclass, field


@dataclass
class ConversionStats:
    """Statistics for conversion process."""
    total_sessions: int = 0
    total_events: int = 0
    total_queries: int = 0
    query_types: dict = field(default_factory=dict)


def generate_event_id(text: str, session_id: str, turn_idx: int) -> str:
    """Generate unique event ID."""
    content = f"{session_id}_{turn_idx}_{text[:50]}"
    return hashlib.md5(content.encode()).hexdigest()[:16]


def parse_locomo_date(date_str: str, base_year: int = 2023) -> str:
    """Parse LoCoMo date format like 'D1:3' or actual dates."""
    if not date_str:
        return datetime(base_year, 1, 1).isoformat()
    
    # Handle D1:3 format (Day 1, Turn 3)
    if date_str.startswith("D"):
        try:
            parts = date_str.split(":")
            day = int(parts[0][1:])
            return datetime(base_year, 1, day).isoformat()
        except:
            pass
    
    # Try parsing as actual date
    for fmt in ["%Y-%m-%d", "%d %b %Y", "%B %d, %Y", "%Y"]:
        try:
            return datetime.strptime(str(date_str), fmt).isoformat()
        except:
            continue
    
    return datetime(base_year, 1, 1).isoformat()


def map_locomo_category_to_task(category: int) -> str:
    """
    Map LoCoMo category to MOYAN task level.
    
    LoCoMo categories:
    1: Single-hop (simple fact retrieval) -> L1
    2: Temporal (when questions) -> L4
    3: Multi-hop (reasoning across facts) -> L3
    4: Open-ended (summarization, inference) -> L5
    5: Adversarial (negation, boundary) -> L2
    """
    mapping = {
        1: "L1",  # Single-hop -> Simple Retrieval
        2: "L4",  # Temporal -> Temporal Reasoning
        3: "L3",  # Multi-hop -> Multi-hop
        4: "L5",  # Open-ended -> Complex Inference
        5: "L2",  # Adversarial -> Negation/Update
    }
    return mapping.get(category, "L3")


def map_longmemeval_type_to_task(question_type: str) -> str:
    """
    Map LongMemEval question type to MOYAN task level.
    
    Types:
    - single-session-user: L1 (simple)
    - single-session-preference: L1
    - single-session-assistant: L1
    - multi-session: L3 (reasoning)
    - temporal-reasoning: L4 (temporal)
    - knowledge-update: L2 (update/negation)
    """
    mapping = {
        "single-session-user": "L1",
        "single-session-preference": "L1",
        "single-session-assistant": "L1",
        "multi-session": "L3",
        "temporal-reasoning": "L4",
        "knowledge-update": "L2",
    }
    return mapping.get(question_type, "L3")


def convert_locomo(input_path: Path, output_dir: Path) -> ConversionStats:
    """
    Convert LoCoMo dataset to MOYAN format.
    
    LoCoMo structure:
    - Each item is a session with conversation and qa pairs
    - conversation: list of dialogue turns
    - qa: list of question/answer pairs
    """
    stats = ConversionStats()
    events = []
    queries = []
    
    with open(input_path) as f:
        data = json.load(f)
    
    stats.total_sessions = len(data)
    
    for session_idx, session in enumerate(data):
        sample_id = session.get("sample_id", f"session_{session_idx}")
        conversation = session.get("conversation", {})
        qa_list = session.get("qa", [])
        event_summary = session.get("event_summary", [])
        
        # Base timestamp for session
        base_time = datetime(2023, 1, 1) + timedelta(days=session_idx * 30)
        
        # Convert conversation turns to events
        if isinstance(conversation, dict):
            for day_key, turns in conversation.items():
                day_num = int(day_key.replace("D", "")) if day_key.startswith("D") else 1
                day_time = base_time + timedelta(days=day_num - 1)
                
                for turn_idx, turn in enumerate(turns):
                    if isinstance(turn, dict):
                        speaker = turn.get("speaker", "unknown")
                        text = turn.get("text", turn.get("content", ""))
                    else:
                        speaker = "unknown"
                        text = str(turn)
                    
                    if not text:
                        continue
                    
                    event_time = day_time + timedelta(minutes=turn_idx * 5)
                    event = {
                        "event_id": generate_event_id(text, sample_id, stats.total_events),
                        "timestamp": event_time.isoformat(),
                        "text": text,
                        "participants": [speaker],
                        "relations": [],
                        "states": {"day": day_key, "turn": turn_idx},
                        "tenant_id": "benchmark",
                        "user_id": "locomo_user",
                        "source": "locomo",
                        "session_id": sample_id,
                        "metadata": {
                            "day": day_key,
                            "turn_index": turn_idx,
                            "speaker": speaker,
                        }
                    }
                    events.append(event)
                    stats.total_events += 1
        
        # Also add event summaries as events
        for sum_idx, summary in enumerate(event_summary):
            if isinstance(summary, str) and summary.strip():
                event = {
                    "event_id": generate_event_id(summary, sample_id, stats.total_events),
                    "timestamp": (base_time + timedelta(days=sum_idx)).isoformat(),
                    "text": summary,
                    "participants": [],
                    "relations": [],
                    "states": {"type": "summary"},
                    "tenant_id": "benchmark",
                    "user_id": "locomo_user",
                    "source": "locomo",
                    "session_id": sample_id,
                    "metadata": {"type": "event_summary"}
                }
                events.append(event)
                stats.total_events += 1
        
        # Convert QA pairs to queries
        for qa_idx, qa in enumerate(qa_list):
            question = qa.get("question", "")
            answer = qa.get("answer", "")
            category = qa.get("category", 3)
            evidence = qa.get("evidence", [])
            
            if not question:
                continue
            
            task = map_locomo_category_to_task(category)
            stats.query_types[task] = stats.query_types.get(task, 0) + 1
            
            query = {
                "id": f"locomo_{sample_id}_{qa_idx}",
                "text": question,
                "task": task,
                "metadata": {
                    "ground_truth": str(answer),
                    "evidence": evidence,
                    "category": category,
                    "source": "locomo",
                    "session_id": sample_id,
                }
            }
            queries.append(query)
            stats.total_queries += 1
    
    # Write outputs
    output_dir.mkdir(parents=True, exist_ok=True)
    
    with open(output_dir / "events.jsonl", "w") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    
    with open(output_dir / "queries.jsonl", "w") as f:
        for query in queries:
            f.write(json.dumps(query, ensure_ascii=False) + "\n")
    
    return stats


def convert_longmemeval(input_path: Path, output_dir: Path) -> ConversionStats:
    """
    Convert LongMemEval dataset to MOYAN format.
    
    LongMemEval structure:
    - question_id, question_type, question, answer
    - haystack_sessions: list of conversation sessions
    - haystack_dates: dates for each session
    """
    stats = ConversionStats()
    events = []
    queries = []
    seen_sessions = set()  # Avoid duplicate sessions
    
    with open(input_path) as f:
        data = json.load(f)
    
    for item in data:
        question_id = item.get("question_id", "")
        question_type = item.get("question_type", "")
        question = item.get("question", "")
        answer = item.get("answer", "")
        question_date = item.get("question_date", "")
        haystack_sessions = item.get("haystack_sessions", [])
        haystack_dates = item.get("haystack_dates", [])
        haystack_session_ids = item.get("haystack_session_ids", [])
        
        # Convert haystack sessions to events (deduplicated)
        for sess_idx, session in enumerate(haystack_sessions):
            session_id = haystack_session_ids[sess_idx] if sess_idx < len(haystack_session_ids) else f"sess_{sess_idx}"
            
            # Skip if already processed
            if session_id in seen_sessions:
                continue
            seen_sessions.add(session_id)
            stats.total_sessions += 1
            
            # Parse session date
            session_date = haystack_dates[sess_idx] if sess_idx < len(haystack_dates) else "2023-01-01"
            try:
                base_time = datetime.fromisoformat(session_date.replace("Z", ""))
            except:
                base_time = datetime(2023, 1, 1)
            
            # Parse session - could be string or structured
            if isinstance(session, str):
                # Split by speaker markers
                turns = []
                current_speaker = "user"
                for line in session.split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    if line.lower().startswith("user:"):
                        current_speaker = "user"
                        text = line[5:].strip()
                    elif line.lower().startswith("assistant:"):
                        current_speaker = "assistant"
                        text = line[10:].strip()
                    else:
                        text = line
                    if text:
                        turns.append({"speaker": current_speaker, "text": text})
            elif isinstance(session, list):
                turns = []
                for turn in session:
                    if isinstance(turn, dict):
                        speaker = turn.get("role", turn.get("speaker", "user"))
                        text = turn.get("content", turn.get("text", ""))
                        if text:
                            turns.append({"speaker": speaker, "text": text})
                    elif isinstance(turn, str):
                        turns.append({"speaker": "user", "text": turn})
            else:
                turns = [{"speaker": "user", "text": str(session)}]
            
            # Create events for each turn
            for turn_idx, turn in enumerate(turns):
                event_time = base_time + timedelta(minutes=turn_idx * 2)
                event = {
                    "event_id": generate_event_id(turn["text"], session_id, stats.total_events),
                    "timestamp": event_time.isoformat(),
                    "text": turn["text"],
                    "participants": [turn["speaker"]],
                    "relations": [],
                    "states": {"turn": turn_idx},
                    "tenant_id": "benchmark",
                    "user_id": "longmemeval_user",
                    "source": "longmemeval",
                    "session_id": session_id,
                    "metadata": {
                        "speaker": turn["speaker"],
                        "turn_index": turn_idx,
                        "session_date": session_date,
                    }
                }
                events.append(event)
                stats.total_events += 1
        
        # Create query
        task = map_longmemeval_type_to_task(question_type)
        stats.query_types[task] = stats.query_types.get(task, 0) + 1
        
        query = {
            "id": question_id,
            "text": question,
            "task": task,
            "metadata": {
                "ground_truth": answer,
                "question_type": question_type,
                "question_date": question_date,
                "answer_session_ids": item.get("answer_session_ids", []),
                "source": "longmemeval",
            }
        }
        queries.append(query)
        stats.total_queries += 1
    
    # Write outputs
    output_dir.mkdir(parents=True, exist_ok=True)
    
    with open(output_dir / "events.jsonl", "w") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    
    with open(output_dir / "queries.jsonl", "w") as f:
        for query in queries:
            f.write(json.dumps(query, ensure_ascii=False) + "\n")
    
    return stats


def main():
    parser = argparse.ArgumentParser(description="Convert public datasets to MOYAN format")
    parser.add_argument("--dataset", choices=["locomo", "longmemeval", "all"], default="all",
                       help="Dataset to convert")
    parser.add_argument("--raw-dir", type=Path, 
                       default=Path(__file__).parent.parent / "datasets" / "raw",
                       help="Directory containing raw datasets")
    parser.add_argument("--output-dir", type=Path,
                       default=Path(__file__).parent.parent / "datasets" / "converted",
                       help="Output directory for converted datasets")
    args = parser.parse_args()
    
    print("=" * 60)
    print("Converting Public Benchmark Datasets to MOYAN Format")
    print("=" * 60)
    
    if args.dataset in ["locomo", "all"]:
        locomo_path = args.raw_dir / "locomo" / "dataset" / "locomo10.json"
        if locomo_path.exists():
            print(f"\n[LoCoMo] Converting from: {locomo_path}")
            output = args.output_dir / "locomo"
            stats = convert_locomo(locomo_path, output)
            print(f"  ✓ Sessions: {stats.total_sessions}")
            print(f"  ✓ Events: {stats.total_events}")
            print(f"  ✓ Queries: {stats.total_queries}")
            print(f"  ✓ Task distribution: {stats.query_types}")
            print(f"  ✓ Output: {output}")
        else:
            print(f"\n[LoCoMo] Not found: {locomo_path}")
    
    if args.dataset in ["longmemeval", "all"]:
        longmemeval_path = args.raw_dir / "longmemeval" / "longmemeval_oracle.json"
        if longmemeval_path.exists():
            print(f"\n[LongMemEval] Converting from: {longmemeval_path}")
            output = args.output_dir / "longmemeval"
            stats = convert_longmemeval(longmemeval_path, output)
            print(f"  ✓ Sessions: {stats.total_sessions}")
            print(f"  ✓ Events: {stats.total_events}")
            print(f"  ✓ Queries: {stats.total_queries}")
            print(f"  ✓ Task distribution: {stats.query_types}")
            print(f"  ✓ Output: {output}")
        else:
            print(f"\n[LongMemEval] Not found: {longmemeval_path}")
    
    print("\n" + "=" * 60)
    print("Conversion complete!")
    print("=" * 60)


if __name__ == "__main__":
    main()
