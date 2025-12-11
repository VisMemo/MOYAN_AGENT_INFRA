from __future__ import annotations

import asyncio

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.ops.videograph import VideoGraph
from modules.memory.application.service import MemoryService
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.audit_store import AuditStore


def test_scene_object_nodes_map_to_located_and_describes():
    vg = VideoGraph()
    epi = vg.add_episodic_node({"contents": ["事件"], "timestamp": 0.0, "clip_id": 0})
    # scene structured node
    scene_id = vg.add_semantic_node({"contents": ["客厅"], "entity_type": "scene"})
    # object structured node
    obj_id = vg.add_semantic_node({"contents": ["沙发"], "entity_type": "object"})
    # connect episodic -> structured
    vg.add_edge(epi, scene_id)
    vg.add_edge(epi, obj_id)

    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "g", "run_id": "r"})
    rels = {ed.rel_type for ed in edges}
    assert "located_in" in rels
    assert "describes" in rels

    svc = MemoryService(InMemVectorStore({}), InMemGraphStore({}), AuditStore())
    asyncio.run(svc.write(entries, edges))
