"""
将 LoCoMo 原始对话转换为适合 MOYAN Graph 导入的结构：
- Session -> TimeSlice
- Turn -> Event（带序号/时间）
- Speaker -> Entity (PARTICIPATED_IN)
- Turn 顺序 -> TEMPORAL_NEXT

保持原有问答不变，仅改变“输入图结构”，便于在不改题的情况下让时序/参与关系可用。

用法示例：
  python benchmark/scripts/convert_locomo_to_graph.py \
    --input path/to/locomo.jsonl \
    --out-events /tmp/locomo_events.jsonl \
    --out-queries /tmp/locomo_queries.jsonl \
    --tenant locomo_bench --user locomo_user

如需直接上图，可配合 ingest_locomo_to_moyan.py 使用。
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from datetime import datetime
import dateutil.parser


@dataclass
class Turn:
    event_id: str
    speaker: str
    text: str
    ts_unix: float
    ts_iso: str


def _parse_json(path: Path) -> List[Dict[str, Any]]:
    if path.suffix == ".json":
        with path.open() as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            return [data]
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _parse_time(time_str: str, default_ts: float) -> Tuple[float, str]:
    try:
        dt = dateutil.parser.parse(time_str)
        return dt.timestamp(), dt.isoformat()
    except Exception:
        return default_ts, datetime.fromtimestamp(default_ts).isoformat()


def convert(
    records: Iterable[Dict[str, Any]],
    tenant: str,
    user: str,
    base_ts: int = 1_700_000_000,
    step: int = 60,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    events: List[Dict[str, Any]] = []
    queries: List[Dict[str, Any]] = []

    for rec_idx, rec in enumerate(records):
        # LoCoMo structure: conversation is a dict with session_X and session_X_date_time
        conversation = rec.get("conversation", {})
        
        # Find all session keys
        session_keys = [k for k in conversation.keys() if k.startswith("session_") and not k.endswith("_date_time")]
        # Sort by session number
        def extract_session_num(k):
            m = re.search(r"session_(\d+)", k)
            return int(m.group(1)) if m else 0
        
        session_keys.sort(key=extract_session_num)

        for sess_key in session_keys:
            session_id = f"sample_{rec_idx}_{sess_key}"
            turns_data = conversation[sess_key]
            if not isinstance(turns_data, list):
                continue

            # Parse session start time
            time_key = f"{sess_key}_date_time"
            time_str = conversation.get(time_key, "")
            
            # Fallback time if parsing fails or missing
            fallback_ts = base_ts + rec_idx * 100_000 + extract_session_num(sess_key) * 3600
            sess_start_unix, sess_start_iso = _parse_time(time_str, fallback_ts)

            turns: List[Turn] = []
            for idx, turn in enumerate(turns_data):
                # Each turn advances time by 'step' seconds
                ts_unix = sess_start_unix + idx * step
                ts_iso = datetime.fromtimestamp(ts_unix).isoformat()
                
                speaker = str(turn.get("speaker") or "unknown").strip()
                dia_id = turn.get("dia_id") or f"{session_id}_{idx}"
                # Sanitize dia_id for use as event_id
                event_id = f"{session_id}_{dia_id}".replace(":", "_")
                
                turns.append(
                    Turn(
                        event_id=event_id,
                        speaker=speaker,
                        text=str(turn.get("text") or ""),
                        ts_unix=ts_unix,
                        ts_iso=ts_iso,
                    )
                )

            # Timeslice for session
            if turns:
                slice_id = f"{session_id}_ts"
                slice_start = min(t.ts_unix for t in turns)
                slice_end = max(t.ts_unix for t in turns) + step
                events.append(
                    {
                        "kind": "timeslice",
                        "id": slice_id,
                        "tenant_id": tenant,
                        "start_at": slice_start,
                        "end_at": slice_end,
                        "label": session_id,
                        "user_id": user,
                    }
                )

            prev_evt: Optional[str] = None
            for t in turns:
                events.append(
                    {
                        "kind": "event",
                        "id": t.event_id,
                        "tenant_id": tenant,
                        "type": "EVENT",
                        "text": t.text,
                        "t_abs_start": t.ts_iso,
                        "t_abs_start_unix": t.ts_unix,
                        "user_id": user,
                        "participants": [t.speaker],
                        "timeslice": slice_id if turns else None,
                        "prev_event": prev_evt,
                        "timestamp": t.ts_unix, # For Qdrant
                    }
                )
                prev_evt = t.event_id

        # Process QA
        qs = rec.get("qa") or rec.get("queries") or []
        for q_idx, q in enumerate(qs):
            q_id = f"sample_{rec_idx}_q_{q_idx}"
            queries.append(
                {
                    "id": q_id,
                    "text": q.get("question") or "",
                    "task": "L2" if "When" in (q.get("question") or "") else "L1", # Simple heuristic
                    "metadata": {
                        "ground_truth": q.get("answer"),
                        "evidence": q.get("evidence"),
                        "category": q.get("category")
                    },
                    "source": "locomo",
                    # Add filters to scope search to this user/tenant
                    "filters": {
                        "tenant_id": tenant,
                        "user_id": [user]
                    }
                }
            )

    return events, queries


def _write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert LoCoMo dialogues to graph-friendly events/queries")
    parser.add_argument("--input", required=True, help="LoCoMo json/jsonl")
    parser.add_argument("--out-events", required=True, help="输出事件/timeslice jsonl")
    parser.add_argument("--out-queries", required=True, help="输出查询 jsonl")
    parser.add_argument("--tenant", default="locomo_bench", help="统一写入的 tenant_id")
    parser.add_argument("--user", default="locomo_user", help="统一写入的 user_id")
    args = parser.parse_args()

    records = _parse_json(Path(args.input))
    events, queries = convert(records, tenant=args.tenant, user=args.user)

    _write_jsonl(Path(args.out_events), events)
    _write_jsonl(Path(args.out_queries), queries)

    print(f"[done] events={len(events)} queries={len(queries)} written.")


if __name__ == "__main__":
    main()
