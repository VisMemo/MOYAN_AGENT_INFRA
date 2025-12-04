from modules.memorization_agent.application.services.events import link_events, synthesize_events
from modules.memorization_agent.domain.models import GraphEntity, GraphEvidence


def test_synthesize_events_builds_edges_and_entities():
    segments = [
        {"segment_id": "seg0", "start": 0.0, "end": 1.0},
        {"segment_id": "seg1", "start": 1.0, "end": 2.0},
    ]
    evidences = [
        GraphEvidence(
            id="ev-txt",
            segment_id="seg0",
            source_id="src",
            algorithm="asr",
            algorithm_version="v1",
            confidence=0.9,
            modality="audio",
            text="hello world",
        ),
        GraphEvidence(
            id="ev-face",
            segment_id="seg0",
            source_id="src",
            algorithm="face",
            algorithm_version="v1",
            confidence=0.8,
            modality="video",
            subtype="face",
        ),
    ]
    entities = [GraphEntity(id="entity_face", type="PERSON", evidence_ids=("ev-face",))]

    events, edges = synthesize_events(
        segments=segments, evidences=evidences, entities=entities, places_by_segment={"seg0": "room-1"}
    )

    assert events and edges
    assert any(e.rel_type == "SUMMARIZES" for e in edges)
    assert any(e.rel_type == "INVOLVES" for e in edges)
    assert any(e.rel_type == "OCCURS_AT" for e in edges)

    seq_edges = link_events(events)
    assert all(ed.rel_type == "NEXT_EVENT" for ed in seq_edges)
