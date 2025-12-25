from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Tuple

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.domain.models import GraphEvidence
from modules.memorization_agent.domain.stable_ids import stable_utterance_id
from modules.memorization_agent.ops import videograph as vg_mod


class _GraphCapture:
    def __init__(self) -> None:
        self.calls: List[Tuple[Any, Any]] = []

    async def graph_upsert_v0(self, req, *, tenant_id=None):  # type: ignore[no-untyped-def]
        self.calls.append((req, tenant_id))


def test_graph_utterance_voice_edges_are_written(mock_memory_adapter) -> None:
    ctx: Dict[str, Any] = {
        "vg": vg_mod.VideoGraph(),
        "routing_ctx": {
            "tenant_id": "tenant-alpha",
            "user_id": ["user-1"],
            "memory_domain": "general",
            "run_id": "demo.mp4",
            "identity": {"enable": False},
        },
        "video_path": "demo.mp4",
        "slice": {
            "segments": [
                {
                    "index": 0,
                    "segment_id": "demo.mp4#0",
                    "source_id": "demo.mp4",
                    "start": 0.0,
                    "end": 5.0,
                    "frame_start": 0,
                    "frame_end": 9,
                }
            ],
            "sample_fps": 1.0,
        },
        "audio": {"asr_model_used": "whisper-v1"},
        "asr_memories": [
            {
                "text": "hello world",
                "clip_id": 0,
                "start": 1.0,
                "end": 2.0,
                "voice_id": "992",
            }
        ],
        "evidences": [
            GraphEvidence(
                id="voice_ev_1",
                segment_id="demo.mp4#0",
                source_id="demo.mp4",
                algorithm="voice_processing",
                algorithm_version="v1",
                confidence=0.9,
                modality="audio",
                embedding=(0.1, 0.2),
                bbox=None,
                offset_in_segment=1.0,
                text="hello world",
                subtype="voice",
                extras={"voice_tag": "voice_992", "start_time": 1.0, "end_time": 2.0},
            )
        ],
        "memory_adapter": mock_memory_adapter,
        "memory_client": _GraphCapture(),
    }

    ok, _ = asyncio.run(steps.step_write_memory(ctx))
    assert ok is True

    graph_capture: _GraphCapture = ctx["memory_client"]  # type: ignore[assignment]
    assert graph_capture.calls, "graph_upsert_v0 should be invoked"
    req, _ = graph_capture.calls[0]

    expected_utt_id = stable_utterance_id(
        source_id="demo.mp4",
        segment_id="demo.mp4#0",
        speaker_track_id="voice_992",
        t_start=1.0,
        t_end=2.0,
        raw_text="hello world",
    )

    voice_evidence = next(ev for ev in req.evidences if ev.id == "voice_ev_1")  # type: ignore[attr-defined]
    assert voice_evidence.utterance_id == expected_utt_id

    rels = {(edge.rel_type, edge.src_id, edge.dst_id, edge.src_type, edge.dst_type) for edge in req.edges}  # type: ignore[attr-defined]
    assert ("SUPPORTED_BY", expected_utt_id, "voice_ev_1", "UtteranceEvidence", "Evidence") in rels
