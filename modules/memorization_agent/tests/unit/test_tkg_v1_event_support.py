from __future__ import annotations

from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance

from modules.memorization_agent.application.services.event_support import (
    build_event_supported_by_utterances,
)


def test_build_event_supported_by_utterances_links_by_segment():
    utts = [
        GUtterance(
            id="utt_1",
            raw_text="hello",
            t_media_start=0.0,
            t_media_end=1.0,
            speaker_track_id="voice_1",
            segment_id="seg_0",
            tenant_id="t",
        )
    ]
    edges = build_event_supported_by_utterances(
        tenant_id="t",
        events=[("evt_0", "seg_0")],
        utterances=utts,
    )
    rels = {(e.src_id, e.dst_id, e.rel_type) for e in edges}
    assert ("evt_0", "utt_1", "SUPPORTED_BY") in rels

