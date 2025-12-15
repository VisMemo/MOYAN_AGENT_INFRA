from __future__ import annotations

from modules.memorization_agent.application.services.identity_pending import (
    build_pending_equivs_from_character_mappings,
)


def test_build_pending_equivs_from_character_mappings_creates_records():
    recs = build_pending_equivs_from_character_mappings(
        tenant_id="t",
        character_mappings={"char_A": ["face_1", "voice_2"]},
    )
    assert len(recs) == 2
    ids = {r.id for r in recs}
    assert len(ids) == 2
    pairs = {(r.entity_id, r.candidate_id, r.status) for r in recs}
    assert ("person::t::char_A", "face_1", "pending") in pairs
    assert ("person::t::char_A", "voice_2", "pending") in pairs

