import math
from typing import Any, Dict, List, Tuple

import pytest

hypothesis = pytest.importorskip("hypothesis")
HealthCheck = hypothesis.HealthCheck
given = hypothesis.given
settings = hypothesis.settings
st = hypothesis.strategies

from modules.memory import GraphUpsertRequest
from modules.memorization_agent.application.pipeline_steps import step_write_memory
from modules.memorization_agent.ops.videograph import VideoGraph


class DummyMemoryClient:
    def __init__(self):
        self.captured: Tuple[Any, Any] | None = None

    async def graph_upsert_v0(self, req, *, tenant_id=None):  # pragma: no cover - trivial
        self.captured = (req, tenant_id)


class DummyAdapter:
    def __init__(self, *args, **kwargs):
        pass

    def set_defaults(self, *_args, **_kwargs):
        return self

    def set_routing_headers(self, *_args, **_kwargs):
        return self

    async def write(self, entries, edges):
        return {"entries": entries, "edges": edges}


def _segment_specs() -> st.SearchStrategy[List[Tuple[float, float, str]]]:
    return st.lists(
        st.tuples(
            st.floats(min_value=0.0, max_value=30.0, allow_nan=False, allow_infinity=False),
            st.floats(min_value=0.1, max_value=12.0, allow_nan=False, allow_infinity=False),
            st.text(min_size=1, max_size=8),
        ),
        min_size=1,
        max_size=4,
    )


def _materialize_segments(specs: List[Tuple[float, float, str]]) -> List[Dict[str, Any]]:
    segments: List[Dict[str, Any]] = []
    cursor = 0
    for idx, (start, duration, source_tag) in enumerate(sorted(specs, key=lambda x: x[0])):
        end = start + max(duration, 0.05)
        frame_len = int(math.ceil(end - start) * 25)
        segments.append(
            {
                "segment_id": f"seg{idx}",
                "source_id": f"src_{abs(hash(source_tag)) % 997}",
                "start": float(start),
                "end": float(end),
                "index": idx,
                "frame_start": cursor,
                "frame_end": cursor + frame_len,
            }
        )
        cursor = segments[-1]["frame_end"] + 1
    return segments


def _detections_for_segments(segments: List[Dict[str, Any]], labels: List[str]) -> List[Dict[str, Any]]:
    detections: List[Dict[str, Any]] = []
    for i, label in enumerate(labels):
        seg = segments[i % len(segments)]
        detections.append(
            {
                "id": f"det{i}",
                "clip_id": seg["index"],
                "segment_id": seg["segment_id"],
                "score": float((len(label) % 10) / 10.0),
                "model": "yolo",
                "version": "v8",
                "text": label,
                "label": label,
            }
        )
    return detections


labels_strategy = st.lists(st.text(min_size=1, max_size=12), min_size=1, max_size=6)
text_nodes_strategy = st.lists(st.text(min_size=1, max_size=24), min_size=1, max_size=5)


@settings(max_examples=1, deadline=2000, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(segment_specs=_segment_specs(), labels=labels_strategy, text_nodes=text_nodes_strategy)
@pytest.mark.asyncio
async def test_graph_upsert_payload_fuzz_matches_contract(monkeypatch, segment_specs, labels, text_nodes):
    segments = _materialize_segments(segment_specs)
    detections = _detections_for_segments(segments, labels)
    clusters = [
        {"id": f"entity_{i}", "type": "PERSON", "evidence_ids": [det["id"]]}
        for i, det in enumerate(detections)
    ]

    vg = VideoGraph()
    for i, text in enumerate(text_nodes):
        seg = segments[i % len(segments)]
        vg.add_semantic_node({"contents": [text], "timestamp": float(seg["start"]), "clip_id": seg["index"]})

    ctx = {
        "vg": vg,
        "routing_ctx": {"tenant_id": "tenant-fuzz", "user_id": ["user-1"], "memory_domain": "md", "run_id": "run-fuzz"},
        "slice": {"segments": segments, "source_id": segments[0]["source_id"]},
        "detections": {"object": detections},
        "clusters": clusters,
        "memory_client": DummyMemoryClient(),
    }

    monkeypatch.setattr("modules.memorization_agent.application.pipeline_steps.MemoryAdapter", DummyAdapter)

    await step_write_memory(ctx)
    assert ctx["memory_client"].captured is not None
    req, tenant_id = ctx["memory_client"].captured

    assert tenant_id == "tenant-fuzz"
    GraphUpsertRequest.model_validate(req.model_dump())

    segment_ids = {s["segment_id"] for s in segments}
    assert segment_ids == {s.id for s in req.segments}

    rel_types = {edge.rel_type for edge in req.edges}
    assert "next_segment" in rel_types or len(req.segments) == 1
