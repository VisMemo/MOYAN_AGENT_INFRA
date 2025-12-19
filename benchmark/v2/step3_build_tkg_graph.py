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

# Ensure repo root is importable when running as a script.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.memory.contracts.graph_models import GraphUpsertRequest  # type: ignore
from modules.memory.domain.dialog_tkg_vector_index_v1 import (  # type: ignore
    TKG_DIALOG_UTTERANCE_INDEX_SOURCE_V1,
    build_dialog_tkg_utterance_index_entries_v1,
)
from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1  # type: ignore


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _dump_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def build_tkg_graph_and_index_rows(
    *,
    events_raw: List[Dict[str, Any]],
    knowledge_raw: List[Dict[str, Any]],
    tenant: str,
    user_prefix: str,
    memory_domain: str,
    source_id: str,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Pure builder used by the V2 pipeline (no I/O)."""
    # Index knowledge by sample_id.
    knowledge_by_sample: Dict[str, List[Dict[str, Any]]] = {}
    for row in knowledge_raw:
        sid = str(row.get("sample_id") or "").strip()
        if not sid:
            continue
        items = row.get("knowledge") or []
        if isinstance(items, list):
            knowledge_by_sample[sid] = list(items)

    # Group step1 events by sample_id.
    events_by_sample: Dict[str, List[Dict[str, Any]]] = {}
    for row in events_raw:
        kind = row.get("kind")
        if kind == "timeslice":
            sample_id = str(row.get("id") or "").split("_session_", 1)[0]
        else:
            meta = row.get("metadata") or {}
            sample_id = str(meta.get("sample_id") or "").strip()
        if not sample_id:
            continue
        events_by_sample.setdefault(sample_id, []).append(row)

    graph_rows: List[Dict[str, Any]] = []
    index_rows: List[Dict[str, Any]] = []

    for sample_id, rows in events_by_sample.items():
        evs = [r for r in rows if r.get("kind") == "event"]
        evs.sort(key=lambda r: int((r.get("metadata") or {}).get("turn") or 0))
        turns: List[Dict[str, Any]] = []
        for ev in evs:
            meta = ev.get("metadata") or {}
            turns.append(
                {
                    "dia_id": meta.get("dia_id"),
                    "speaker": meta.get("speaker"),
                    "text": ev.get("text"),
                    "timestamp_iso": ev.get("timestamp_iso"),
                }
            )

        user_id = f"{str(user_prefix).rstrip('_')}_{sample_id}"
        user_tokens = [user_id]

        facts_raw = []
        for it in knowledge_by_sample.get(sample_id, []):
            if not isinstance(it, dict):
                continue
            facts_raw.append(
                {
                    "op": "ADD",
                    "type": it.get("fact_type") or it.get("type") or "fact",
                    "statement": it.get("statement") or "",
                    "speaker": it.get("speaker") or "Unknown",
                    "importance": it.get("importance") or "medium",
                    "status": it.get("status") or "n/a",
                    "scope": it.get("scope") or "permanent",
                    "source_turn_ids": it.get("source_turn_ids") or [],
                    "mentions": it.get("mentions") or [],
                    "temporal_grounding": it.get("temporal_grounding") or [],
                    "rationale": it.get("rationale"),
                    "source_sample_id": sample_id,
                }
            )

        build = build_dialog_graph_upsert_v1(
            tenant_id=str(tenant),
            session_id=str(sample_id),
            user_tokens=user_tokens,
            turns=turns,
            memory_domain=str(memory_domain),
            facts_raw=facts_raw,
            reference_time_iso=(turns[0].get("timestamp_iso") if turns else None),
            turn_interval_seconds=60,
            source_id=str(source_id),
        )
        req: GraphUpsertRequest = build.request
        graph_rows.append(req.model_dump(mode="json"))

        idx = build_dialog_tkg_utterance_index_entries_v1(
            tenant_id=str(tenant),
            session_id=str(sample_id),
            user_tokens=user_tokens,
            memory_domain=str(memory_domain),
            turns=turns,
            graph_build=build,
            source=TKG_DIALOG_UTTERANCE_INDEX_SOURCE_V1,
        )
        for e in idx.entries:
            index_rows.append(e.model_dump(mode="json"))

    return graph_rows, index_rows


def main() -> int:
    p = argparse.ArgumentParser(description="Benchmark V2 Step3: build TKG GraphUpsertRequest for dialogue.")
    p.add_argument("--events", required=True, help="Path to step1 events.jsonl (Event+TimeSlice records)")
    p.add_argument("--knowledge", required=True, help="Path to step2 knowledge.jsonl")
    p.add_argument("--output-dir", required=True, help="Output directory")
    p.add_argument("--tenant", default="locomo_bench")
    p.add_argument("--user-prefix", default="locomo_user_")
    p.add_argument("--memory-domain", default="dialog")
    p.add_argument("--source-id", default="locomo_dialog")
    args = p.parse_args()

    events_raw = _load_jsonl(Path(args.events))
    knowledge_raw = _load_jsonl(Path(args.knowledge))
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    graph_rows, index_rows = build_tkg_graph_and_index_rows(
        events_raw=events_raw,
        knowledge_raw=knowledge_raw,
        tenant=str(args.tenant),
        user_prefix=str(args.user_prefix),
        memory_domain=str(args.memory_domain),
        source_id=str(args.source_id),
    )

    graphs_path = out_dir / "tkg_graph_upserts.jsonl"
    index_path = out_dir / "tkg_utterance_index_entries.jsonl"
    _dump_jsonl(graphs_path, graph_rows)
    _dump_jsonl(index_path, index_rows)
    print(f"✓ wrote graphs -> {graphs_path} ({len(graph_rows)} samples)")
    print(f"✓ wrote utterance index entries -> {index_path} ({len(index_rows)} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
