"""Run the full memorization pipeline for a video and write graph v0.1 data.

This script runs the default pipeline steps sequentially (no orchestrator DAG)
and writes graph v0.1 via Memory API.
It assumes Memory API is running and accessible, and heavy models may be invoked (vision/audio).

Usage:
  PYTHONPATH=. python scripts/run_pipeline_full.py \
    --video demo/data/bedroom_01.mp4 \
    --tenant t1 \
    --api http://127.0.0.1:8002 \
    --entity person_1

Notes:
  - This may load heavy models (YOLO/ASR/etc.) depending on enabled operators.
  - Ensure GPU/weights available or adjust routing_ctx to disable heavy steps.
"""
from __future__ import annotations

import argparse
import asyncio
from typing import Any, Dict

from modules.memorization_agent.application import pipeline_steps as p
from modules.memorization_agent.api.graph_client import GraphApiClient


async def main_async(video_path: str, tenant: str, api: str, entity_id: str):
    ctx: Dict[str, Any] = {
        "video_path": video_path,
        "routing_ctx": {
            "tenant_id": tenant,
            "user_id": tenant,
            "memory_domain": "demo",
        },
        "memory_api_url": api,
        "memory_client": GraphApiClient(api_base=api, tenant_id=tenant),
    }

    # sequential pipeline
    p.step_probe(ctx)
    p.step_slice(ctx)
    ctx["vision"] = p.step_vision(ctx)
    ctx["audio"] = p.step_audio(ctx)
    p.step_fusion(ctx)
    p.step_build_graph(ctx)

    await p.step_write_memory(ctx)
    rep = p.step_report(ctx)
    print({"ok": True, "report": rep})

    # fetch entity timeline
    import requests

    url = f"{api.rstrip('/')}/graph/v0/entities/{entity_id}/timeline"
    r = requests.get(url, headers={"X-Tenant-ID": tenant}, timeout=20)
    print("timeline:", r.text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--api", default="http://127.0.0.1:8002")
    ap.add_argument("--entity", default="person_1")
    args = ap.parse_args()
    asyncio.run(main_async(args.video, args.tenant, args.api, args.entity))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
