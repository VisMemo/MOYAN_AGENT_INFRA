"""Unit tests for two-layer event synthesis (L1: Detection, L2: Semantic)."""

from modules.memorization_agent.application.services.events import (
    link_events,
    merge_semantic_events,
    synthesize_detection_events,
    synthesize_events,
    to_contract_events,
)
from modules.memorization_agent.domain.models import GraphEntity, GraphEvent, GraphEvidence


class TestSynthesizeDetectionEvents:
    """Tests for L1 detection event synthesis."""

    def test_creates_events_from_evidences(self):
        """Should create events from evidence aggregation per segment."""
        segments = [
            {"segment_id": "seg0", "start": 0.0, "end": 5.0},
            {"segment_id": "seg1", "start": 5.0, "end": 10.0},
        ]
        evidences = [
            GraphEvidence(
                id="ev-face-1",
                segment_id="seg0",
                source_id="src",
                algorithm="face_detector",
                algorithm_version="v1",
                confidence=0.9,
                modality="face",
            ),
            GraphEvidence(
                id="ev-face-2",
                segment_id="seg0",
                source_id="src",
                algorithm="face_detector",
                algorithm_version="v1",
                confidence=0.85,
                modality="face",
            ),
            GraphEvidence(
                id="ev-obj-1",
                segment_id="seg0",
                source_id="src",
                algorithm="yolo",
                algorithm_version="v8",
                confidence=0.7,
                modality="object",
                text="chair",
            ),
        ]
        entities = [GraphEntity(id="person_1", type="PERSON", evidence_ids=("ev-face-1", "ev-face-2"))]

        events, edges = synthesize_detection_events(
            segments=segments,
            evidences=evidences,
            entities=entities,
        )

        # Should create event for seg0 (has evidences), not for seg1 (no evidences)
        assert len(events) == 1
        event = events[0]
        assert event.id == "event_seg0"
        assert event.segment_id == "seg0"
        assert event.source == "detection"
        assert "2 face(s)" in event.summary
        assert "1 object(s)" in event.summary
        assert "chair" in event.summary

        # Should have SUMMARIZES edge
        summarizes = [e for e in edges if e.rel_type == "SUMMARIZES"]
        assert len(summarizes) == 1
        assert summarizes[0].src_id == "event_seg0"
        assert summarizes[0].dst_id == "seg0"

        # Should have INVOLVES edge for the entity
        involves = [e for e in edges if e.rel_type == "INVOLVES"]
        assert len(involves) == 1
        assert involves[0].dst_id == "person_1"

    def test_preserves_zero_second_start_time(self):
        """Should preserve 0.0 as a valid start time, not treat it as falsy."""
        segments = [{"segment_id": "seg0", "start": 0.0, "end": 5.0}]
        evidences = [
            GraphEvidence(
                id="ev-1",
                segment_id="seg0",
                source_id="src",
                algorithm="detector",
                algorithm_version="v1",
                confidence=0.9,
                modality="face",
            ),
        ]

        events, _ = synthesize_detection_events(
            segments=segments,
            evidences=evidences,
            entities=[],
        )

        assert len(events) == 1
        event = events[0]
        # Critical: t_media_start should be 0.0, NOT None
        assert event.t_media_start == 0.0, (
            f"Expected t_media_start=0.0, got {event.t_media_start}. "
            "This regression drops valid zero-second timestamps."
        )
        assert event.t_media_end == 5.0

    def test_generates_occurs_at_edges(self):
        """Should generate OCCURS_AT edges when places_by_segment is provided."""
        segments = [{"segment_id": "seg0", "start": 0.0, "end": 5.0}]
        evidences = [
            GraphEvidence(
                id="ev-1",
                segment_id="seg0",
                source_id="src",
                algorithm="asr",
                algorithm_version="v1",
                confidence=0.9,
                modality="voice",
                text="hello",
            ),
        ]

        events, edges = synthesize_detection_events(
            segments=segments,
            evidences=evidences,
            entities=[],
            places_by_segment={"seg0": "place_living_room"},
        )

        occurs_at = [e for e in edges if e.rel_type == "OCCURS_AT"]
        assert len(occurs_at) == 1
        assert occurs_at[0].dst_id == "place_living_room"

    def test_calculates_importance_from_confidence(self):
        """Should calculate importance based on evidence count and confidence."""
        segments = [{"segment_id": "seg0", "start": 0.0, "end": 5.0}]
        evidences = [
            GraphEvidence(
                id=f"ev-{i}",
                segment_id="seg0",
                source_id="src",
                algorithm="detector",
                algorithm_version="v1",
                confidence=0.9,
                modality="face",
            )
            for i in range(5)
        ]

        events, _ = synthesize_detection_events(
            segments=segments,
            evidences=evidences,
            entities=[],
        )

        assert len(events) == 1
        # With 5 evidences at 0.9 confidence, importance should be higher
        assert events[0].importance > 0.05

