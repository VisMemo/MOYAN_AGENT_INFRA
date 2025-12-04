from modules.memory import GraphUpsertRequest
from modules.memory.contracts.graph_models import GraphEdge
from modules.memorization_agent.application.services.graph_writer import build_graph_upsert
from modules.memorization_agent.domain.models import GraphEntity, GraphEvidence, GraphPendingEquiv


def test_graph_writer_builds_contract_payload_with_pending_equivs():
    segments = [
        {
            "id": "seg0",
            "source_id": "src0",
            "start": 0.0,
            "end": 2.0,
            "modality": "video",
        }
    ]
    evidences = [
        GraphEvidence(
            id="ev1",
            segment_id="seg0",
            source_id="src0",
            algorithm="yolo",
            algorithm_version="v8",
            confidence=0.9,
            modality="video",
            text="object",
            subtype="object",
        ),
        GraphEvidence(
            id="ev2",
            segment_id="seg0",
            source_id="src0",
            algorithm="voice",
            algorithm_version="v1",
            confidence=0.4,
            modality="audio",
            text="hello",
            subtype="voice",
        ),
    ]
    entities = [
        GraphEntity(id="entity_0", type="PERSON", evidence_ids=("ev1",)),
        GraphEntity(id="entity_1", type="PERSON", evidence_ids=("ev2",)),
    ]

    edges = [GraphEdge(src_id="ev1", dst_id="entity_0", rel_type="BELONGS_TO_ENTITY")]
    pending_equivs = [GraphPendingEquiv(id="pending_entity_1", entity_id="entity_1", candidate_id="entity_0", evidence_id="ev2")]

    req = build_graph_upsert(
        segments=segments,
        evidences=evidences,
        entities=entities,
        edges=edges,
        pending_equivs=pending_equivs,
        confidence_threshold=0.3,
        evidence_top_k=1,
    )

    assert isinstance(req, GraphUpsertRequest)
    assert len(req.evidences) == 1  # top-k applied
    GraphUpsertRequest.model_validate(req.model_dump())
    assert not req.pending_equivs  # pending tied to filtered-out evidence gets dropped


def test_graph_writer_prunes_entity_links_to_filtered_evidences():
    segments = [{"id": "seg0", "source_id": "src0", "start": 0.0, "end": 2.0, "modality": "video"}]
    evidences = [
        GraphEvidence(
            id="ev-strong",
            segment_id="seg0",
            source_id="src0",
            algorithm="yolo",
            algorithm_version="v8",
            confidence=0.9,
            modality="video",
            text="object",
            subtype="object",
        ),
        GraphEvidence(
            id="ev-keep",
            segment_id="seg0",
            source_id="src0",
            algorithm="voice",
            algorithm_version="v1",
            confidence=0.8,
            modality="audio",
            text="hello",
            subtype="voice",
        ),
        GraphEvidence(
            id="ev-drop",
            segment_id="seg0",
            source_id="src0",
            algorithm="noise",
            algorithm_version="v1",
            confidence=0.1,
            modality="audio",
        ),
    ]
    entities = [
        GraphEntity(id="entity_person", type="PERSON", evidence_ids=("ev-strong", "ev-keep", "ev-drop")),
    ]

    edges = [
        GraphEdge(src_id="ev-strong", dst_id="entity_person", rel_type="BELONGS_TO_ENTITY"),
        GraphEdge(src_id="ev-drop", dst_id="entity_person", rel_type="BELONGS_TO_ENTITY"),
    ]
    pending_equivs = [
        GraphPendingEquiv(id="pending-keep", entity_id="entity_person", candidate_id="alt", evidence_id="ev-keep"),
        GraphPendingEquiv(id="pending-drop", entity_id="entity_person", candidate_id="alt", evidence_id="ev-drop"),
    ]

    req = build_graph_upsert(
        segments=segments,
        evidences=evidences,
        entities=entities,
        edges=edges,
        pending_equivs=pending_equivs,
        confidence_threshold=0.2,
        evidence_top_k=2,
    )

    GraphUpsertRequest.model_validate(req.model_dump())
    assert len(req.evidences) == 2
    assert req.entities[0].id == "entity_person"
    assert all(edge.src_id != "ev-drop" and edge.dst_id != "ev-drop" for edge in req.edges)
    assert {edge.src_id for edge in req.edges} == {"ev-strong"}
    assert all(p.evidence_id != "ev-drop" for p in req.pending_equivs)
