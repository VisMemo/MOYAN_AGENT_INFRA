"""Test that semantic-only ingestions (no detections) still produce events."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Tuple

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.ops import videograph as vg_mod


class _GraphCapture:
    def __init__(self) -> None:
        self.calls: List[Tuple[Any, Any]] = []

    async def graph_upsert_v0(self, req, *, tenant_id=None):  # type: ignore[no-untyped-def]
        self.calls.append((req, tenant_id))


async def test_semantic_only_creates_events_without_detections(mock_memory_adapter) -> None:
    """When there are no detections but semantic_objects exist, events should still be created."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "semantic-only-tenant"},
        "video_path": "semantic_only.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "semantic_only.mp4#0",
                    "source_id": "semantic_only.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
                {
                    "index": 1,
                    "segment_id": "semantic_only.mp4#1",
                    "source_id": "semantic_only.mp4",
                    "start": 10.0,
                    "end": 20.0,
                },
            ],
            "sample_fps": 1.0,
        },
        # No detections - empty
        "detections": {},
        # No clusters
        "clusters": [],
        # No scene labels
        "scene_labels": [],
        # But we have rich semantic descriptions from LLM
        "semantic_objects": [
            {
                "text": "A person enters the room and waves",
                "start": 1.0,
                "end": 5.0,
                "clip_id": 0,
                "place": "office",
            },
            {
                "text": "The person sits down at the desk",
                "start": 12.0,
                "end": 18.0,
                "clip_id": 1,
                "place": "office",
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    # Check diagnostics
    diag = ctx.get("_diag", {})
    events_synthesized = diag.get("events_synthesized", 0)
    
    # Should have created events from semantic_objects even without detections
    assert events_synthesized >= 2, f"Expected at least 2 events, got {events_synthesized}"

    # Check that events were actually added to the graph upsert
    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls, "graph_upsert_v0 should be invoked"
    
    req, tenant = graph_capture.calls[0]
    assert tenant == "semantic-only-tenant"
    
    # Verify events exist
    summaries = [ev.summary for ev in req.events]  # type: ignore[attr-defined]
    assert len(summaries) >= 2, f"Expected at least 2 events in graph, got {len(summaries)}"
    assert "A person enters the room and waves" in summaries
    assert "The person sits down at the desk" in summaries
    
    # Verify all events have source="llm"
    sources = [ev.source for ev in req.events]  # type: ignore[attr-defined]
    assert all(s == "llm" for s in sources), f"All events should have source='llm', got {sources}"
    
    # Verify SUMMARIZES edges exist
    rels = {(edge.rel_type, edge.src_id, edge.dst_id) for edge in req.edges}  # type: ignore[attr-defined]
    summarizes = [rel for rel in rels if rel[0] == "SUMMARIZES"]
    assert len(summarizes) >= 2, f"Expected at least 2 SUMMARIZES edges, got {len(summarizes)}"

    # Verify place nodes and OCCURS_AT edges from semantic places
    place_ids = {p.id for p in req.places}  # type: ignore[attr-defined]
    assert "semantic-only-tenant::office" in place_ids
    occurs_at = [rel for rel in rels if rel[0] == "OCCURS_AT" and rel[2] == "semantic-only-tenant::office"]
    assert occurs_at, "Expected OCCURS_AT edges pointing to semantic place"


async def test_zero_second_start_time_preserved(mock_memory_adapter) -> None:
    """Events starting at exactly 0.0 seconds should preserve their timing metadata."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "zero-start-tenant"},
        "video_path": "zero_start.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "zero_start.mp4#0",
                    "source_id": "zero_start.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
            ],
            "sample_fps": 1.0,
        },
        "detections": {},
        "clusters": [],
        "scene_labels": [],
        # Semantic object with start=0.0 (beginning of clip)
        "semantic_objects": [
            {
                "text": "Video begins with a title card",
                "start": 0.0,  # This should NOT be treated as falsy
                "end": 3.0,
                "clip_id": 0,
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls

    req, _ = graph_capture.calls[0]
    events = list(req.events)  # type: ignore[attr-defined]
    assert len(events) >= 1, "Should have at least one event"

    # Find our event
    title_event = next((ev for ev in events if "title card" in ev.summary), None)
    assert title_event is not None, "Event with 'title card' should exist"

    # The critical check: t_abs_start should NOT be None
    # It should be derived from start=0.0
    assert title_event.t_abs_start is not None, (
        "Event with start=0.0 should have t_abs_start set, not None. "
        "This regression drops valid zero-second start times."
    )


async def test_zero_importance_preserved(mock_memory_adapter) -> None:
    """Events with importance=0.0 should preserve that value, not replace with 0.5."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "zero-importance-tenant"},
        "video_path": "zero_importance.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "zero_importance.mp4#0",
                    "source_id": "zero_importance.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
            ],
            "sample_fps": 1.0,
        },
        "detections": {},
        "clusters": [],
        "scene_labels": [],
        # Semantic object with intentionally low importance
        "semantic_objects": [
            {
                "text": "Background noise, not important",
                "start": 1.0,
                "end": 3.0,
                "clip_id": 0,
                "importance": 0.0,  # This should NOT be replaced with 0.5
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls

    req, _ = graph_capture.calls[0]
    events = list(req.events)  # type: ignore[attr-defined]
    assert len(events) >= 1

    # Find our event
    noise_event = next((ev for ev in events if "Background noise" in ev.summary), None)
    assert noise_event is not None

    # Critical: importance should be 0.0, NOT 0.5
    assert noise_event.importance == 0.0, (
        f"Expected importance=0.0, got {noise_event.importance}. "
        "This regression replaces valid 0.0 importance with 0.5."
    )


async def test_mixed_detection_and_semantic_events(mock_memory_adapter) -> None:
    """When both detections and semantic_objects exist, detection events should be enhanced."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "mixed-tenant"},
        "video_path": "mixed.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "mixed.mp4#0",
                    "source_id": "mixed.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
            ],
            "sample_fps": 1.0,
        },
        # Has detection
        "detections": {
            "face": [
                {
                    "id": "face_1",
                    "clip_id": 0,
                    "segment_id": "mixed.mp4#0",
                    "timestamp": 2.0,
                    "model": "face_detect",
                    "score": 0.9,
                }
            ]
        },
        "clusters": [],
        "scene_labels": [],
        # Also has semantic description
        "semantic_objects": [
            {
                "text": "Alice smiles at the camera",
                "start": 1.0,
                "end": 5.0,
                "clip_id": 0,
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls
    
    req, _ = graph_capture.calls[0]
    summaries = [ev.summary for ev in req.events]  # type: ignore[attr-defined]
    
    # Should have one event with LLM-enhanced summary
    assert len(summaries) >= 1
    # The semantic description should replace/enhance the detection summary
    assert "Alice smiles at the camera" in summaries


async def test_mixed_video_preserves_semantic_only_clips(mock_memory_adapter) -> None:
    """Mixed videos: clips with detections AND clips with only semantic should both produce events.
    
    This is a critical regression test: previously semantic objects for clips without
    detections were silently dropped when any other clip had detections.
    """
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "mixed-video-tenant"},
        "video_path": "mixed_video.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "mixed_video.mp4#0",
                    "source_id": "mixed_video.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
                {
                    "index": 1,
                    "segment_id": "mixed_video.mp4#1",
                    "source_id": "mixed_video.mp4",
                    "start": 10.0,
                    "end": 20.0,
                },
                {
                    "index": 2,
                    "segment_id": "mixed_video.mp4#2",
                    "source_id": "mixed_video.mp4",
                    "start": 20.0,
                    "end": 30.0,
                },
            ],
            "sample_fps": 1.0,
        },
        # Only clip 0 has detections
        "detections": {
            "face": [
                {
                    "id": "face_1",
                    "clip_id": 0,
                    "segment_id": "mixed_video.mp4#0",
                    "timestamp": 2.0,
                    "model": "face_detect",
                    "score": 0.9,
                }
            ]
        },
        "clusters": [],
        "scene_labels": [],
        # Semantic objects for ALL clips - clips 1 and 2 have no detections
        "semantic_objects": [
            {
                "text": "Person appears in frame",
                "start": 1.0,
                "end": 5.0,
                "clip_id": 0,
            },
            {
                "text": "Empty room with sunlight streaming through window",
                "start": 11.0,
                "end": 18.0,
                "clip_id": 1,  # NO DETECTIONS for this clip
            },
            {
                "text": "Cat walks across the floor",
                "start": 22.0,
                "end": 28.0,
                "clip_id": 2,  # NO DETECTIONS for this clip
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls

    req, _ = graph_capture.calls[0]
    summaries = [ev.summary for ev in req.events]  # type: ignore[attr-defined]

    # CRITICAL: Should have events for ALL 3 clips, not just clip 0
    assert len(summaries) >= 3, (
        f"Expected at least 3 events (one per clip), got {len(summaries)}. "
        "This regression drops semantic-only clips when any detection exists."
    )

    # Verify each semantic description is present
    assert any("Person appears" in s for s in summaries), (
        "Clip 0 semantic should be merged into detection event"
    )
    assert any("Empty room" in s for s in summaries), (
        "Clip 1 semantic-only event should be created (this is the regression!)"
    )
    assert any("Cat walks" in s for s in summaries), (
        "Clip 2 semantic-only event should be created (this is the regression!)"
    )


async def test_mixed_video_next_event_order_and_edge_weights(mock_memory_adapter) -> None:
    """Semantic-only clip before a detection clip should preserve chronological NEXT_EVENT order, and edge weights should persist."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "mixed-order-tenant"},
        "video_path": "ordered.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "ordered.mp4#0",
                    "source_id": "ordered.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
                {
                    "index": 1,
                    "segment_id": "ordered.mp4#1",
                    "source_id": "ordered.mp4",
                    "start": 10.0,
                    "end": 20.0,
                },
            ],
            "sample_fps": 1.0,
        },
        # Clip 1 has a detection; clip 0 has only semantic
        "detections": {
            "face": [
                {
                    "id": "face_1",
                    "clip_id": 1,
                    "segment_id": "ordered.mp4#1",
                    "timestamp": 12.0,
                    "model": "face_detect",
                    "score": 0.9,
                }
            ]
        },
        "clusters": [],
        "scene_labels": [],
        "semantic_objects": [
            {
                "text": "Opening title card",
                "start": 0.0,
                "end": 2.0,
                "clip_id": 0,  # semantic-only clip at the start
            },
            {
                "text": "Person looks at camera",
                "start": 12.0,
                "end": 15.0,
                "clip_id": 1,  # will merge with detection clip
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls

    req, _ = graph_capture.calls[0]
    edges = list(req.edges)  # type: ignore[attr-defined]

    # Check NEXT_EVENT order: semantic clip0 should precede detection clip1
    next_edges = [e for e in edges if e.rel_type == "NEXT_EVENT"]
    assert len(next_edges) == 1, "Expected one NEXT_EVENT edge"
    # Find event ids for clip0 and clip1
    event_ids_by_summary = {ev.summary: ev.id for ev in req.events}  # type: ignore[attr-defined]
    ev0 = event_ids_by_summary.get("Opening title card")
    ev1 = event_ids_by_summary.get("Person looks at camera")
    assert ev0 and ev1, "Both semantic-only and detection+semantic events should exist"
    assert next_edges[0].src_id == ev0 and next_edges[0].dst_id == ev1, (
        "NEXT_EVENT should preserve chronological order (clip0 -> clip1)"
    )

    # Edge weights from synthesizer should be preserved (e.g., SUMMARIZES weight=1.0 or INVOLVES=importance)
    assert any(e.weight is not None for e in edges if e.rel_type in {"SUMMARIZES", "INVOLVES"}), (
        "Edge weights from synthesizer should be preserved"
    )


async def test_semantic_only_without_timestamps_keeps_clip_order(mock_memory_adapter) -> None:
    """Semantic-only events without start/end timestamps should still follow clip order in NEXT_EVENT."""
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {"tenant_id": "no-ts-tenant"},
        "video_path": "no_ts.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "no_ts.mp4#0",
                    "source_id": "no_ts.mp4",
                    "start": 0.0,
                    "end": 10.0,
                },
                {
                    "index": 1,
                    "segment_id": "no_ts.mp4#1",
                    "source_id": "no_ts.mp4",
                    "start": 10.0,
                    "end": 20.0,
                },
            ],
            "sample_fps": 1.0,
        },
        # No detections, only semantic objects without explicit timestamps for clip0/clip1
        "detections": {},
        "clusters": [],
        "scene_labels": [],
        "semantic_objects": [
            {
                "text": "First clip description",
                "clip_id": 0,
                # no start/end
            },
            {
                "text": "Second clip description",
                "clip_id": 1,
                # no start/end
            },
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls

    req, _ = graph_capture.calls[0]
    edges = list(req.edges)  # type: ignore[attr-defined]

    next_edges = [e for e in edges if e.rel_type == "NEXT_EVENT"]
    assert len(next_edges) == 1

    ids_by_summary = {ev.summary: ev.id for ev in req.events}  # type: ignore[attr-defined]
    ev0 = ids_by_summary["First clip description"]
    ev1 = ids_by_summary["Second clip description"]

    assert next_edges[0].src_id == ev0 and next_edges[0].dst_id == ev1, (
        "NEXT_EVENT should follow clip order even when timestamps are missing"
    )