class TestMergeSemanticEvents:
    """Tests for L2 semantic event enhancement."""

    def test_enhances_events_with_semantic_text(self):
        """Should replace detection summary with LLM semantic description."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="2 face(s) detected",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
            ),
        ]
        semantic_objects = [
            {
                "text": "A man enters the room and sits on the couch",
                "start": 0.5,
                "end": 4.0,
                "segment_id": "seg0",
            }
        ]

        enhanced = merge_semantic_events(detection_events, semantic_objects)

        assert len(enhanced) == 1
        assert enhanced[0].summary == "A man enters the room and sits on the couch"
        assert enhanced[0].source == "llm"

    def test_propagates_structured_fields_from_semantic(self):
        """Should propagate event_type/action/actor_tag from semantic objects."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="detection",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
                event_type="activity",
                action="use_phone",
            ),
        ]
        semantic_objects = [
            {
                "text": "两人正在开会讨论",
                "start": 0.0,
                "end": 4.0,
                "segment_id": "seg0",
                "event_type": "meeting",
                "action": "meeting",
                "actor_tag": "face_1",
            }
        ]

        enhanced = merge_semantic_events(detection_events, semantic_objects)

        assert enhanced[0].summary == "两人正在开会讨论"
        assert enhanced[0].event_type == "meeting"
        assert enhanced[0].action == "meeting"
        assert enhanced[0].actor_id == "face_1"

    def test_merges_semantic_with_zero_start_time(self):
        """Should match semantic objects starting at 0.0 seconds to first-clip events."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="detection",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
            ),
        ]
        semantic_objects = [
            {
                "text": "Video opens with a title card",
                "start": 0.0,  # This should NOT be treated as falsy
                "end": 2.0,
                # No separate timestamp field
            }
        ]

        enhanced = merge_semantic_events(detection_events, semantic_objects)

        assert len(enhanced) == 1
        # Critical: semantic text should be merged even when start=0.0
        assert enhanced[0].summary == "Video opens with a title card", (
            f"Expected semantic summary, got '{enhanced[0].summary}'. "
            "This regression prevents start=0.0 semantic objects from merging."
        )
        assert enhanced[0].source == "llm"

    def test_matches_by_time_overlap(self):
        """Should match semantic objects to events by time overlap."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="detection",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
            ),
            GraphEvent(
                id="event_seg1",
                summary="detection",
                segment_id="seg1",
                t_media_start=5.0,
                t_media_end=10.0,
                source="detection",
            ),
        ]
        semantic_objects = [
            {"text": "First event description", "start": 1.0, "end": 3.0},
            {"text": "Second event description", "start": 6.0, "end": 8.0},
        ]

        enhanced = merge_semantic_events(detection_events, semantic_objects)

        assert enhanced[0].summary == "First event description"
        assert enhanced[1].summary == "Second event description"

    def test_preserves_events_without_semantic_match(self):
        """Should keep original detection summary when no semantic match."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="original detection",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
            ),
        ]

        enhanced = merge_semantic_events(detection_events, [])

        assert len(enhanced) == 1
        assert enhanced[0].summary == "original detection"
        assert enhanced[0].source == "detection"

    def test_semantic_not_reused_across_events(self):
        """Semantic object should not be attached to multiple events."""
        detection_events = [
            GraphEvent(
                id="event_seg0",
                summary="det0",
                segment_id="seg0",
                t_media_start=0.0,
                t_media_end=5.0,
                source="detection",
            ),
            GraphEvent(
                id="event_seg1",
                summary="det1",
                segment_id="seg1",
                t_media_start=5.0,
                t_media_end=10.0,
                source="detection",
            ),
        ]
        semantic_objects = [
            {
                "text": "Only the first clip has this description",
                "start": 0.5,
                "end": 4.5,
                "segment_id": "seg0",
            }
        ]

        enhanced = merge_semantic_events(detection_events, semantic_objects, time_tolerance=2.0)

        assert len(enhanced) == 2
        assert enhanced[0].summary == "Only the first clip has this description"
        # Second event should keep its detection summary, not reuse the semantic text
        assert enhanced[1].summary == "det1"


class TestLinkEvents:
    """Tests for NEXT_EVENT chain generation."""

    def test_creates_next_event_chain(self):
        """Should create NEXT_EVENT edges between consecutive events."""
        events = [
            GraphEvent(id="ev1", summary="first", source="detection"),
            GraphEvent(id="ev2", summary="second", source="detection"),
            GraphEvent(id="ev3", summary="third", source="detection"),
        ]

        edges = link_events(events)

        assert len(edges) == 2
        assert edges[0].src_id == "ev1"
        assert edges[0].dst_id == "ev2"
        assert edges[0].rel_type == "NEXT_EVENT"
        assert edges[1].src_id == "ev2"
        assert edges[1].dst_id == "ev3"

    def test_empty_for_single_event(self):
        """Should return empty list for single event."""
        events = [GraphEvent(id="ev1", summary="only", source="detection")]
        edges = link_events(events)
        assert edges == []


class TestToContractEvents:
    """Tests for domain to contract model conversion."""

    def test_converts_domain_to_contract(self):
        """Should convert domain GraphEvent to contract Event."""
        domain_events = [
            GraphEvent(
                id="ev1",
                summary="test summary",
                importance=0.7,
                source="llm",
            ),
        ]

        contract_events = to_contract_events(domain_events)

        assert len(contract_events) == 1
        assert contract_events[0].id == "ev1"
        assert contract_events[0].summary == "test summary"
        assert contract_events[0].importance == 0.7
        assert contract_events[0].source == "llm"


class TestLegacySynthesizeEvents:
    """Tests for backward-compatible synthesize_events()."""

    def test_synthesize_events_builds_edges_and_entities(self):
        """Legacy test: should create events and edges from evidences."""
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
