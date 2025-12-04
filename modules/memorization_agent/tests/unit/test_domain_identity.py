from dataclasses import FrozenInstanceError

from dataclasses import FrozenInstanceError

from modules.memorization_agent.domain.identity import build_entities, cluster_semantic_nodes
from modules.memorization_agent.domain.models import GraphEvidence


def test_cluster_semantic_nodes_groups_similar_embeddings():
    evidences = [
        GraphEvidence(
            id="ev1",
            segment_id="seg0",
            source_id="src",
            algorithm="t",
            algorithm_version="v1",
            confidence=1.0,
            modality="text",
            embedding=(1.0, 0.0),
        ),
        GraphEvidence(
            id="ev2",
            segment_id="seg0",
            source_id="src",
            algorithm="t",
            algorithm_version="v1",
            confidence=1.0,
            modality="text",
            embedding=(1.0, 0.01),
        ),
        GraphEvidence(
            id="ev3",
            segment_id="seg0",
            source_id="src",
            algorithm="t",
            algorithm_version="v1",
            confidence=1.0,
            modality="text",
            embedding=(0.0, 1.0),
        ),
    ]
    labels = cluster_semantic_nodes(evidences, threshold=0.8)
    assert labels[0] == labels[1]
    assert labels[0] != labels[2]


def test_build_entities_emits_pending_equivs_and_is_immutable():
    evidences = [
        GraphEvidence(
            id="ev4",
            segment_id=None,
            source_id="src",
            algorithm="a",
            algorithm_version="v1",
            confidence=0.9,
            modality="audio",
            text="hello",
        )
    ]
    entities, pending = build_entities(evidences, pending_pairs=[("entity_0", "entity_1", 0.7)])
    assert entities[0].evidence_ids == ("ev4",)
    assert pending[0].candidate_id == "entity_1"
    try:
        evidences[0].confidence = 0.1  # type: ignore[attr-defined]
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("GraphEvidence should be immutable")


def test_cross_modal_pending_equivs_are_generated_with_time_alignment():
    evidences = [
        GraphEvidence(
            id="face-1",
            segment_id="segA",
            source_id="src",
            algorithm="face",
            algorithm_version="v1",
            confidence=0.8,
            modality="video",
            offset_in_segment=1.0,
            subtype="face",
            extras={"cluster_id": "speaker-1"},
        ),
        GraphEvidence(
            id="voice-1",
            segment_id="segA",
            source_id="src",
            algorithm="voice",
            algorithm_version="v1",
            confidence=0.7,
            modality="audio",
            offset_in_segment=1.2,
            subtype="voice",
            extras={"speaker_id": "speaker-1"},
        ),
    ]

    entities, pending = build_entities(evidences, threshold=0.6)

    assert len(entities) == 2
    assert any(p.evidence_id == "voice-1" for p in pending)
    assert pending[0].entity_id != pending[0].candidate_id
