"""
Frame annotator for drawing person ID labels on video frames.

This module provides utilities to annotate frames with face_N bounding boxes
before passing them to VLM for grounded understanding.
"""
from __future__ import annotations

import base64
import io
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


# Color palette for different person IDs (BGR format)
COLORS = [
    (255, 0, 0),    # Blue
    (0, 255, 0),    # Green
    (0, 0, 255),    # Red
    (255, 255, 0),  # Cyan
    (255, 0, 255),  # Magenta
    (0, 255, 255),  # Yellow
    (128, 0, 255),  # Purple
    (255, 128, 0),  # Orange
]


def get_color_for_id(person_id: int) -> Tuple[int, int, int]:
    """Get consistent color for a person ID."""
    return COLORS[person_id % len(COLORS)]


def annotate_frame(
    frame_b64: str,
    face_detections: Sequence[Dict[str, Any]],
    *,
    font_scale: float = 0.7,
    thickness: int = 2,
) -> str:
    """Annotate a frame with face_N labels on bounding boxes.
    
    Args:
        frame_b64: Base64-encoded JPEG frame
        face_detections: List of face detections with keys:
            - bounding_box: [x1, y1, x2, y2]
            - cluster_id: int (person ID)
            - frame_id: int (optional, for filtering)
        font_scale: Font size for labels
        thickness: Line thickness for bboxes
        
    Returns:
        Base64-encoded annotated JPEG frame
    """
    try:
        # Decode frame
        img_bytes = base64.b64decode(frame_b64)
        img_array = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        if img is None:
            return frame_b64
        
        # Draw bboxes with labels
        for det in face_detections:
            bbox = det.get("bounding_box") or det.get("bbox")
            cluster_id = det.get("cluster_id")
            
            if bbox is None or cluster_id is None or cluster_id < 0:
                continue
            
            try:
                x1, y1, x2, y2 = [int(v) for v in bbox[:4]]
            except (ValueError, TypeError, IndexError):
                continue
            
            label = f"face_{cluster_id}"
            color = get_color_for_id(cluster_id)
            
            # Draw rectangle
            cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
            
            # Draw label background
            (text_w, text_h), baseline = cv2.getTextSize(
                label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness
            )
            cv2.rectangle(
                img,
                (x1, y1 - text_h - baseline - 4),
                (x1 + text_w + 4, y1),
                color,
                -1,  # filled
            )
            
            # Draw label text
            cv2.putText(
                img,
                label,
                (x1 + 2, y1 - baseline - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                (255, 255, 255),  # White text
                thickness,
            )
        
        # Encode back to base64
        _, buffer = cv2.imencode(".jpg", img)
        return base64.b64encode(buffer).decode("utf-8")
        
    except Exception:
        return frame_b64


def annotate_frames_batch(
    frames_b64: Sequence[str],
    all_detections: Dict[str, List[Dict[str, Any]]],
    frame_id_key: str = "frame_id",
) -> List[str]:
    """Annotate multiple frames with face detections.
    
    Args:
        frames_b64: List of base64-encoded frames
        all_detections: Dict mapping cluster_id -> list of detections
        frame_id_key: Key to use for matching detections to frames
        
    Returns:
        List of annotated base64-encoded frames
    """
    # Build frame_id -> detections mapping
    frame_to_dets: Dict[int, List[Dict[str, Any]]] = {}
    for cluster_id, dets in all_detections.items():
        for det in dets:
            fid = det.get(frame_id_key)
            if fid is not None:
                frame_to_dets.setdefault(fid, []).append({
                    **det,
                    "cluster_id": int(cluster_id) if isinstance(cluster_id, str) else cluster_id,
                })
    
    # Annotate each frame
    annotated = []
    for idx, frame_b64 in enumerate(frames_b64):
        dets = frame_to_dets.get(idx, [])
        if dets:
            annotated.append(annotate_frame(frame_b64, dets))
        else:
            annotated.append(frame_b64)
    
    return annotated


def build_co_occurrence_hints(
    voice_face_counts: Dict[Any, Any],
    min_overlap: int = 2,
) -> List[Dict[str, Any]]:
    """Build co-occurrence hints from voice-face count matrix.
    
    Args:
        voice_face_counts: Nested dict {voice_id: {face_id: count}} as produced by step_fusion
        min_overlap: Minimum overlap count to include as hint
        
    Returns:
        List of hints: [{pair: ["face_1", "voice_2"], overlap_count: 5}, ...]
    """
    hints = []
    # Handle nested dict structure: {voice_id: {face_id: count}}
    for voice_id, face_counts in voice_face_counts.items():
        if not isinstance(face_counts, dict):
            continue
        for face_id, count in face_counts.items():
            try:
                count_val = int(count)
            except (ValueError, TypeError):
                continue
            if count_val >= min_overlap:
                hints.append({
                    "pair": [f"face_{face_id}", f"voice_{voice_id}"],
                    "overlap_count": count_val,
                })
    
    # Sort by overlap count descending
    hints.sort(key=lambda x: -x["overlap_count"])
    return hints[:20]  # Limit to top 20

