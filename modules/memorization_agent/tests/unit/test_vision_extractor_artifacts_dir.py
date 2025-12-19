import base64

from modules.memorization_agent.adapters.vision_extractor import VisionExtractor


def test_detect_faces_writes_image_under_artifacts_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMA_KEEP_FACE_B64", "0")
    artifacts_dir = tmp_path / "artifacts"
    cache_path = tmp_path / "faces.json"

    payload = base64.b64encode(b"fake-jpeg-bytes").decode("utf-8")

    def fake_face_detector(_vg, _frames, _cache_path, preprocessing, segments, stride, max_frames_per_segment):
        return {
            "0": [
                {
                    "cluster_id": 0,
                    "frame_id": 0,
                    "bounding_box": [0, 0, 10, 10],
                    "extra_data": {"face_detection_score": 0.9, "face_base64": payload},
                }
            ]
        }

    extractor = VisionExtractor(face_detector=fake_face_detector)

    segments = [
        {
            "index": 0,
            "segment_id": "Jian.mp4#0",
            "source_id": "Jian.mp4",
            "frame_start": 0,
            "frame_end": 0,
        }
    ]

    result = extractor.detect_faces(
        vg=None,
        frames=[],
        segments=segments,
        cache_path=str(cache_path),
        sample_fps=1.0,
        stride=1,
        max_frames_per_segment=0,
        artifacts_dir=str(artifacts_dir),
    )

    assert result.evidences
    ev = result.evidences[0]
    img_ref = (ev.extras or {}).get("image_ref")
    assert isinstance(img_ref, str) and img_ref
    assert str(artifacts_dir) in img_ref
    assert (artifacts_dir / "evidence_media" / "faces" / f"{ev.id}.jpg").exists()
    assert "face_base64" not in (ev.extras or {})

