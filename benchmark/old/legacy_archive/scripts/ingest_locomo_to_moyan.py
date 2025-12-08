"""
将 LoCoMo 数据集转为 MOYAN Graph Upsert 请求，并写入 /graph/v0/upsert。

设计目标：
- 补齐 LoCoMo -> TKG 的关键骨架：Entity/Event/TimeSlice 节点，PARTICIPATED_IN/TEMPORAL_NEXT/CONTAINS 边。
- 统一 tenant/user，写入数值时间戳（ts_unix）和 ISO 时间，避免时间过滤失效。
- 如未提供服务地址，可使用 --dry-run 只生成统计信息，便于离线检查。

使用示例：
  python benchmark/scripts/ingest_locomo_to_moyan.py \\
    --input data/locomo.jsonl \\
    --api-base http://localhost:8000 \\
    --tenant locomo_bench --user locomo_user \\
    --auth-token "Bearer xxx"
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests


@dataclass
class Turn:
    speaker: str
    text: str
    ts_unix: int
    ts_iso: str
    event_id: str


def _parse_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _coalesce_ts(turn: Dict[str, Any], base_ts: int, step: int, idx: int) -> Tuple[int, str]:
    """优先使用整数时间戳；若缺失则基于序号递增，保证 TEMPORAL_NEXT 正常构建。"""
    raw_ts = turn.get("timestamp") or turn.get("time")
    if isinstance(raw_ts, (int, float)):
        ts = int(raw_ts)
    else:
        ts = base_ts + idx * step
    iso = turn.get("timestamp_iso") or turn.get("time_iso") or ""
    return ts, iso


def build_batches(
    records: List[Dict[str, Any]],
    tenant: str,
    user: str,
    base_ts: int = 1_700_000_000,
    step: int = 60,
) -> List[Dict[str, Any]]:
    batches: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []
    entities: Dict[str, Dict[str, Any]] = {}
    timeslices: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []

    for rec_idx, rec in enumerate(records):
        dialogue = rec.get("dialogue") or rec.get("history") or []
        session_id = rec.get("dialog_id") or rec.get("id") or f"dialog_{rec_idx}"
        ts_events: List[Turn] = []
        for idx, turn in enumerate(dialogue):
            ts_unix, ts_iso = _coalesce_ts(turn, base_ts + rec_idx * 10_000, step, idx)
            speaker = str(turn.get("speaker") or turn.get("role") or "unknown").strip() or "unknown"
            event_id = f"{session_id}_evt_{idx}"
            ts_events.append(
                Turn(
                    speaker=speaker,
                    text=str(turn.get("text") or turn.get("content") or ""),
                    ts_unix=ts_unix,
                    ts_iso=ts_iso,
                    event_id=event_id,
                )
            )

        if not ts_events:
            continue

        # TimeSlice per dialogue
        slice_start = min(t.ts_unix for t in ts_events)
        slice_end = max(t.ts_unix for t in ts_events) + step
        ts_id = f"{session_id}_ts"
        timeslices.append(
            {
                "id": ts_id,
                "tenant_id": tenant,
                "start_at": slice_start,
                "end_at": slice_end,
                "type": "SESSION",
                "label": session_id,
            }
        )

        prev_evt: Optional[str] = None
        for turn in ts_events:
            # entities
            if turn.speaker not in entities:
                entities[turn.speaker] = {
                    "id": turn.speaker,
                    "tenant_id": tenant,
                    "type": "PERSON",
                    "manual_name": turn.speaker,
                }

            events.append(
                {
                    "id": turn.event_id,
                    "tenant_id": tenant,
                    "type": "EVENT",
                    "t_abs_start": turn.ts_iso,
                    "t_abs_start_unix": turn.ts_unix,
                    "text": turn.text,
                    "user_id": user,
                }
            )

            edges.append(
                {
                    "subject": turn.speaker,
                    "predicate": "PARTICIPATED_IN",
                    "object": turn.event_id,
                    "tenant_id": tenant,
                    "weight": 1.0,
                }
            )

            edges.append(
                {
                    "subject": ts_id,
                    "predicate": "CONTAINS",
                    "object": turn.event_id,
                    "tenant_id": tenant,
                    "weight": 1.0,
                }
            )

            if prev_evt:
                edges.append(
                    {
                        "subject": prev_evt,
                        "predicate": "TEMPORAL_NEXT",
                        "object": turn.event_id,
                        "tenant_id": tenant,
                        "weight": 1.0,
                    }
                )
            prev_evt = turn.event_id

    # 单批返回，runner/调用方可根据需要再拆分
    batches.append(
        {
            "entities": list(entities.values()),
            "events": events,
            "timeslices": timeslices,
            "edges": edges,
        }
    )
    return batches


def post_batch(api_base: str, batch: Dict[str, Any], auth_token: Optional[str]) -> requests.Response:
    url = api_base.rstrip("/") + "/graph/v0/upsert"
    headers = {"Content-Type": "application/json"}
    if auth_token:
        headers["Authorization"] = auth_token
    resp = requests.post(url, headers=headers, json=batch, timeout=30)
    resp.raise_for_status()
    return resp


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest LoCoMo into MOYAN Graph via /graph/v0/upsert")
    parser.add_argument("--input", required=True, help="LoCoMo 原始 jsonl（包含 dialogue/history）")
    parser.add_argument("--api-base", help="MOYAN API base，例如 http://localhost:8000")
    parser.add_argument("--tenant", default="locomo_bench", help="tenant_id 写入值")
    parser.add_argument("--user", default="locomo_user", help="user_id 写入值")
    parser.add_argument("--auth-token", help="可选，形如 'Bearer xxx'")
    parser.add_argument("--dry-run", action="store_true", help="仅输出统计，不发请求")
    args = parser.parse_args()

    records = _parse_jsonl(Path(args.input))
    batches = build_batches(records, tenant=args.tenant, user=args.user)

    total_events = sum(len(b["events"]) for b in batches)
    total_edges = sum(len(b["edges"]) for b in batches)
    print(f"[summary] built {len(batches)} batch(es); events={total_events}, edges={total_edges}")

    if args.dry_run:
        return
    if not args.api_base:
        raise SystemExit("api-base 未提供，若仅检查请使用 --dry-run")

    for idx, batch in enumerate(batches):
        resp = post_batch(args.api_base, batch, args.auth_token)
        print(f"[ingest] batch {idx+1}/{len(batches)} status={resp.status_code}")


if __name__ == "__main__":
    main()
