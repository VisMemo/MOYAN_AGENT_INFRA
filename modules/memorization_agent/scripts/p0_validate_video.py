from __future__ import annotations

"""
P0 验证脚本：在单个视频上执行 probe→slice→vision→audio(可选)→fusion→build_graph，
并用 VideoGraphMapper 统计映射后的关键边数量（appears_in/co_occurs/said_by）。

注：不调用 write_memory，不依赖后端存储；结果写入 Experiment/.artifacts/p0_validate。
"""

import argparse
import json
import os
from typing import Any, Dict, List

from modules.memorization_agent.application.config import (
    load_memorization_config,
    build_routing_ctx,
)
from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


def run_one(video_path: str, refresh_faces: bool = False) -> Dict[str, Any]:
    cfg = load_memorization_config(None)
    rctx = build_routing_ctx(cfg, video_path)

    # pipeline context
    ctx: Dict[str, Any] = {
        "video_path": video_path,
        "routing_ctx": {**rctx, **({"refresh_faces": True} if refresh_faces else {})},
    }

    # sequential steps until build_graph
    steps.step_probe(ctx)
    steps.step_slice(ctx)
    steps.step_vision(ctx)
    # audio is optional; will return {} if disabled
    steps.step_audio(ctx)
    steps.step_fusion(ctx)
    steps.step_build_graph(ctx)

    # map VG to memory model to inspect relationship edges
    vg = ctx.get("vg")
    mapper = VideoGraphMapper()
    defaults = {
        k: v
        for k, v in {
            "user_id": rctx.get("user_id"),
            "memory_domain": rctx.get("memory_domain"),
            "run_id": rctx.get("run_id"),
        }.items()
        if v is not None
    }
    entries, edges = mapper.map(vg, defaults=defaults)

    # summarize
    nodes = getattr(vg, "nodes", {}) or {}
    by_type: Dict[str, int] = {}
    for _nid, n in nodes.items():
        t = getattr(n, "type", None)
        by_type[t] = by_type.get(t, 0) + 1

    rels: Dict[str, int] = {}
    for e in edges:
        rels[e.rel_type] = rels.get(e.rel_type, 0) + 1

    out = {
        "video": video_path,
        "segments": len((ctx.get("slice", {}) or {}).get("segments") or []),
        "vg_nodes": len(nodes),
        "vg_by_type": by_type,
        "edges_by_rel": rels,
    }
    return out


def main():
    ap = argparse.ArgumentParser(description="P0 validation on a single video")
    ap.add_argument("video", help="Path to a video file")
    ap.add_argument("--refresh-faces", action="store_true", help="Bust faces cache for this run")
    args = ap.parse_args()

    res = run_one(args.video, refresh_faces=bool(args.refresh_faces))
    print("[P0] Summary:", json.dumps(res, ensure_ascii=False, indent=2))
    # write artifacts
    os.makedirs("Experiment/.artifacts/p0_validate", exist_ok=True)
    base = os.path.splitext(os.path.basename(args.video))[0]
    with open(f"Experiment/.artifacts/p0_validate/{base}_summary.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(f"[P0] Wrote Experiment/.artifacts/p0_validate/{base}_summary.json")


if __name__ == "__main__":
    main()
