"""Run a stubbed end-to-end pipeline for a video and print graph results.

- Uses lightweight fake detections/clusters (no heavy models).
- Writes MediaSegment/NEXT_SEGMENT + Evidence + Entity via Memory Graph v0.1 API.
- Prints entity timeline for a target entity.

Usage:
  PYTHONPATH=. python scripts/run_pipeline_stub.py \
    --video demo/data/bedroom_01.mp4 \
    --tenant t1 \
    --api http://127.0.0.1:8002 \
    --entity person_1
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any, Dict

from modules.memorization_agent.application import pipeline_steps as p
from modules.memorization_agent.ops import videograph as vg_mod


def run_stub(video_path: str, tenant: str, api: str, entity_id: str) -> int:
    ctx: Dict[str, Any] = {
        "video_path": video_path,
        "routing_ctx": {"tenant_id": tenant, "user_id": tenant, "memory_domain": "demo"},
        "memory_api_url": api,
    }
    p.step_probe(ctx)
    p.step_slice(ctx)
    ctx["vg"] = vg_mod.VideoGraph()
    # Fake detections and clusters
    ctx["detections"] = {
        "object": [
            {"id": "obj_0", "clip_id": 0, "label": "sofa", "score": 0.95},
            {"id": "obj_1", "clip_id": 1, "label": "table", "score": 0.9},
        ],
        "face": [
            {"id": "face_0", "clip_id": 0, "score": 0.92},
        ],
    }
    ctx["clusters"] = [
        {"id": entity_id, "type": "PERSON", "label": entity_id, "evidence_ids": ["face_0"], "score": 0.9},
    ]
    asyncio.run(p.step_write_memory(ctx))
    return 0


def fetch_timeline(api: str, tenant: str, entity_id: str) -> None:
    import requests

    url = f"{api.rstrip('/')}/graph/v0/entities/{entity_id}/timeline"
    resp = requests.get(url, headers={"X-Tenant-ID": tenant}, timeout=10)
    print(resp.text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--api", default="http://127.0.0.1:8002")
    ap.add_argument("--entity", default="person_1")
    args = ap.parse_args()
    rc = run_stub(args.video, args.tenant, args.api, args.entity)
    fetch_timeline(args.api, args.tenant, args.entity)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
