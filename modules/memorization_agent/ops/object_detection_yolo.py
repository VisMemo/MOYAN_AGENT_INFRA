from __future__ import annotations

"""
YOLO-based object detection operator (real implementation).

Dependencies (install in your environment):
  - pip install ultralytics opencv-python
  - Optional: pip install numpy

Environment variables (optional):
  - MEMA_YOLO_MODEL: YOLO model name or local path (default: 'yolov8n.pt')
  - MEMA_YOLO_CONF: confidence threshold (default: 0.35)
  - MEMA_YOLO_IOU: NMS IoU threshold (default: 0.45)
  - MEMA_YOLO_MAX_FRAMES: max frames to run per video (default: 400)
  - MEMA_YOLO_LABELS: comma separated whitelist of labels to keep (e.g. 'person,couch,tv')

Output schema (returned to step_vision):
  {
    "detections": [
       {"label": "sofa", "score": 0.92, "frame_id": 123},
       {"label": "tv",   "score": 0.88, "frame_id": 124},
       ...
    ]
  }
"""

from typing import Any, Dict, List
import os

os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")


_YOLO_MODEL = None


def _get_model(model_name: str | None = None):
    global _YOLO_MODEL
    if _YOLO_MODEL is not None:
        return _YOLO_MODEL
    try:
        from ultralytics import YOLO  # type: ignore
    except Exception as e:
        raise RuntimeError(
            "ultralytics is not installed. Please install with 'pip install ultralytics opencv-python'"
        ) from e
    model_name = model_name or os.getenv("MEMA_YOLO_MODEL", "yolov8n.pt")
    _YOLO_MODEL = YOLO(model_name)
    return _YOLO_MODEL


def _decode_b64_image(b64s: str):
    """Decode an image from either a filesystem path or a base64 string."""
    import base64, os, numpy as np, cv2  # type: ignore

    try:
        if isinstance(b64s, str) and os.path.exists(b64s):
            return cv2.imread(b64s, cv2.IMREAD_COLOR)
    except Exception:
        pass

    raw = str(b64s)
    # Accept data URL form: data:image/jpeg;base64,....
    if raw.startswith("data:") and "base64," in raw:
        raw = raw.split("base64,", 1)[1]
    data = base64.b64decode(raw)
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return img


def _sample_indices(n: int, cap: int) -> List[int]:
    if n <= cap:
        return list(range(n))
    # uniform sampling
    step = n / float(cap)
    return [int(i * step) for i in range(cap)]


def yolo_objects_operator(ctx: Dict[str, Any]) -> Dict[str, Any]:
    # Prefer clip-sized frames when available (faster) while keeping indices aligned with segments.
    sl = (ctx.get("slice", {}) or {})
    frames = sl.get("frames_clip") or sl.get("frames") or []
    if not isinstance(frames, list) or not frames:
        return {"detections": []}

    rctx = ctx.get("routing_ctx", {}) or {}
    ocfg = rctx.get("objects") or {}
    model = _get_model(str(ocfg.get("model") or os.getenv("MEMA_YOLO_MODEL", "yolov8n.pt")))
    conf = float(ocfg.get("conf") or os.getenv("MEMA_YOLO_CONF", "0.35"))
    iou = float(ocfg.get("iou") or os.getenv("MEMA_YOLO_IOU", "0.45"))
    max_frames = int(ocfg.get("max_frames") or os.getenv("MEMA_YOLO_MAX_FRAMES", "400"))
    labels_whitelist = None
    labels_cfg = ocfg.get("labels")
    if isinstance(labels_cfg, list) and labels_cfg:
        labels_whitelist = {str(x).strip().lower() for x in labels_cfg}
    elif os.getenv("MEMA_YOLO_LABELS"):
        labels_whitelist = {x.strip().lower() for x in os.getenv("MEMA_YOLO_LABELS", "").split(",") if x.strip()}

    # prepare batch images (sampled)
    idxs = _sample_indices(len(frames), max_frames)
    images = []
    index_map: List[int] = []
    for fi in idxs:
        try:
            img = _decode_b64_image(frames[fi])
            if img is not None:
                images.append(img)
                index_map.append(fi)
        except Exception:
            continue
    if not images:
        return {"detections": []}

    # run YOLO inference (batched)
    detections: List[Dict[str, Any]] = []
    try:
        results = model.predict(images, conf=conf, iou=iou, verbose=False)
    except Exception as e:
        raise RuntimeError(f"YOLO inference failed: {e}") from e

    # map class ids to labels
    try:
        names = getattr(model, "names", None)
        if isinstance(names, dict):
            id_to_name = {int(k): str(v) for k, v in names.items()}
        elif isinstance(names, list):
            id_to_name = {i: str(n) for i, n in enumerate(names)}
        else:
            id_to_name = {}
    except Exception:
        id_to_name = {}

    # parse results
    for res, orig_idx in zip(results, index_map):
        try:
            boxes = getattr(res, "boxes", None)
            if boxes is None:
                continue
            # xyxy, confidence, class
            # res.boxes.cls, res.boxes.conf are tensors
            cls_list = boxes.cls.tolist() if hasattr(boxes, "cls") else []
            conf_list = boxes.conf.tolist() if hasattr(boxes, "conf") else []
            xyxy_list = boxes.xyxy.tolist() if hasattr(boxes, "xyxy") else []
            for cls_id, sc, xyxy in zip(cls_list, conf_list, xyxy_list or ([None] * len(cls_list))):
                try:
                    name = id_to_name.get(int(cls_id), str(int(cls_id)))
                    if labels_whitelist is not None and name.lower() not in labels_whitelist:
                        continue
                    bbox = None
                    if isinstance(xyxy, (list, tuple)) and len(xyxy) == 4:
                        bbox = [float(x) for x in xyxy]
                    detections.append({
                        "label": name,
                        "score": float(sc),
                        "frame_id": int(orig_idx),
                        "bbox": bbox,
                    })
                except Exception:
                    continue
        except Exception:
            continue

    return {"detections": detections}
