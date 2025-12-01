"""Ingest a video into Graph v0.1 (MediaSegment + NEXT_SEGMENT) via Memory API.

Usage:
  python scripts/graph_v0_ingest_video.py \
    --video demo/data/bedroom_01.mp4 \
    --tenant t1 \
    --api http://127.0.0.1:8001 \
    --window 4.0

Notes:
  - Requires Memory API running with Neo4j configured.
  - Only writes MediaSegment + NEXT_SEGMENT (no evidence/entities). Intended as a smoke test.
"""
from __future__ import annotations

import argparse
import os
import sys
import uuid
from math import ceil
from typing import List

import requests

from modules.memorization_agent.ops import video_processing
from modules.memory.contracts.graph_models import GraphEdge, GraphUpsertRequest, MediaSegment


def build_segments(video_path: str, tenant: str, window: float) -> tuple[List[MediaSegment], List[GraphEdge]]:
    info = video_processing.get_video_info(video_path)
    duration = float(info.get("duration") or 0.0)
    if duration <= 0:
        raise RuntimeError(f"failed to read duration for {video_path}")
    source_id = os.path.basename(video_path)
    n = max(1, ceil(duration / window))
    segments: List[MediaSegment] = []
    edges: List[GraphEdge] = []
    for i in range(n):
        start = i * window
        end = min(duration, (i + 1) * window)
        seg_id = str(uuid.uuid4())
        segments.append(
            MediaSegment(
                id=seg_id,
                tenant_id=tenant,
                source_id=source_id,
                t_media_start=start,
                t_media_end=end,
                has_physical_time=False,
                time_origin="media",
                modality="video",
            )
        )
        if i > 0:
            edges.append(
                GraphEdge(
                    src_id=segments[i - 1].id,
                    dst_id=seg_id,
                    rel_type="NEXT_SEGMENT",
                    tenant_id=tenant,
                )
            )
    return segments, edges


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest video as MediaSegment graph v0.1")
    ap.add_argument("--video", required=True, help="Path to video file")
    ap.add_argument("--tenant", required=True, help="Tenant ID (X-Tenant-ID)")
    ap.add_argument("--api", default="http://127.0.0.1:8001", help="Memory API base URL")
    ap.add_argument("--window", type=float, default=4.0, help="Segment window seconds")
    args = ap.parse_args()

    segments, edges = build_segments(args.video, args.tenant, args.window)
    req = GraphUpsertRequest(segments=segments, edges=edges)
    payload = req.model_dump()

    url = args.api.rstrip("/") + "/graph/v0/upsert"
    resp = requests.post(url, json=payload, headers={"X-Tenant-ID": args.tenant})
    if resp.status_code != 200:
        sys.stderr.write(f"upsert failed: {resp.status_code} {resp.text}\n")
        return 1
    print(f"upsert ok: {len(segments)} segments, {len(edges)} edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
