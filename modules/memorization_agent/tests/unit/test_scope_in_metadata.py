from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.ops.videograph import VideoGraph


def test_mapper_injects_memory_scope_into_metadata():
    vg = VideoGraph()
    # minimal episodic node
    nid = vg.add_episodic_node({"clip_id": 0, "timestamp": 0.0, "contents": ["event"]})
    assert isinstance(nid, int)

    mapper = VideoGraphMapper()
    scope = "vh::abcd1234"
    defaults = {"tenant_id": "t-demo", "user_id": ["u"], "memory_domain": "demo::local", "run_id": "job_1", "memory_scope": scope}
    entries, edges = mapper.map(vg, defaults=defaults)

    assert entries, "expected mapped entries"
    for e in entries:
        assert e.metadata.get("memory_scope") == scope
        assert e.metadata.get("tenant_id") == "t-demo"
