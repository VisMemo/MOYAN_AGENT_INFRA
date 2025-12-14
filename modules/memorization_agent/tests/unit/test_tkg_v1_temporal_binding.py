from __future__ import annotations

from modules.memory.contracts.graph_models import MediaSegment as GMediaSegment
from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance

from modules.memorization_agent.application.services.temporal_binding import (
    build_timeslices_and_temporal_edges,
)


def test_build_timeslices_and_temporal_edges_links_segment_utterance():
    segs = [
        GMediaSegment(
            id="seg_0",
            tenant_id="t",
            source_id="src",
            t_media_start=0.0,
            t_media_end=5.0,
            modality="video",
            has_physical_time=False,
        )
    ]
    utts = [
        GUtterance(
            id="utt_0",
            raw_text="hi",
            t_media_start=1.0,
            t_media_end=2.0,
            speaker_track_id="voice_1",
            segment_id="seg_0",
            tenant_id="t",
        )
    ]
    ts, edges = build_timeslices_and_temporal_edges(tenant_id="t", slice_source="src", segments=segs, utterances=utts)
    ids = {t.id for t in ts}
    assert "src#ts_all" in ids
    assert "seg_0#ts" in ids
    rels = {(e.src_id, e.dst_id, e.rel_type) for e in edges}
    assert ("seg_0#ts", "utt_0", "TEMPORALLY_CONTAINS") in rels
    assert ("seg_0#ts", "seg_0", "COVERS_SEGMENT") in rels

