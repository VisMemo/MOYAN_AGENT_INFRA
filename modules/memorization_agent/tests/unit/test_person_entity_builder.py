from __future__ import annotations

from modules.memory.contracts.graph_models import Entity as GEntity
from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance

from modules.memorization_agent.application.services.person_entities import (
    build_person_entities_and_edges,
)


def test_build_person_entities_and_edges_links_utterance_to_person():
    utterances = [
        GUtterance(
            id="utt_1",
            raw_text="hello",
            t_media_start=0.0,
            t_media_end=1.0,
            speaker_track_id="voice_2",
            tenant_id="t",
        )
    ]
    char_map = {"char_A": ["voice_2", "face_1"]}
    ents, edges = build_person_entities_and_edges(
        tenant_id="t",
        character_mappings=char_map,
        utterances=utterances,
        existing_entities=[],
    )
    assert [e.id for e in ents] == ["person::t::char_A"]
    rels = {(e.src_id, e.dst_id, e.rel_type) for e in edges}
    assert ("utt_1", "person::t::char_A", "SPOKEN_BY") in rels


def test_build_person_entities_and_edges_skips_existing_person_entity():
    utterances = [
        GUtterance(
            id="utt_2",
            raw_text="yo",
            t_media_start=0.0,
            t_media_end=1.0,
            speaker_track_id="2",  # numeric tolerated
            tenant_id="t",
        )
    ]
    existing = [
        GEntity(id="person::t::char_A", tenant_id="t", type="PERSON", cluster_label="char_A", manual_name=None)
    ]
    ents, edges = build_person_entities_and_edges(
        tenant_id="t",
        character_mappings={"char_A": ["voice_2"]},
        utterances=utterances,
        existing_entities=existing,
    )
    assert ents == []
    rels = {(e.src_id, e.dst_id, e.rel_type) for e in edges}
    assert ("utt_2", "person::t::char_A", "SPOKEN_BY") in rels


def test_build_person_entities_and_edges_falls_back_to_unknown_speaker():
    utterances = [
        GUtterance(
            id="utt_x",
            raw_text="...",
            t_media_start=0.0,
            t_media_end=1.0,
            speaker_track_id="voice_999",
            tenant_id="t",
        )
    ]
    ents, edges = build_person_entities_and_edges(
        tenant_id="t",
        character_mappings={"char_A": ["voice_1"]},
        utterances=utterances,
        existing_entities=[],
    )
    ids = {e.id for e in ents}
    assert "person::t::unknown_speaker" in ids
    rels = {(e.src_id, e.dst_id, e.rel_type) for e in edges}
    assert ("utt_x", "person::t::unknown_speaker", "SPOKEN_BY") in rels
