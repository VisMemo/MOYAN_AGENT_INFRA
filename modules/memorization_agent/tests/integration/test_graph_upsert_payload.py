import json

import pytest

from modules.memory import GraphUpsertRequest
from modules.memorization_agent.application.pipeline_steps import step_write_memory
from modules.memorization_agent.ops.videograph import VideoGraph


class DummyMemoryClient:
    def __init__(self):
        self.captured = None

    async def graph_upsert_v0(self, req, *, tenant_id=None):  # pragma: no cover - trivial
        self.captured = (req, tenant_id)


@pytest.mark.asyncio
async def test_graph_upsert_payload_validates_against_contract(monkeypatch):
    vg = VideoGraph()
    vg.add_semantic_node({"contents": ["hello"], "timestamp": 0.1, "clip_id": 0})
    vg.add_img_node({"embeddings": [[0.1, 0.1]], "contents": ["img"]})
    ctx = {
        "vg": vg,
        "routing_ctx": {"tenant_id": "tenant-1", "user_id": ["u1"], "memory_domain": "md", "run_id": "run-1"},
        "slice": {
            "segments": [
                {
                    "segment_id": "seg0",
                    "source_id": "src1",
                    "start": 0.0,
                    "end": 1.0,
                    "index": 0,
                    "frame_start": 0,
                    "frame_end": 25,
                }
            ],
            "source_id": "src1",
        },
        "detections": {"object": [{"id": "det1", "clip_id": 0, "segment_id": "seg0", "score": 0.9, "model": "yolo", "version": "v1", "text": "box"}]},
        "clusters": [{"id": "entity_0", "type": "PERSON", "evidence_ids": ["det1"]}],
        "memory_client": DummyMemoryClient(),
    }

    captured_io = {}

    class DummyAdapter:
        def __init__(self, *args, **kwargs):
            pass

        def set_defaults(self, *_args, **_kwargs):
            return self

        def set_routing_headers(self, *_args, **_kwargs):
            return self

        async def write(self, entries, edges):
            captured_io["entries"] = entries
            captured_io["edges"] = edges
            return {"entries": entries, "edges": edges}

    monkeypatch.setattr("modules.memorization_agent.application.pipeline_steps.MemoryAdapter", DummyAdapter)
    artifact_checks = {}

    def _capture_artifact(ctx, name, payload):
        if name == "graph_upsert_request":
            try:
                json.dumps(payload)
                artifact_checks["graph_upsert_json"] = True
            except TypeError:
                artifact_checks["graph_upsert_json"] = False
        return "dummy"

    monkeypatch.setattr("modules.memorization_agent.application.pipeline_steps.persist_stage_artifact", _capture_artifact)

    await step_write_memory(ctx)
    req, tenant_id = ctx["memory_client"].captured
    assert tenant_id == "tenant-1"
    assert isinstance(req, GraphUpsertRequest)
    GraphUpsertRequest.model_validate(req.model_dump())
    assert artifact_checks.get("graph_upsert_json") is True
    assert req.segments and req.evidences and req.entities
    assert captured_io["entries"]
