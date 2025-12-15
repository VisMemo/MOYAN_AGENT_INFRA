from __future__ import annotations

import sys
import types


def _install_stubbed_ops_modules(monkeypatch, min_size_holder):
    # stub face_clustering with cluster_faces that records min_cluster_size
    m_cluster = types.ModuleType("face_clustering")
    def _fake_cluster_faces(faces_json, min_cluster_size, distance_threshold):
        min_size_holder["min_size"] = min_cluster_size
        out = []
        for f in faces_json:
            g = dict(f)
            g["cluster_id"] = 0
            out.append(g)
        return out
    m_cluster.cluster_faces = _fake_cluster_faces  # type: ignore[attr-defined]

    # stub face_extraction to avoid cv2/insightface
    m_extract = types.ModuleType("face_extraction")
    def _fake_extract_faces(app, frames):
        return []
    m_extract.extract_faces = _fake_extract_faces  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "modules.memorization_agent.ops.src.face_clustering", m_cluster)
    monkeypatch.setitem(sys.modules, "modules.memorization_agent.ops.src.face_extraction", m_extract)
    # stub video_processing to avoid importing cv2/moviepy
    m_vproc = types.ModuleType("video_processing")
    def _fake_process_video_clip(video_path, fps=5, audio_fps=16000):
        return b"", [], None
    m_vproc.process_video_clip = _fake_process_video_clip  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "modules.memorization_agent.ops.video_processing", m_vproc)


class _F:
    def __init__(self, i: int):
        self.frame_id = i
        self.bounding_box = [0, 0, 10, 10]
        self.face_emb = [0.1, 0.2, 0.3]
        self.cluster_id = -1
        self.extra_data = {"face_detection_score": "1.0", "face_quality_score": "1.0", "face_base64": "x"}


def test_cluster_min_size_from_processing_config(monkeypatch):
    called = {"min_size": None}
    _install_stubbed_ops_modules(monkeypatch, called)

    # import after stubbing
    from modules.memorization_agent.ops import face_processing as fp

    faces = [_F(i) for i in range(5)]
    _ = fp.cluster_face(faces)
    assert called["min_size"] == fp.cluster_min_size
