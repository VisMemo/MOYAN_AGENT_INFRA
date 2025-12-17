from __future__ import annotations

import pytest

from modules.memorization_agent.adapters.sqlite_identity_registry import SqliteIdentityRegistry
from modules.memorization_agent.application.services.identity_resolution import resolve_person_id_map
from modules.memorization_agent.domain.models import GraphEvidence


@pytest.mark.asyncio
async def test_identity_registry_match_or_create_is_stable_for_same_face(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)

    tenant = "t1"
    face = [1.0, 0.0, 0.0]
    pid1 = await reg.match_or_create(tenant_id=tenant, face_embedding=face)
    pid2 = await reg.match_or_create(tenant_id=tenant, face_embedding=face)

    assert pid1.startswith("person::t1::")
    assert pid2 == pid1


@pytest.mark.asyncio
async def test_identity_registry_conflict_does_not_auto_merge(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)

    tenant = "t1"
    # Build two distinct people: one from face, one from voice.
    p_face = await reg.match_or_create(tenant_id=tenant, face_embedding=[1.0, 0.0, 0.0])
    p_voice = await reg.match_or_create(tenant_id=tenant, voice_embedding=[0.0, 1.0, 0.0])

    # Now provide both embeddings that match different existing persons.
    p_conflict = await reg.match_or_create(
        tenant_id=tenant,
        face_embedding=[1.0, 0.0, 0.0],
        voice_embedding=[0.0, 1.0, 0.0],
    )

    assert p_conflict not in {p_face, p_voice}


@pytest.mark.asyncio
async def test_resolve_person_id_map_unifies_face_and_voice_by_character_mapping(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)

    tenant = "t1"
    evs = [
        GraphEvidence(
            id="e_face",
            segment_id="seg0",
            source_id="src",
            algorithm="face",
            algorithm_version="v1",
            confidence=1.0,
            modality="video",
            embedding=(1.0, 0.0, 0.0),
            subtype="face",
            extras={"cluster_id": "face_1"},
        ),
        GraphEvidence(
            id="e_voice",
            segment_id="seg0",
            source_id="src",
            algorithm="voice",
            algorithm_version="v1",
            confidence=1.0,
            modality="audio",
            embedding=(0.0, 1.0, 0.0),
            subtype="voice",
            extras={"voice_tag": "voice_9"},
        ),
    ]
    char_map = {"auto_char_face_1": ["face_1", "voice_9"]}

    m = await resolve_person_id_map(
        tenant_id=tenant,
        evidences=evs,
        character_mappings=char_map,
        registry=reg,
        face_cosine_threshold=0.5,
        voice_cosine_threshold=0.5,
    )

    assert m["face_1"] == m["voice_9"]

