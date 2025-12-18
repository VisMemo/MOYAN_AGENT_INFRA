from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence
from pathlib import Path
import os

from modules.memorization_agent.domain.models import GraphEvidence
from modules.memorization_agent.domain.stable_ids import (
    stable_face_evidence_id,
    stable_object_evidence_id,
)


def _clip_for_frame(segments: Sequence[Mapping[str, Any]], frame_id: int) -> tuple[Optional[int], Optional[str]]:
    for seg in segments:
        try:
            fs = int(seg.get("frame_start", 0))
            fe = int(seg.get("frame_end", fs))
        except Exception:
            fs, fe = 0, 0
        if fs <= frame_id <= fe:
            try:
                idx = int(seg.get("index", 0))
            except Exception:
                idx = None
            seg_id = seg.get("segment_id") or seg.get("id")
            return idx, seg_id
    return None, None


@dataclass
class VisionExtractionResult:
    id2faces: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    detections: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    clusters: List[Dict[str, Any]] = field(default_factory=list)
    evidences: List[GraphEvidence] = field(default_factory=list)

    def to_context(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"id2faces": self.id2faces, "semantic_nodes": []}
        if self.detections:
            out["detections"] = self.detections
        if self.clusters:
            out["clusters"] = self.clusters
        if self.evidences:
            out["evidences"] = self.evidences
        return out


