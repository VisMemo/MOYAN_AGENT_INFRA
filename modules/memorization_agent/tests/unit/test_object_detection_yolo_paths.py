from __future__ import annotations

from typing import Any, Dict, List


def test_yolo_operator_accepts_frame_file_paths(tmp_path, monkeypatch):
    # Avoid importing ultralytics / loading real weights in unit tests.
    from modules.memorization_agent.ops import object_detection_yolo as yolo

    # Create a dummy file on disk; we patch the decoder to avoid cv2/numpy ABI issues in CI.
    frame_path = tmp_path / "frame0.jpg"
    frame_path.write_bytes(b"not-a-real-jpeg")

    class _Img:
        shape = (32, 32, 3)

    def _fake_decode(val: str):
        assert val == str(frame_path)
        return _Img()

    monkeypatch.setattr(yolo, "_decode_b64_image", _fake_decode)

    class _Arr:
        def __init__(self, data: List[Any]) -> None:
            self._data = data

        def tolist(self) -> List[Any]:
            return list(self._data)

    class _Boxes:
        def __init__(self) -> None:
            self.cls = _Arr([0])
            self.conf = _Arr([0.9])
            self.xyxy = _Arr([[0.0, 0.0, 10.0, 10.0]])

    class _Res:
        def __init__(self) -> None:
            self.boxes = _Boxes()

    class _DummyModel:
        names = {0: "person"}

        def predict(self, images, conf: float, iou: float, verbose: bool = False):  # noqa: ANN001
            assert isinstance(images, list) and images
            assert hasattr(images[0], "shape")  # numpy array
            return [_Res() for _ in images]

    monkeypatch.setattr(yolo, "_get_model", lambda _name=None: _DummyModel())

    ctx: Dict[str, Any] = {
        "slice": {"frames_clip": [str(frame_path)]},
        "routing_ctx": {"objects": {"conf": 0.1, "iou": 0.5, "max_frames": 10}},
    }
    out = yolo.yolo_objects_operator(ctx)
    assert out["detections"]
    det = out["detections"][0]
    assert det["label"] == "person"
    assert det["frame_id"] == 0
