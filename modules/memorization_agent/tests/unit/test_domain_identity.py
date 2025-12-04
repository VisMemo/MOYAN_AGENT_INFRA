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
