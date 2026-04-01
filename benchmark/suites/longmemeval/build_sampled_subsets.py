#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple


def _load_items(path: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return dict(raw.get("meta") or {}), list(raw.get("items") or [])
    if isinstance(raw, list):
        return {}, list(raw)
    raise ValueError("input must be a list or a dict with items")


def _load_completed_qids(path: Path) -> List[str]:
    out: List[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        qid = str(row.get("question_id") or "").strip()
        if qid:
            out.append(qid)
    return out


def _parse_quota(raw: str) -> Tuple[str, int]:
    name, sep, count = str(raw).partition("=")
    if not sep:
        raise ValueError(f"invalid quota '{raw}', expected question_type=count")
    question_type = str(name).strip()
    quota = int(str(count).strip())
    if not question_type or quota < 0:
        raise ValueError(f"invalid quota '{raw}'")
    return question_type, quota


def main() -> int:
    parser = argparse.ArgumentParser(description="Build LongMemEval sampled subset files from completed ingest rows.")
    parser.add_argument("--prepared", required=True)
    parser.add_argument("--completed-ingest", required=True)
    parser.add_argument("--output-sampled", required=True)
    parser.add_argument("--output-combined", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--quota", action="append", default=[])
    args = parser.parse_args()

    prepared_path = Path(args.prepared).expanduser().resolve()
    ingest_path = Path(args.completed_ingest).expanduser().resolve()
    output_sampled = Path(args.output_sampled).expanduser().resolve()
    output_combined = Path(args.output_combined).expanduser().resolve()

    meta, items = _load_items(prepared_path)
    completed_qids = _load_completed_qids(ingest_path)
    completed_set = set(completed_qids)

    items_by_qid = {str(item.get("question_id") or "").strip(): item for item in items}
    completed_items = [items_by_qid[qid] for qid in completed_qids if qid in items_by_qid]
    remaining_items = [item for item in items if str(item.get("question_id") or "").strip() not in completed_set]

    quotas: Dict[str, int] = {}
    for raw in list(args.quota or []):
        question_type, count = _parse_quota(raw)
        quotas[question_type] = count

    rng = random.Random(int(args.seed))
    sampled_items: List[Dict[str, Any]] = []
    sampled_qids: set[str] = set()

    remaining_by_type: Dict[str, List[Dict[str, Any]]] = {}
    for item in remaining_items:
        question_type = str(item.get("question_type") or "").strip()
        remaining_by_type.setdefault(question_type, []).append(item)

    for question_type, bucket in remaining_by_type.items():
        rng.shuffle(bucket)

    for question_type, count in quotas.items():
        bucket = list(remaining_by_type.get(question_type) or [])
        if len(bucket) < count:
            raise ValueError(
                f"quota for {question_type} exceeds remaining items: requested={count} remaining={len(bucket)}"
            )
        chosen = bucket[:count]
        sampled_items.extend(chosen)
        sampled_qids.update(str(item.get("question_id") or "").strip() for item in chosen)

    sampled_items.sort(key=lambda item: str(item.get("question_id") or ""))
    combined_items = list(completed_items) + [item for item in sampled_items if str(item.get("question_id") or "").strip() not in completed_set]

    sampled_meta = {
        "source_prepared_path": str(prepared_path),
        "source_completed_ingest_path": str(ingest_path),
        "seed": int(args.seed),
        "quotas": dict(sorted(quotas.items())),
        "completed_count": len(completed_items),
        "completed_distribution": dict(sorted(Counter(str(item.get("question_type") or "") for item in completed_items).items())),
        "sampled_count": len(sampled_items),
        "sampled_distribution": dict(sorted(Counter(str(item.get("question_type") or "") for item in sampled_items).items())),
        "combined_count": len(combined_items),
        "combined_distribution": dict(sorted(Counter(str(item.get("question_type") or "") for item in combined_items).items())),
        "base_meta": meta,
    }

    output_sampled.parent.mkdir(parents=True, exist_ok=True)
    output_combined.parent.mkdir(parents=True, exist_ok=True)
    output_sampled.write_text(
        json.dumps({"meta": sampled_meta, "items": sampled_items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output_combined.write_text(
        json.dumps({"meta": sampled_meta, "items": combined_items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "completed_count": len(completed_items),
                "sampled_count": len(sampled_items),
                "combined_count": len(combined_items),
                "sampled_distribution": sampled_meta["sampled_distribution"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
