#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import requests

# Ensure repo root is importable when running as a script.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _post_json(url: str, headers: Dict[str, str], payload: Dict[str, Any], *, timeout: int = 120) -> None:
    resp = requests.post(url, headers=headers, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), timeout=timeout)
    resp.raise_for_status()


def main() -> int:
    # Bypass proxies for localhost.
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"

    p = argparse.ArgumentParser(description="Benchmark V2 Step4: import TKG graph + utterance index into Memory API.")
    p.add_argument("--graphs", required=True, help="Path to tkg_graph_upserts.jsonl")
    p.add_argument("--utterance-index", required=True, help="Path to tkg_utterance_index_entries.jsonl")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--tenant", default="locomo_bench")
    p.add_argument("--api-key", default=None)
    args = p.parse_args()

    graphs = _load_jsonl(Path(args.graphs))
    idx_entries = _load_jsonl(Path(args.utterance_index))

    headers: Dict[str, str] = {"Content-Type": "application/json", "X-Tenant-ID": str(args.tenant)}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    # 1) Upsert TKG graph
    ok_graph = 0
    for g in graphs:
        _post_json(f"{args.base_url.rstrip('/')}/graph/v0/upsert", headers, g)
        ok_graph += 1
    print(f"✓ upserted TKG graphs: {ok_graph}/{len(graphs)}")

    # 2) Write utterance vector index entries for TKG retrieval
    batch = {"entries": idx_entries, "upsert": True, "return_id_map": False}
    _post_json(f"{args.base_url.rstrip('/')}/write", headers, batch)
    print(f"✓ wrote utterance index entries: {len(idx_entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
