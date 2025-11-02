#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from typing import Any, Dict

from modules.memory.tools.eval import HttpService, load_dataset, evaluate, scan_weights


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate search quality and scan modality weights")
    ap.add_argument("dataset", help="Path to JSONL dataset (query + gold_ids)")
    ap.add_argument("--base-url", dest="base_url", default="http://127.0.0.1:8000", help="Memory API base URL")
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--scan", action="store_true", help="Run weight scanning instead of single eval")
    ap.add_argument("--grid", default="default", help="Grid preset: default|focused or JSON string of list")
    ap.add_argument("--out", default=".artifacts/eval_report.json", help="Output report path")
    args = ap.parse_args()

    svc = HttpService(args.base_url)
    data = load_dataset(args.dataset)
    if not data:
        raise SystemExit("Empty dataset; please provide JSONL with {query,gold_ids}")

    if args.scan:
        if args.grid == "default":
            grids = [
                {"text": 1.0, "clip_image": 0.8},
                {"text": 1.0, "clip_image": 1.0},
                {"text": 0.9, "clip_image": 1.1},
                {"text": 0.8, "clip_image": 1.2},
            ]
        elif args.grid == "focused":
            grids = [
                {"text": 1.0, "clip_image": 0.85},
                {"text": 0.95, "clip_image": 0.9},
                {"text": 1.05, "clip_image": 0.8},
            ]
        else:
            try:
                grids = json.loads(args.grid)
            except Exception:
                raise SystemExit("Invalid --grid; use preset or JSON string of list")
        report = scan_weights(svc, data, topk=args.topk, grids=grids)
    else:
        report = evaluate(svc, data, topk=args.topk)

    # write
    import os
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Report written: {args.out}")


if __name__ == "__main__":
    main()

