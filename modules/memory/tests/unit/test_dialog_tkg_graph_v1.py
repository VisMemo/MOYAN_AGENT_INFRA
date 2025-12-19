from __future__ import annotations

from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1


def test_dialog_graph_upsert_v1_builds_minimal_tkg_structure() -> None:
    turns = [
        {"speaker": "User", "text": "I like sci-fi movies.", "timestamp_iso": "2025-01-01T00:00:00+00:00"},
        {"speaker": "Assistant", "text": "Got it.", "timestamp_iso": "2025-01-01T00:01:00+00:00"},
    ]
    build = build_dialog_graph_upsert_v1(
        tenant_id="t",
        session_id="sess-1",
        user_tokens=["u:alice"],
        turns=turns,
        memory_domain="dialog",
        reference_time_iso="2025-01-01T00:00:00+00:00",
        turn_interval_seconds=60,
    )

    req = build.request
    assert len(req.segments) == 1
    assert len(req.time_slices) == 1
    assert len(req.events) == 2
    assert len(req.utterances) == 2
    assert len(req.entities) == 2

    rels = [e.rel_type for e in req.edges]
    assert "COVERS_EVENT" in rels
    assert "NEXT_EVENT" in rels
    assert "SUPPORTED_BY" in rels
    assert "SPOKEN_BY" in rels
    assert "INVOLVES" in rels

    # All nodes/edges carry tenant_id for in-process validation.
    assert req.segments[0].tenant_id == "t"
    assert req.time_slices[0].tenant_id == "t"
    assert all(e.tenant_id == "t" for e in req.events)
    assert all(u.tenant_id == "t" for u in req.utterances)
    assert all(ent.tenant_id == "t" for ent in req.entities)
    assert all(ed.tenant_id == "t" for ed in req.edges)


def test_dialog_graph_upsert_v1_includes_knowledge_from_facts() -> None:
    turns = [
        {"dia_id": "D1:1", "speaker": "User", "text": "I like sci-fi movies.", "timestamp_iso": "2025-01-01T00:00:00+00:00"},
        {"dia_id": "D1:2", "speaker": "Assistant", "text": "Got it.", "timestamp_iso": "2025-01-01T00:01:00+00:00"},
    ]
    facts = [
        {
            "op": "ADD",
            "type": "preference",
            "statement": "User likes sci-fi movies.",
            "scope": "until_changed",
            "status": "n/a",
            "importance": "medium",
            "source_sample_id": "sess-k1",
            "source_turn_ids": ["D1:1"],
        }
    ]
    build = build_dialog_graph_upsert_v1(
        tenant_id="t",
        session_id="sess-k1",
        user_tokens=["u:alice"],
        turns=turns,
        memory_domain="dialog",
        facts_raw=facts,
        reference_time_iso="2025-01-01T00:00:00+00:00",
        turn_interval_seconds=60,
    )

    req = build.request
    assert len(req.knowledge) == 1
    assert any(e.rel_type == "DERIVED_FROM" and e.src_type == "Knowledge" and e.dst_type == "Event" for e in req.edges)
    assert any(e.rel_type == "STATED_BY" and e.src_type == "Knowledge" and e.dst_type == "Entity" for e in req.edges)
    assert any(e.rel_type == "CONTAINS" and e.src_type == "TimeSlice" and e.dst_type == "Knowledge" for e in req.edges)
