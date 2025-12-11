import math
from typing import Any, Dict, List

import pytest

hypothesis = pytest.importorskip("hypothesis")
given = hypothesis.given
settings = hypothesis.settings
st = hypothesis.strategies

from modules.memorization_agent.adapters.vision_extractor import VisionExtractor


# Generate face detector payloads with noisy/partial fields
face_strategy = st.lists(
    st.fixed_dictionaries(
        {
            "frame_id": st.integers(min_value=-2, max_value=35),
            "bounding_box": st.one_of(st.just(None), st.lists(st.integers(min_value=0, max_value=5), min_size=4, max_size=4)),
            "cluster_id": st.one_of(st.none(), st.integers(min_value=-3, max_value=5), st.text(max_size=3)),
            "matched_node": st.one_of(st.none(), st.integers(min_value=0, max_value=2), st.text(max_size=4)),
            "extra_data": st.dictionaries(keys=st.text(max_size=5), values=st.floats(-5, 5), max_size=2),
        }
    ),
    min_size=0,
    max_size=6,
)


# Generate object detector payloads with fuzzy labels and scores
object_strategy = st.lists(
    st.fixed_dictionaries(
        {
            "label": st.one_of(st.text(min_size=0, max_size=6), st.none()),
            "score": st.floats(min_value=-1, max_value=2, allow_nan=False, allow_infinity=False),
            "frame_id": st.integers(min_value=-2, max_value=35),
            "version": st.one_of(st.none(), st.text(max_size=4)),
        }
    ),
    min_size=0,
    max_size=6,
)


def _segments() -> List[Dict[str, Any]]:
    return [
        {"segment_id": "seg0", "index": 0, "frame_start": 0, "frame_end": 9},
        {"segment_id": "seg1", "index": 1, "frame_start": 10, "frame_end": 20},
    ]


@settings(max_examples=10, deadline=800)
@given(faces=face_strategy, objects=object_strategy)
def test_vision_extractor_survives_noisy_detectors(faces: List[Dict[str, Any]], objects: List[Dict[str, Any]]):
    def fake_face_detector(vg, frames, cache_path, preprocessing, segments, stride, max_frames_per_segment):
        return {"0": faces}

    def fake_object_detector(ctx):
        return {"detections": list(objects)}

    extractor = VisionExtractor(face_detector=fake_face_detector, object_detector=fake_object_detector)
    segments = _segments()

    face_result = extractor.detect_faces(
        vg={},
        frames=["f0", "f1", "f2"],
        segments=segments,
        cache_path="/tmp/face.json",
        sample_fps=5.0,
        stride=1,
        max_frames_per_segment=5,
    )
    object_result = extractor.detect_objects(
        ctx={},
        segments=segments,
        sample_fps=5.0,
        source_id="src",
    )

    valid_faces = [f for f in faces if f.get("cluster_id") not in (None, "")]
    # Only cluster_id >=0 lead to evidences
    expected_face_evs = [
        f
        for f in valid_faces
        if isinstance(f.get("cluster_id"), int)
        and f.get("cluster_id", -1) >= 0
    ]
    assert len(face_result.evidences) == len(expected_face_evs)
    assert all(ev.modality == "video" for ev in face_result.evidences)

    object_labels = [o for o in objects if o.get("label")]
    assert len(object_result.evidences) == len(object_labels)
    assert all(ev.text for ev in object_result.evidences)

    # Evidence segment_ids should correspond to frames inside segments when applicable
    for ev in face_result.evidences + object_result.evidences:
        if ev.offset_in_segment is None:
            continue
        if ev.segment_id is not None:
            assert ev.segment_id in {s["segment_id"] for s in segments}
        assert math.isfinite(ev.offset_in_segment)
