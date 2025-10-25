from __future__ import annotations

"""
Rollback auto-applied merge patches using Memory API audit versions.

Usage examples:
  - From a summary JSON written by e2e_minimal_demo (--summary-out):
      PYTHONPATH=MOYAN_Agent_Infra:. python3 MOYAN_Agent_Infra/modules/memorization_agent/scripts/rollback_auto_merge.py \
          --from-summary out/summary.json --mode http --base-url http://127.0.0.1:8000

  - Rollback a single version id:
      PYTHONPATH=MOYAN_Agent_Infra:. python3 MOYAN_Agent_Infra/modules/memorization_agent/scripts/rollback_auto_merge.py \
          --version v-UPDATE-<id> --mode local

Notes:
  - Requires Memory API exposing /rollback (already added) or local service import.
  - Safe: if version not found/unsupported, reports error per item and exits non-zero.
"""

import argparse
import json
import os
from typing import List

from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter


def main() -> None:
    ap = argparse.ArgumentParser(description="Rollback auto-merge versions")
    ap.add_argument("--from-summary", default=None, help="Path to summary.json from e2e run (contains applied_versions)")
    ap.add_argument("--version", action="append", help="Version id(s) to rollback; can be repeated", default=None)
    ap.add_argument("--mode", choices=["local", "http"], default="local")
    ap.add_argument("--base-url", default=os.getenv("MEMORY_BASE_URL", "http://127.0.0.1:8000"))
    args = ap.parse_args()

    versions: List[str] = []
    if args.from_summary:
        with open(args.from_summary, "r", encoding="utf-8") as f:
            data = json.load(f)
        # try fetch from top-level applied_versions or report.write_memory.applied_versions
        av = data.get("applied_versions")
        if isinstance(av, list):
            versions.extend([str(x) for x in av])
        # legacy path: results.write_memory.applied_versions
        rv = (data.get("results") or {}).get("write_memory") if isinstance(data.get("results"), dict) else None
        if isinstance(rv, dict) and isinstance(rv.get("applied_versions"), list):
            versions.extend([str(x) for x in rv.get("applied_versions")])
    if args.version:
        versions.extend(args.version)
    versions = [v for v in versions if v]
    if not versions:
        raise SystemExit("No versions provided (use --from-summary or --version)")

    adapter = MemoryAdapter(mode=args.mode, base_url=args.base_url)
    failures = 0
    for v in versions:
        resp = asyncio_run(adapter.rollback_version(v))
        ok = bool(resp.get("ok")) if isinstance(resp, dict) else False
        print(f"rollback {v}: {'OK' if ok else 'FAILED'}{'' if ok else ' - ' + str(resp)}")
        if not ok:
            failures += 1
    if failures:
        raise SystemExit(f"{failures} rollback(s) failed")


def asyncio_run(coro):
    try:
        import asyncio
        return asyncio.run(coro)
    except RuntimeError:
        # already running loop (unlikely for script), fallback
        loop = asyncio.get_event_loop()
        return loop.run_until_complete(coro)


if __name__ == "__main__":
    main()

