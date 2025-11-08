#!/usr/bin/env python3
from __future__ import annotations

"""
Estimate storage/DB capacity from demo/.artifacts backend memorization snapshots.

Usage:
  python scripts/capacity_from_artifacts.py \
    --artifacts demo/.artifacts/backend/memorization \
    --video-seconds 2000 \
    --max-vectors 1000000 \
    --max-edges 10000000 \
    --max-disk-gb 100

Outputs a JSON summary with:
  - counts per modality, vector bytes, approximate graph bytes, image payload size
  - per-second rates (derived from --video-seconds)
  - capacity projection: max video seconds under each constraint

Notes/assumptions:
  - Vector counts approximated from snapshot node types:
      text_vectors   ~ episodic node count
      clip_image_vec ~ img node count (1 per image)
      face_vectors   ~ img node count (1 per image)  [configurable]
      audio_vectors  ~ voice node count (1 per voice)
  - Vector dims read from modules/memory/config/memory.config.yaml if present; else defaults:
      text=768, clip_image=512, face=512, audio=192
  - Image payload size approximated from base64 length in snapshot nodes (label field) when type=='img'.
  - Graph bytes is a heuristic: node≈200B, edge≈100B (configurable via flags).
  - If multiple runs exist, the first snapshot found is used unless --job is specified.
"""

import argparse
import base64
import glob
import json
import os
from collections import Counter
from typing import Any, Dict


def _load_yaml(path: str) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def _guess_dims_from_config(repo_root: str) -> Dict[str, int]:
    cfg_path = os.path.join(repo_root, "modules", "memory", "config", "memory.config.yaml")
    cfg = _load_yaml(cfg_path)
    emb = (((cfg.get("memory", {}) or {}).get("vector_store", {}) or {}).get("embedding", {}) or {})
    dims = {
        "text": int(emb.get("dim") or 768),
        "clip_image": int(((emb.get("clip_image") or {}).get("dim") or ((emb.get("image") or {}).get("dim") or 512))),
        "face": int(((emb.get("face") or {}).get("dim") or 512)),
        "audio": int(((emb.get("audio") or {}).get("dim") or 192)),
    }
    return dims


def _pick_snapshot(artifacts_dir: str, job: str | None) -> str:
    snaps = sorted(glob.glob(os.path.join(artifacts_dir, "snapshots", "*_*.json")))
    if not snaps:
        raise SystemExit(f"no snapshots found under {artifacts_dir}/snapshots")
    if job:
        for p in snaps:
            if os.path.basename(p).startswith(job + "_"):
                return p
        raise SystemExit(f"no snapshot for job {job} under {artifacts_dir}/snapshots")
    return snaps[0]


def _approx_image_payload_bytes(node: Dict[str, Any]) -> int:
    # snapshot stores base64 in 'label' for img nodes
    try:
        if node.get("type") != "img":
            return 0
        s = node.get("label")
        if not isinstance(s, str) or not s:
            return 0
        # approximate raw bytes from base64 length
        # (len * 3/4), subtract header if present (data:image/...;base64,)
        prefix = "data:image"
        if s.startswith(prefix):
            s = s.split(",", 1)[1] if "," in s else ""
        n = len(s)
        if n == 0:
            return 0
        return int(n * 3 / 4)
    except Exception:
        return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default="demo/.artifacts/backend/memorization")
    ap.add_argument("--job", help="job id to pick snapshot", default=None)
    ap.add_argument("--video-seconds", type=float, default=2000.0)
    # vector per image toggles
    ap.add_argument("--face-per-img", type=float, default=1.0)
    ap.add_argument("--clip-per-img", type=float, default=1.0)
    # graph size heuristics
    ap.add_argument("--bytes-per-node", type=int, default=200)
    ap.add_argument("--bytes-per-edge", type=int, default=100)
    # capacity constraints
    ap.add_argument("--max-vectors", type=float, default=1_000_000)
    ap.add_argument("--max-edges", type=float, default=10_000_000)
    ap.add_argument("--max-disk-gb", type=float, default=100.0)
    args = ap.parse_args()

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    dims = _guess_dims_from_config(repo_root)

    snap_path = _pick_snapshot(args.artifacts, args.job)
    snap = json.load(open(snap_path, "r"))
    nodes = snap.get("nodes") or []
    edges = snap.get("edges") or []
    types = Counter(n.get("type") for n in nodes)

    # Approximate vector counts by modality
    episodic = int(types.get("episodic", 0))
    semantic = int(types.get("semantic", 0))
    img = int(types.get("img", 0))
    voice = int(types.get("voice", 0))
    # Text vectors include both episodic and semantic textual entries
    text_vectors = episodic + semantic
    clip_vectors = int(img * max(0.0, args.clip_per_img))
    face_vectors = int(img * max(0.0, args.face_per_img))
    audio_vectors = voice
    vector_counts = {
        "text": text_vectors,
        "clip_image": clip_vectors,
        "face": face_vectors,
        "audio": audio_vectors,
    }
    vector_bytes = {
        k: int(v * dims.get(k, 0) * 4) for k, v in vector_counts.items()
    }
    vector_bytes_total = int(sum(vector_bytes.values()))

    # Approximate image payload bytes from snapshot (base64)
    img_payload = int(sum(_approx_image_payload_bytes(n) for n in nodes))

    # Approximate graph footprint
    graph_bytes = int(len(nodes) * args.bytes_per_node + len(edges) * args.bytes_per_edge)

    # Totals and per-second rates (based on provided video length)
    video_seconds = max(1.0, float(args.video_seconds))
    total_disk_bytes = vector_bytes_total + img_payload + graph_bytes
    per_sec = {
        "vectors": sum(vector_counts.values()) / video_seconds,
        "edges": len(edges) / video_seconds,
        "disk_bytes": total_disk_bytes / video_seconds,
    }

    # Capacity projection
    max_disk_bytes = float(args.max_disk_gb) * (1024 ** 3)
    cap_seconds = {}
    if per_sec["vectors"] > 0:
        cap_seconds["by_vectors"] = float(args.max_vectors) / per_sec["vectors"]
    else:
        cap_seconds["by_vectors"] = float("inf")
    if per_sec["edges"] > 0:
        cap_seconds["by_edges"] = float(args.max_edges) / per_sec["edges"]
    else:
        cap_seconds["by_edges"] = float("inf")
    if per_sec["disk_bytes"] > 0:
        cap_seconds["by_disk"] = max_disk_bytes / per_sec["disk_bytes"]
    else:
        cap_seconds["by_disk"] = float("inf")
    cap_seconds["bottleneck_seconds"] = min(cap_seconds.values())

    out = {
        "inputs": {
            "artifacts": args.artifacts,
            "snapshot": snap_path,
            "video_seconds": video_seconds,
            "dims": dims,
            "face_per_img": args.face_per_img,
            "clip_per_img": args.clip_per_img,
            "bytes_per_node": args.bytes_per_node,
            "bytes_per_edge": args.bytes_per_edge,
            "max_vectors": args.max_vectors,
            "max_edges": args.max_edges,
            "max_disk_gb": args.max_disk_gb,
        },
        "counts": {
            "nodes_total": len(nodes),
            "edges_total": len(edges),
            "node_types": dict(types),
            "vector_counts": vector_counts,
        },
        "storage_bytes": {
            "vectors": vector_bytes,
            "vectors_total": vector_bytes_total,
            "image_payload": img_payload,
            "graph_approx": graph_bytes,
            "total": total_disk_bytes,
        },
        "per_second": per_sec,
        "capacity_seconds": cap_seconds,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
