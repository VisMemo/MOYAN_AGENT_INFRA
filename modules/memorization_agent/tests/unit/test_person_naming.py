from __future__ import annotations

import pytest

from modules.memory.contracts.graph_models import Entity as GEntity
from modules.memorization_agent.application.services.person_naming import apply_person_name_overrides


@pytest.mark.unit
def test_apply_person_name_overrides_sets_manual_name():
    ents = [
        GEntity(id="person::t::char_A", tenant_id="t", type="PERSON", cluster_label="char_A", manual_name=None),
        GEntity(id="obj::1", tenant_id="t", type="OBJECT", cluster_label="obj", manual_name=None),
    ]
    apply_person_name_overrides(ents, {"person::t::char_A": "Jian"})
    assert ents[0].manual_name == "Jian"
    assert ents[1].manual_name is None

