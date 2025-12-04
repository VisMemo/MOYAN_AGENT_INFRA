from modules.memorization_agent.adapters.audio_extractor import AudioExtractor
from modules.memorization_agent.adapters.vision_extractor import VisionExtractor
from modules.memorization_agent.domain.models import GraphEvidence


def test_vision_extractor_wraps_face_detector():
    called = {}

    def fake_face_detector(vg, frames, cache_path, preprocessing, segments, stride, max_frames_per_segment):
        called["frames"] = frames
        return {
            "0": [
                {
                    "frame_id": 2,
                    "bounding_box": [0, 0, 1, 1],
                    "cluster_id": 1,
                    "extra_data": {"face_detection_score": 0.8},
                }
            ]
        }

    extractor = VisionExtractor(face_detector=fake_face_detector, object_detector=lambda ctx: {"detections": []})
    result = extractor.detect_faces(
        vg={},
        frames=["f1", "f2"],
        segments=[{"index": 0, "frame_start": 0, "frame_end": 10, "segment_id": "seg0"}],
        cache_path="/tmp/cache.json",
        sample_fps=1.0,
        stride=1,
        max_frames_per_segment=0,
    )
    assert called["frames"] == ["f1", "f2"]
    assert result.detections["face"][0]["segment_id"] == "seg0"
    assert isinstance(result.evidences[0], GraphEvidence)


def test_audio_extractor_wraps_voice_processing():
    def fake_voice_processor(vg, audio_b64, video_b64, cache_path, preprocessing, rctx):
        return {
            "1": [
                {"start_time": "0:01", "end_time": "0:02", "asr": "hello", "score": 0.5},
            ]
        }

    extractor = AudioExtractor(voice_processor=fake_voice_processor)
    result = extractor.extract(
        vg={},
        audio_b64=b"data",
        video_b64=None,
        cache_path="/tmp/a.json",
        segments=[{"segment_id": "seg0", "start": 0.0, "end": 10.0}],
    )
    assert result.id2audios["1"][0]["asr"] == "hello"
    assert result.evidences[0].segment_id == "seg0"
