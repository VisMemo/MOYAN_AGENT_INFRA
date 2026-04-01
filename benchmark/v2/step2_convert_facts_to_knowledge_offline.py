#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> int:
    ROOT = Path(__file__).resolve().parents[2]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    p = argparse.ArgumentParser(description="Benchmark V2 helper: convert V1 facts.jsonl -> V2 knowledge.jsonl (offline).")
    p.add_argument("--facts", required=True, help="Path to V1 facts.jsonl")
    p.add_argument("--output", required=True, help="Path to output knowledge.jsonl")
    p.add_argument("--sample-id", required=True, help="sample_id (conv-26, ...)")
    p.add_argument("--sessions", default="1", help="comma-separated sessions included")
    args = p.parse_args()

    facts = _load_jsonl(Path(args.facts))
    out_items: List[Dict[str, Any]] = []
    for f in facts:
        if not isinstance(f, dict):
            continue
        statement = str(f.get("statement") or "").strip()
        stids = f.get("source_turn_ids") or []
        if not statement or not isinstance(stids, list) or not stids:
            continue
        out_items.append(
            {
                "statement": statement,
                "fact_type": f.get("type") or f.get("fact_type") or "fact",
                "speaker": f.get("speaker") or "Unknown",
                "importance": f.get("importance") or "medium",
                "status": f.get("status") or "n/a",
                "scope": f.get("scope") or "permanent",
                "source_turn_ids": list(stids),
                "mentions": f.get("mentions") or [],
                "temporal_grounding": f.get("temporal_grounding") or [],
                "rationale": f.get("rationale"),
            }
        )

    sessions = [int(x) for x in str(args.sessions or "1").split(",") if str(x).strip().isdigit()] or [1]
    record: Dict[str, Any] = {"sample_id": str(args.sample_id), "sessions": sessions, "knowledge": out_items}
    Path(args.output).write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"✓ wrote {len(out_items)} knowledge items -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
