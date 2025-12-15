from __future__ import annotations

import json

from modules.memorization_agent.ops.replay_graph_builder import load_graph_payload
from modules.memory.contracts.graph_models import GraphUpsertRequest


def test_replay_loader_validates(tmp_path):
    payload = GraphUpsertRequest(
        segments=[], evidences=[], entities=[], events=[], places=[], edges=[], pending_equivs=[]
    ).model_dump()
    artifact = tmp_path / "graph_upsert_request.json"
    artifact.write_text(json.dumps(payload), encoding="utf-8")

    loaded = load_graph_payload(artifact)
    assert isinstance(loaded, GraphUpsertRequest)
    assert loaded.segments == []