class VisionExtractor:
    """Thin wrapper over ops.* detectors that normalizes into immutable evidences."""

    def __init__(self, face_detector=None, object_detector=None) -> None:
        if face_detector is None:
            from modules.memorization_agent.ops import face_processing as _faces

            face_detector = _faces.process_faces
        if object_detector is None:
            from modules.memorization_agent.ops.object_detection_yolo import yolo_objects_operator as _yolo

            object_detector = _yolo
        self._face_detector = face_detector
        self._object_detector = object_detector

    def detect_faces(
        self,
        *,
        vg: Any,
        frames: Sequence[str],
        segments: Sequence[Mapping[str, Any]],
        cache_path: str,
        sample_fps: float,
        stride: int,
        max_frames_per_segment: int,
        artifacts_dir: str | None = None,
    ) -> VisionExtractionResult:
        source_id = "unknown"
        try:
            if segments:
                source_id = str(segments[0].get("source_id") or source_id)
        except Exception:
            source_id = "unknown"

        id2faces = self._face_detector(
            vg,
            frames,
            cache_path,
            preprocessing=[],
            segments=segments,
            stride=stride,
            max_frames_per_segment=max_frames_per_segment,
        )

        face_dets: list[dict[str, Any]] = []
        clusters: dict[str, dict[str, Any]] = {}
        evidences: list[GraphEvidence] = []
        for faces in (id2faces or {}).values():
            for idx, face in enumerate(faces):
                try:
                    raw_cid = face.get("cluster_id")
                    try:
                        cid_int = int(raw_cid) if raw_cid is not None else None
                    except Exception:
                        cid_int = None
                    # If clustering failed, still emit evidence with a fallback cluster id
                    if cid_int is None or cid_int < 0:
                        cid_int = idx
                    fid = int(face.get("frame_id", -1))
                    bbox = face.get("bounding_box")
                    clip_id, seg_id = _clip_for_frame(segments, fid) if fid >= 0 else (None, None)
                    matched = face.get("matched_node")
                    ent_key = f"face_{matched}" if matched is not None else f"cluster_{cid_int}"
                    det_id = stable_face_evidence_id(
                        source_id=source_id,
                        segment_id=str(seg_id) if seg_id is not None else None,
                        frame_id=fid,
                        bbox=bbox if isinstance(bbox, (list, tuple)) else None,
                    )
                    timestamp = (fid / sample_fps) if (fid >= 0 and sample_fps > 0) else None
                    face_det = {
                        "id": det_id,
                        "clip_id": clip_id,
                        "segment_id": seg_id,
                        "bbox": bbox,
                        "timestamp": timestamp,
                        "score": float(face.get("extra_data", {}).get("face_detection_score", 0.0)),
                        "model": "face_cluster",
                        "version": "v1",
                        "subtype": "face",
                    }
                    extras = {
                        "cluster_id": ent_key,
                        "matched_node": matched,
                        "frame_id": fid,
                        "face_base64": face.get("extra_data", {}).get("face_base64"),
                    }
                    # Never store base64 blobs in graph properties (Neo4j forbids map props and huge strings are wasteful).
                    # Persist to local artifacts and keep a lightweight reference.
                    face_b64 = extras.get("face_base64")
                    keep_b64 = str(os.getenv("MEMA_KEEP_FACE_B64", "0")).lower() in ("1", "true", "yes")
                    if face_b64 and not keep_b64:
                        try:
                            import base64

                            # Store as artifact (local FS). This is a debug/inspection aid; storage backends can be added later.
                            root = (artifacts_dir or ".artifacts/memorization").strip() or ".artifacts/memorization"
                            out_root = Path(root) / "evidence_media" / "faces"
                            out_root.mkdir(parents=True, exist_ok=True)
                            out_path = out_root / f"{det_id}.jpg"
                            # Allow both raw base64 and data URL
                            raw = str(face_b64)
                            if raw.startswith("data:") and "base64," in raw:
                                raw = raw.split("base64,", 1)[1]
                            out_path.write_bytes(base64.b64decode(raw))
                            extras["image_ref"] = str(out_path)
                            extras["image_mime"] = "image/jpeg"
                            # Only drop the original base64 after a successful write.
                            extras.pop("face_base64", None)
                        except Exception:
                            pass
                    face_det["extras"] = extras
                    face_dets.append(face_det)
                    clusters.setdefault(ent_key, {"id": ent_key, "type": "PERSON", "evidence_ids": []})
                    clusters[ent_key]["evidence_ids"].append(det_id)
                    emb = face.get("face_emb")
                    try:
                        if isinstance(emb, (list, tuple)) and emb:
                            emb_val = tuple(float(x) for x in emb)
                        else:
                            emb_val = None
                    except Exception:
                        emb_val = None
                    evidences.append(
                        GraphEvidence(
                            id=det_id,
                            segment_id=seg_id,
                            source_id=source_id,
                            algorithm="face_cluster",
                            algorithm_version="v1",
                            confidence=float(face_det["score"] or 0.0),
                            modality="video",
                            embedding=emb_val,
                            bbox=str(bbox) if bbox is not None else None,
                            offset_in_segment=timestamp,
                            text=None,
                            subtype="face",
                            extras=extras,
                        )
                    )
                except Exception as e:
                    continue

        result = VisionExtractionResult(
            id2faces=id2faces or {},
            detections={"face": face_dets} if face_dets else {},
            clusters=list(clusters.values()) if clusters else [],
            evidences=evidences,
        )
        return result

    def detect_objects(
        self,
        *,
        ctx: Mapping[str, Any],
        segments: Sequence[Mapping[str, Any]],
        sample_fps: float,
        source_id: str,
    ) -> VisionExtractionResult:
        try:
            objects_result = self._object_detector(dict(ctx)) or {}
        except Exception:
            objects_result = {}

        detections: list[dict[str, Any]] = []
        evidences: list[GraphEvidence] = []
        for det in objects_result.get("detections", []) or []:
            label = det.get("label")
            if not label:
                continue
            try:
                frame_id = int(det.get("frame_id", -1))
            except Exception:
                frame_id = -1
            clip_id, seg_id = _clip_for_frame(segments, frame_id) if frame_id >= 0 else (None, None)
            bbox = det.get("bbox")
            timestamp = (frame_id / sample_fps) if (frame_id >= 0 and sample_fps > 0) else None
            det_id = stable_object_evidence_id(
                source_id=str(source_id),
                segment_id=str(seg_id) if seg_id is not None else None,
                frame_id=frame_id,
                label=str(label),
                bbox=bbox if isinstance(bbox, (list, tuple)) else None,
            )
            detection = {
                "id": det_id,
                "label": label,
                "score": float(det.get("score", 0.0)),
                "frame_id": frame_id,
                "clip_id": clip_id,
                "segment_id": seg_id,
                "timestamp": timestamp,
                "model": "yolo",
                "version": "v8",
            }
            if bbox is not None:
                detection["bbox"] = bbox
            detections.append(detection)
            evidences.append(
                GraphEvidence(
                    id=det_id,
                    segment_id=seg_id,
                    source_id=str(source_id),
                    algorithm="yolo",
                    algorithm_version=str(det.get("version") or "v8"),
                    confidence=float(detection["score"] or 0.0),
                    modality="video",
                    bbox=str(bbox) if bbox is not None else None,
                    offset_in_segment=timestamp,
                    text=str(label),
                    subtype="object",
                    extras={
                        "label": str(label),
                        "frame_id": frame_id,
                    },
                )
            )

        return VisionExtractionResult(
            id2faces={},
            detections={"object": detections} if detections else {},
            clusters=[],
            evidences=evidences,
        )


__all__ = ["VisionExtractor", "VisionExtractionResult"]
