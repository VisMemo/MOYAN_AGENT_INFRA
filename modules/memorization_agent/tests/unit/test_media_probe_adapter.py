import math

import pytest

from modules.memorization_agent.adapters.media_probe import MediaProbeAdapter


@pytest.fixture()
def adapter() -> MediaProbeAdapter:
    return MediaProbeAdapter()


def test_build_backbone_orders_and_links_segments(adapter: MediaProbeAdapter) -> None:
    probe_meta = {"duration": 12.5, "frame_rate": 30.0}
    scenes = [
        {"start": 5.0, "end": 12.5, "modality": "video"},
        {"start": 0.0, "end": 5.0, "modality": "video"},
    ]

    backbone = adapter.build_backbone(
        source_id="video-123",
        probe_meta=probe_meta,
        scenes=scenes,
        default_modality="video",
    )

    assert [seg.t_media_start for seg in backbone.segments] == [0.0, 5.0]
    assert [seg.index for seg in backbone.segments] == [0, 1]
    assert pytest.approx(backbone.segments[0].duration_seconds) == 5.0
    assert backbone.segments[0].modality == "video"
    assert len(backbone.edges) == 1
    assert backbone.edges[0].rel_type == "NEXT_SEGMENT"
    assert backbone.edges[0].src_id == backbone.segments[0].id
    assert backbone.edges[0].dst_id == backbone.segments[1].id

    backbone_again = adapter.build_backbone(
        source_id="video-123",
        probe_meta=probe_meta,
        scenes=list(reversed(scenes)),
        default_modality="video",
    )
    assert [seg.id for seg in backbone_again.segments] == [seg.id for seg in backbone.segments]


def test_two_clip_manifest_dedup_and_modality(adapter: MediaProbeAdapter) -> None:
    scenes = [
        {"start": "00:00:00.000", "end": "00:00:03.000", "modality": "video"},
        {"start": "00:00:03.000", "end": "00:00:06.500", "modality": "audio"},
        {"start": 3.0, "end": 6.5, "modality": "audio"},  # duplicate, should be deduped
        {"start": 6.5, "end": 6.4, "modality": "audio"},  # invalid span ignored
    ]

    backbone = adapter.build_backbone(
        source_id="source-abc",
        probe_meta={"frame_rate": 24.0},
        scenes=scenes,
        default_modality="video",
    )

    assert len(backbone.segments) == 2
    assert backbone.frame_rate == 24.0
    assert [seg.modality for seg in backbone.segments] == ["video", "audio"]
    assert math.isclose(backbone.segments[1].t_media_end, 6.5)
    assert [edge.rel_type for edge in backbone.edges] == ["NEXT_SEGMENT"]
