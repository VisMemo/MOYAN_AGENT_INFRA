from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Tuple

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.ops import videograph as vg_mod


class _MemoryAdapterStub:
    async def write(self, entries, edges):  # type: ignore[no-untyped-def]
        return {"version": "v0"}

    async def link(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return {"ok": True}

    async def update(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return {"version": "v1"}

    def set_routing_headers(self, headers):  # type: ignore[no-untyped-def]
        pass


class _GraphCapture:
    def __init__(self) -> None:
        self.calls: List[Tuple[Any, Any]] = []

    async def graph_upsert_v0(self, req, *, tenant_id=None):  # type: ignore[no-untyped-def]
        self.calls.append((req, tenant_id))


def test_graph_ingestion_builds_events_places_and_edges() -> None:
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "tenant-alpha"},
        "video_path": "demo.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "demo.mp4#0",
                    "source_id": "demo.mp4",
                    "start": 0.0,
                    "end": 10.0,
                    "frame_start": 0,
                    "frame_end": 9,
                }
            ],
            "sample_fps": 1.0,
        },
        "detections": {
            "face": [
                {
                    "id": "face_det_1",
                    "clip_id": 0,
                    "segment_id": "demo.mp4#0",
                    "timestamp": 1.0,
                    "model": "face_cluster",
                }
            ]
        },
        "clusters": [
            {"id": "person_1", "type": "PERSON", "evidence_ids": ["face_det_1"], "score": 0.9}
        ],
        "scene_labels": [{"clip_id": 0, "label": "Living Room", "score": 0.95}],
        "semantic_objects": [
            {
                "text": "Person sits on the sofa",
                "start": 1.0,
                "end": 4.0,
                "clip_id": 0,  # Match via clip_id extraction from segment_id
                "time_source": "llm",
            }
        ],
        "memory_adapter": _MemoryAdapterStub(),
        "memory_client": _GraphCapture(),
    }

    ok, _ = asyncio.run(steps.step_write_memory(ctx))
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls, "graph_upsert_v0 should be invoked"
    req, tenant = graph_capture.calls[0]
    assert tenant == "tenant-alpha"

    summaries = [ev.summary for ev in req.events]  # type: ignore[attr-defined]
    assert "Person sits on the sofa" in summaries

    place_names = [pl.name for pl in req.places]  # type: ignore[attr-defined]
    assert "Living Room" in place_names

    rels = {(edge.rel_type, edge.src_id, edge.dst_id) for edge in req.edges}  # type: ignore[attr-defined]
    assert any(rel[0] == "SUMMARIZES" for rel in rels), "event should summarize a segment"
    assert any(rel[0] == "INVOLVES" for rel in rels), "event should involve an entity"
    assert any(rel[0] == "OCCURS_AT" for rel in rels), "event should occur at a place"

