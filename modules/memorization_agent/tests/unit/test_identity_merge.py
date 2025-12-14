from __future__ import annotations

import pytest

from modules.memory.contracts.graph_models import Entity as GEntity
from modules.memory.contracts.graph_models import GraphEdge as GEdge
from modules.memorization_agent.application.services.identity_merge import remap_person_ids


@pytest.mark.unit
def test_remap_person_ids_rewrites_entities_and_edges():
    ents = [
        GEntity(id="person::t::a", tenant_id="t", type="PERSON", cluster_label="a", manual_name=None),
        GEntity(id="person::t::b", tenant_id="t", type="PERSON", cluster_label="b", manual_name=None),
    ]
    edges = [
        GEdge(src_id="utt1", dst_id="person::t::b", rel_type="SPOKEN_BY", tenant_id="t"),
        GEdge(src_id="person::t::b", dst_id="seg1", rel_type="INVOLVES", tenant_id="t"),
    ]
    changed_ents, changed_edges = remap_person_ids(
        edges=edges, entities=ents, person_id_map={"person::t::b": "person::t::a"}
    )
    assert changed_ents >= 1
    assert changed_edges == 2
    assert ents[1].id == "person::t::a"
    assert edges[0].dst_id == "person::t::a"
    assert edges[1].src_id == "person::t::a"

