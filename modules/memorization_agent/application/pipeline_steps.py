from __future__ import annotations

"""
Default pipeline steps used by Orchestrator (DAG mode).
These wrap ops.* functions and coordinate a VideoGraph instance.

Notes:
- Audio/diarization step is optional; only imported if enabled in config to avoid heavy deps before adaptation.
"""

from typing import Dict, Any, List, Optional, Tuple, Set
from contextlib import contextmanager
import os
import json
import logging
import hashlib
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from modules.memorization_agent.adapters import (
    AudioExtractor,
    VisionExtractor,
    VisionExtractionResult,
)
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter
from modules.memorization_agent.application.llm_provider import LLMProvider, DefaultLLMProvider, M3StyleLLMProvider
from modules.memorization_agent.application.metrics import inc
from modules.memorization_agent.application.sampling_log import SamplingLogger
from modules.memorization_agent.application.merge_decider import decide as decide_merge
from modules.memorization_agent.application.operators import get_operator
from modules.memorization_agent.application.merge_llm_decider import LLMMergeDecider
from modules.memorization_agent.application.config import get_processing_config
from modules.memorization_agent.application.vg_access import iter_nodes as vg_iter_nodes, iter_edges as vg_iter_edges
from modules.memorization_agent.application.services.observability import (
    log_stage,
    persist_stage_artifact,
    stage_span,
)


def _fail_fast_enabled(ctx: Dict[str, Any]) -> bool:
    try:
        return bool((ctx.get("routing_ctx") or {}).get("fail_fast", False))
    except Exception:
        return False


def _required_components(ctx: Dict[str, Any]) -> Dict[str, bool]:
    try:
        req = (ctx.get("routing_ctx") or {}).get("required_components") or {}
        return dict(req) if isinstance(req, dict) else {}
    except Exception:
        return {}


def _require(ctx: Dict[str, Any], key: str) -> bool:
    req = _required_components(ctx)
    try:
        return bool(req.get(key, False))
    except Exception:
        return False


def _fail(ctx: Dict[str, Any], code: str, detail: str) -> None:
    if not _fail_fast_enabled(ctx):
        return
    raise RuntimeError(f"{code}: {detail}")
from modules.memorization_agent.application.services.routing import build_routing_headers
from modules.memorization_agent.application.services.events import (
    synthesize_detection_events,
    merge_semantic_events,
    link_events,
)
from modules.memorization_agent.domain.models import GraphEvent, GraphEvidence, GraphEntity
from modules.memory.application import runtime_config as rtconf
from modules.memory import MemoryEntry
from modules.memory.application.config import load_memory_config
from modules.memorization_agent.application.config import load_memorization_config
from modules.shared.infra.blob_store import enforce_retention
from modules.memory.application.embedding_adapter import build_image_embedding_from_settings
from modules.shared.infra.blob_store import save_bytes, ensure_dir
from modules.shared.infra.blob_store import build_blob_store, FSBlobStore
from modules.shared.lib.image_hash import average_hash_b64, is_similar
from .errors import SlicingError, AdapterError

logger = logging.getLogger(__name__)

def _ensure_episodic_text_fallback(vg: Any) -> int:
    """Ensure episodic nodes have minimal searchable text in metadata.contents.

    Why:
    - Fusion intentionally avoids writing placeholder contents to prevent polluting memory text.
    - If ASR/LLM semantic is unavailable, episodic entries may end up with empty contents, and Qdrant
      will skip them (and text queries will return zero hits).

    Strategy:
    - Only fill when contents is missing/empty.
    - Derive a deterministic summary from segment metadata + linked faces/images.
    """
    try:
        nodes = getattr(vg, "nodes", {}) or {}
        edges = getattr(vg, "edges", {}) or {}
        if not isinstance(nodes, dict) or not isinstance(edges, dict):
            return 0
        # Build adjacency for img links
        epi_to_imgs: dict[int, set[int]] = {}
        for (a, b), _w in edges.items():
            try:
                ia = int(a)
                ib = int(b)
            except Exception:
                continue
            epi_to_imgs.setdefault(ia, set()).add(ib)
            epi_to_imgs.setdefault(ib, set()).add(ia)

        filled = 0
        for node_id, node in nodes.items():
            try:
                if getattr(node, "type", None) != "episodic":
                    continue
                md = dict(getattr(node, "metadata", {}) or {})
                contents = md.get("contents") or []
                if isinstance(contents, list) and any(str(x).strip() for x in contents):
                    continue
                clip_id = md.get("clip_id")
                label = str(md.get("segment_label") or "").strip()
                start = md.get("start")
                end = md.get("end")

                # linked img nodes (faces) for this episodic node
                linked: list[int] = []
                for other in sorted(epi_to_imgs.get(int(node_id), set())):
                    try:
                        other_node = nodes.get(int(other))
                        if getattr(other_node, "type", None) == "img":
                            linked.append(int(other))
                    except Exception:
                        continue
                face_part = ""
                if linked:
                    face_ids = ", ".join([f"face_{i}" for i in linked[:5]])
                    face_part = f" faces={face_ids}"

                time_part = ""
                try:
                    if start is not None and end is not None:
                        time_part = f" [{float(start):.2f}-{float(end):.2f}s]"
                except Exception:
                    time_part = ""

                # include a stable keyword "event" so generic queries can still recall something
                text = f"event clip={clip_id}{time_part}"
                if label:
                    text = f"{text} {label}"
                if face_part:
                    text = f"{text}{face_part}"
                md["contents"] = [text]
                node.metadata = md
                filled += 1
            except Exception:
                continue
        return filled
    except Exception:
        return 0


def _ensure_processing_config(ctx: Dict[str, Any]) -> Dict[str, Any]:
    cfg = ctx.get("processing_config")
    if not isinstance(cfg, dict):
        cfg = get_processing_config()
        ctx["processing_config"] = cfg
    return cfg


def _ensure_videograph(ctx: Dict[str, Any]):
    vg = ctx.get("vg")
    if vg is None:
        from modules.memorization_agent.ops import videograph as vg_mod

        vg = vg_mod.VideoGraph()
        ctx["vg"] = vg
    return vg


def _slugify(value: str) -> str:
    value = (value or "").lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = value.strip("-")
    return value or "unknown"


def _stable_event_id(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts if p is not None)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"event_{digest}"


def _seconds_to_datetime(sec: Optional[float]) -> Optional[datetime]:
    if sec is None:
        return None
    try:
        return datetime.fromtimestamp(float(sec), tz=timezone.utc)
    except Exception:
        return None


def _segments_from_ctx(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list((ctx.get("slice") or {}).get("segments") or [])


def _clip_for_frame(segments: List[Dict[str, Any]], frame_id: int) -> Optional[Tuple[int, Dict[str, Any]]]:
    for seg in segments:
        fs = int(seg.get("frame_start", 0))
        fe = int(seg.get("frame_end", fs))
        if fs <= frame_id <= fe:
            return int(seg.get("index", 0)), seg
    return None


def _parse_timecode(tc: Optional[str]) -> Optional[float]:
    if not tc:
        return None
    try:
        parts = tc.split(":")
        if len(parts) == 2:
            minutes = float(parts[0])
            seconds = float(parts[1])
            return minutes * 60.0 + seconds
        if len(parts) == 3:
            hours = float(parts[0])
            minutes = float(parts[1])
            seconds = float(parts[2])
            return hours * 3600.0 + minutes * 60.0 + seconds
    except Exception:
        return None
    return None


@contextmanager
def _suppress_native_output():
    import os as _os
    devnull = open(_os.devnull, 'w')
    old_out, old_err = _os.dup(1), _os.dup(2)
    _os.dup2(devnull.fileno(), 1)
    _os.dup2(devnull.fileno(), 2)
    try:
        yield
    finally:
        _os.dup2(old_out, 1)
        _os.dup2(old_err, 2)
        _os.close(old_out)
        _os.close(old_err)
        devnull.close()


def step_probe(ctx: Dict[str, Any]) -> Dict[str, Any]:
    vp = ctx["video_path"]
    from modules.memorization_agent.ops import video_processing
    meta = video_processing.get_video_info(vp)
    _ensure_processing_config(ctx)
    ctx["meta"] = meta
    return meta


def step_slice(ctx: Dict[str, Any]) -> Dict[str, Any]:
    vp = ctx["video_path"]
    from modules.memorization_agent.ops import video_processing

    # Prefer FFmpeg double-stream extraction (clip/face) as validated by the smoke test
    # Fallback to legacy base64 path if FFmpeg is unavailable or fails
    mema_cfg = load_memorization_config()
    pipeline_cfg = mema_cfg.get("pipeline") or {}
    streaming_cfg = pipeline_cfg.get("streaming") or {}

    # 统一配置读取：routing_ctx > pipeline.fps > 硬编码fallback
    fps_cfg = ctx.get("routing_ctx", {}).get("fps")
    if fps_cfg is None:
        fps_cfg = pipeline_cfg.get("fps", 0.5)  # 从配置文件读取，默认0.5
    try:
        fps = float(fps_cfg)
    except Exception:
        fps = 0.5  # 配置解析失败，使用默认值
    if fps <= 0:
        fps = 0.5  # 无效值，使用默认值
    art_dir = (ctx.get("orchestrator_config") or {}).get("artifacts_dir", ".artifacts/memorization")
    frames_root = str(streaming_cfg.get("frames_dir") or (os.path.join(str(art_dir), "frames")))
    clip_px = int(streaming_cfg.get("clip_resize_px", 256))
    face_px = int(streaming_cfg.get("face_resize_px", 640))

    ffmpeg_ok = False
    frames_clip: list[str] = []
    frames_face: list[str] = []
    # Legacy placeholders
    b64_video: bytes | str = b""
    frames: list[str] = []
    b64_audio: bytes | None = None
    try:
        res = video_processing.process_video_to_fs(
            vp,
            fps=fps,
            clip_px=clip_px,
            face_px=face_px,
            out_base=frames_root,
        )
        frames_clip = list(res.get("frames_clip") or [])
        frames_face = list(res.get("frames_face") or [])
        b64_audio = res.get("audio_b64")  # type: ignore[assignment]
        # For FFmpeg path, we don't keep full video base64 in memory
        b64_video = b""
        # For downstream segmentation logic that historically reads `frames`,
        # point it to face-sized frame paths for compatibility
        frames = frames_face
        ffmpeg_ok = bool(frames_clip and frames_face)
    except Exception as e1:
        # Fallback: legacy Python decode → base64 frames path
        try:
            b64_video, frames, b64_audio = video_processing.process_video_clip(vp, fps=fps)
        except Exception as e2:
            try:
                logger.error(
                    "mema.slice.failed",
                    extra={
                        "event": "mema.slice.failed",
                        "module": "memorization_agent",
                        "entity": "video",
                        "verb": "slice",
                        "status": "error",
                        "video_path": str(vp),
                    },
                    exc_info=True,
                )
            except Exception:
                pass
            raise SlicingError(f"video_processing_failed: {vp}") from e2

    cfg = _ensure_processing_config(ctx)
    meta = ctx.get("meta") or {}
    # Duration from meta or FFmpeg probe; fallback to frames/fps
    duration = float(meta.get("duration") or 0.0)
    if duration <= 0:
        try:
            # process_video_to_fs returns duration when available
            if ffmpeg_ok:
                duration = float((res.get("duration") or 0.0))  # type: ignore[name-defined]
        except Exception:
            pass
    if duration <= 0 and frames:
        duration = len(frames) / float(fps or 1.0)
    duration = max(duration, 0.0)
    effective_fps = (len(frames) / duration) if (duration > 0 and frames) else float(fps or 0.0)

    # streaming config: frame dedup and memory cap; optionally drop video_b64
    enable_dedup = bool(streaming_cfg.get("enable_frame_dedup", True))
    sim_thresh = int(streaming_cfg.get("similarity_threshold", 5))
    max_in_mem = int(streaming_cfg.get("max_frames_in_memory", 1200))

    if (frames_face or frames) and effective_fps:
        # Prefer dedup on 256px clip frames (paths), then apply kept indices to face frames
        if ffmpeg_ok and frames_clip:
            kept_idx: list[int] = list(range(len(frames_clip)))
            if enable_dedup and len(frames_clip) > 2:
                kept_idx = []
                last_h: str | None = None
                for i, p in enumerate(frames_clip):
                    try:
                        b64s = _ensure_b64_from_input(p)
                        h = average_hash_b64(b64s)
                    except Exception as e:
                        try:
                            logger.warning(
                                "mema.slice.hash_fail",
                                extra={
                                    "event": "mema.slice.hash_fail",
                                    "module": "memorization_agent",
                                    "entity": "frame",
                                    "verb": "hash",
                                    "status": "warn",
                                    "reason": str(e),
                                },
                            )
                        except Exception:
                            pass
                        h = None
                    if last_h is None or h is None or not is_similar(last_h, h, threshold=sim_thresh):
                        kept_idx.append(i)
                        last_h = h
            if max_in_mem > 0 and len(kept_idx) > max_in_mem:
                stride = max(1, int(len(kept_idx) / max_in_mem))
                kept_idx = kept_idx[::stride][:max_in_mem]
            # apply mask to both streams and legacy `frames`
            if frames_face:
                frames_face = [frames_face[i] for i in kept_idx]
            frames_clip = [frames_clip[i] for i in kept_idx]
            frames = frames_face or frames
        else:
            # legacy base64 dedup/cap
            if enable_dedup and len(frames) > 2:
                kept: list[str] = []
                last_h: str | None = None
                for b64s in frames:
                    try:
                        h = average_hash_b64(b64s)
                    except Exception as e:
                        try:
                            logger.warning(
                                "mema.slice.hash_fail",
                                extra={
                                    "event": "mema.slice.hash_fail",
                                    "module": "memorization_agent",
                                    "entity": "frame",
                                    "verb": "hash",
                                    "status": "warn",
                                    "reason": str(e),
                                },
                            )
                        except Exception:
                            pass
                        h = None
                    if last_h is None or h is None or not is_similar(last_h, h, threshold=sim_thresh):
                        kept.append(b64s)
                        last_h = h
                frames = kept if kept else frames
            if max_in_mem > 0 and len(frames) > max_in_mem:
                stride = max(1, int(len(frames) / max_in_mem))
                frames = frames[::stride][:max_in_mem]
        # recompute effective fps after downsampling
        count_frames = len(frames_face) if frames_face else len(frames)
        effective_fps = (count_frames / duration) if (duration > 0 and count_frames) else float(fps or 0.0)

    slice_duration = cfg.get("slice_duration", 30)
    try:
        slice_duration = float(slice_duration)
    except Exception:
        slice_duration = 30.0
    if slice_duration <= 0:
        slice_duration = duration if duration > 0 else 30.0

    # stable source id for downstream graph mapping
    routing_ctx = ctx.get("routing_ctx") or {}
    source_id = str(routing_ctx.get("run_id") or os.path.basename(vp) or "").strip()
    if not source_id:
        source_id = "unknown"
    segments: list[dict[str, Any]] = []
    if frames and effective_fps:
        frames_per_segment = max(int(effective_fps * slice_duration), 1)
        for start in range(0, len(frames), frames_per_segment):
            end = min(len(frames), start + frames_per_segment)
            start_time = start / effective_fps
            end_time = min(duration, end / effective_fps)
            idx = len(segments)
            segments.append(
                {
                    "index": idx,
                    "segment_id": f"{source_id}#{idx}",
                    "source_id": source_id,
                    "start": round(start_time, 3),
                    "end": round(end_time, 3),
                    "frame_start": start,
                    "frame_end": end - 1,
                    "frame_count": end - start,
                }
            )
    elif frames:
        segments.append(
            {
                "index": 0,
                "segment_id": f"{source_id}#0",
                "source_id": source_id,
                "start": 0.0,
                "end": duration,
                "frame_start": 0,
                "frame_end": len(frames) - 1,
                "frame_count": len(frames),
            }
        )

    drop_video_b64 = bool(streaming_cfg.get("drop_video_b64", True))
    # If FFmpeg extraction succeeded above, we already have frame paths.
    # Otherwise persist legacy base64 frames to disk at two sizes.
    frame_paths_clip: list[str] = []
    frame_paths_face: list[str] = []
    if ffmpeg_ok and frames_clip and frames_face:
        frame_paths_clip = frames_clip
        frame_paths_face = frames_face
    else:
        art_dir = (ctx.get("orchestrator_config") or {}).get("artifacts_dir", ".artifacts/memorization")
        frames_root = str(streaming_cfg.get("frames_dir") or (os.path.join(str(art_dir), "frames")))
        clip_px = int(streaming_cfg.get("clip_resize_px", 256))
        face_px = int(streaming_cfg.get("face_resize_px", 640))
        clip_dir = os.path.join(frames_root, "clip"); ensure_dir(clip_dir)
        face_dir = os.path.join(frames_root, "face"); ensure_dir(face_dir)
        # JPEG quality from config (defaults preserved)
        q_clip = int(streaming_cfg.get("jpeg_quality_clip", 80))
        q_face = int(streaming_cfg.get("jpeg_quality_face", 85))
        for b64s in frames or []:
            try:
                img = _decode_b64_image(b64s)
                jpeg_clip = _jpeg_bytes(img, width=max(1, int(clip_px)), quality=max(1, min(100, q_clip)))
                jpeg_face = _jpeg_bytes(img, width=max(1, int(face_px)), quality=max(1, min(100, q_face)))
                h = _sha256(jpeg_face)
                p_clip = save_bytes(clip_dir, jpeg_clip, f"{h}.jpg")
                p_face = save_bytes(face_dir, jpeg_face, f"{h}.jpg")
                frame_paths_clip.append(p_clip)
                frame_paths_face.append(p_face)
            except Exception as e:
                try:
                    logger.warning(
                        "mema.slice.jpeg_fail",
                        extra={
                            "event": "mema.slice.jpeg_fail",
                            "module": "memorization_agent",
                            "entity": "frame",
                            "verb": "encode",
                            "status": "warn",
                            "reason": str(e),
                        },
                    )
                except Exception:
                    pass
                continue
    out = {
        "video_b64": (b64_video if not drop_video_b64 else b""),
        # Maintain `frames` as face-sized stream for backward compatibility
        "frames": frame_paths_face,
        "frames_clip": frame_paths_clip,
        "frames_face": frame_paths_face,
        "audio_b64": b64_audio,
        "segments": segments,
        "total_duration": duration,
        "sample_fps": effective_fps,
        "source_id": source_id,
    }
    ctx["slice"] = out
    return out


def _select_rep_indices(n_frames: int, k: int) -> list[int]:
    if n_frames <= 0 or k <= 0:
        return []
    if n_frames <= k:
        return list(range(n_frames))
    step = n_frames / float(k)
    return [min(n_frames - 1, int(i * step + step / 2.0)) for i in range(k)]


def _decode_b64_image(val: str):
    """Load image from base64 string or filesystem path; return PIL RGB image."""
    from PIL import Image  # type: ignore
    import os as _os
    import base64 as _b64
    import io
    try:
        if isinstance(val, str) and _os.path.exists(val):
            return Image.open(val).convert("RGB")
    except Exception:
        pass
    raw = _b64.b64decode(val)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def _jpeg_bytes(img, width: int = 256, quality: int = 80) -> bytes:
    from PIL import Image  # type: ignore
    import io
    w, h = img.size
    if width > 0 and w > width:
        new_h = int(h * (width / float(w)))
        img = img.resize((width, max(1, new_h)), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _sha256(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _ensure_b64_from_input(val: str) -> str:
    """Return base64 string from either base64 input or file path."""
    import os as _os
    import base64 as _b64
    try:
        if isinstance(val, str) and _os.path.exists(val):
            with open(val, "rb") as f:
                return _b64.b64encode(f.read()).decode("utf-8")
    except Exception:
        pass
    return val


def step_vision(ctx: Dict[str, Any]) -> Dict[str, Any]:
    try:
        op = get_operator("vision")
    except Exception:
        op = None
    if callable(op):
        out = op(ctx) or {}
        ctx["vision"] = out
        return out

    # Prefer explicit face-sized frames if available
    frames = (ctx.get("slice") or {}).get("frames_face") or (ctx.get("slice") or {}).get("frames") or []
    segments = _segments_from_ctx(ctx)
    sample_fps = float((ctx.get("slice") or {}).get("sample_fps") or 0.0)
    if not frames:
        _fail(ctx, "mema.vision.required_frames_missing", "no frames provided for vision step")
        ctx["vision"] = {"id2faces": {}, "semantic_nodes": []}
        return ctx["vision"]

    vg = _ensure_videograph(ctx)
    cfg = _ensure_processing_config(ctx)
    cache_base = ctx.get("orchestrator_config", {}).get("cache_dir", ".cache/memorization")
    rctx = ctx.get("routing_ctx", {}) or {}
    tenant_key = _slugify(str(rctx.get("tenant_id") or "default"))
    run_key = _slugify(str(rctx.get("run_id") or (ctx.get("video_path") or "run")))
    cache_dir = os.path.join(str(cache_base), tenant_key, run_key)
    os.makedirs(cache_dir, exist_ok=True)
    cluster_min_size = int(cfg.get("face_cluster_min_size", 0))
    cache_name = f"faces_min{cluster_min_size}.json"
    save_path = os.path.join(cache_dir, cache_name)
    if bool((ctx.get("routing_ctx") or {}).get("refresh_faces")) and os.path.exists(save_path):
        try:
            os.remove(save_path)
        except OSError:
            pass

    mema_cfg = load_memorization_config()
    vision_cfg = ((mema_cfg.get("pipeline") or {}).get("vision") or {})
    face_stride = int(vision_cfg.get("face_stride", 1))
    face_max_per_seg = int(vision_cfg.get("face_max_frames_per_segment", 0))

    extractor = VisionExtractor()
    try:
        with _suppress_native_output():
            face_result = extractor.detect_faces(
                vg=vg,
                frames=frames,
                segments=segments,
                cache_path=save_path,
                sample_fps=sample_fps,
                stride=face_stride,
                max_frames_per_segment=face_max_per_seg,
                artifacts_dir=str((ctx.get("orchestrator_config") or {}).get("artifacts_dir") or ".artifacts/memorization"),
            )
    except Exception as e:
        print(f"[DEBUG] Face detection error: {type(e).__name__}: {e}")
        if _require(ctx, "faces"):
            _fail(ctx, "mema.vision.faces.failed", f"{type(e).__name__}: {e}")
        try:
            logger.error(
                "mema.vision.faces.error",
                extra={
                    "event": "mema.vision.faces.error",
                    "entity": "vision",
                    "verb": "faces",
                    "status": "error",
                    "reason": str(e),
                },
                exc_info=True,
            )
        except Exception:
            pass
        face_result = VisionExtractionResult()

    id2faces = face_result.id2faces
    dets = ctx.setdefault("detections", {})
    for det_type, arr in (face_result.detections or {}).items():
        dets.setdefault(det_type, [])
        dets[det_type].extend(arr)
    if face_result.clusters:
        ctx["clusters"] = face_result.clusters
    evidence_accum: List[Any] = list(face_result.evidences)
    try:
        face_det_count = len((face_result.detections or {}).get("face", []))
        print(f"[DEBUG] face_result evidences={len(evidence_accum)}, face_dets={face_det_count}")
    except Exception:
        pass
    semantic_nodes: List[Dict[str, Any]] = []
    rctx = ctx.get("routing_ctx", {}) or {}

    def _register_semantic(label: str, meta: Dict[str, Any]) -> None:
        metadata = dict(meta)
        contents = metadata.pop("contents", None)
        if not contents:
            contents = [label]
        elif isinstance(contents, list):
            contents = [str(label) for label in contents]
        else:
            contents = [str(contents)]
        # Optional label normalization (synonyms/bilingual mapping)
        try:
            rctx = ctx.get("routing_ctx", {}) or {}
            if bool(rctx.get("normalize_labels", True)):
                from modules.shared.lib.label_normalization import normalize_label  # type: ignore
                contents = [normalize_label(c) for c in contents]
        except Exception:
            pass
        metadata["contents"] = contents
        node_id = vg.add_semantic_node(metadata)
        semantic_nodes.append({"node_id": node_id, "clip_id": metadata.get("clip_id")})

    objects_result: Dict[str, Any] = {}
    enable_objects = rctx.get("enable_object")
    if enable_objects is None:
        enable_objects = True
    if (not bool(enable_objects)) and _require(ctx, "objects"):
        _fail(ctx, "mema.vision.objects.required_disabled", "enable_object is false but objects is required")
    object_detection_output: Dict[str, List[Dict[str, Any]]] = {}
    source_id = (ctx.get("slice") or {}).get("source_id") or (ctx.get("video_path") or "unknown")
    if bool(enable_objects):
        try:
            obj_op = get_operator("objects")
        except Exception:
            obj_op = None
        extractor_for_objects = extractor
        if callable(obj_op):
            try:
                objects_result = obj_op(ctx) or {}
                extractor_for_objects = VisionExtractor(object_detector=lambda _ctx: objects_result)
            except Exception as e:
                if _require(ctx, "objects"):
                    _fail(ctx, "mema.vision.objects.failed", f"{type(e).__name__}: {e}")
                try:
                    logger.error(
                        "mema.vision.objects.error",
                        extra={
                            "event": "mema.vision.objects.error",
                            "entity": "vision",
                            "verb": "objects",
                            "status": "error",
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
                objects_result = {}
        object_result = extractor_for_objects.detect_objects(
            ctx=ctx,
            segments=segments,
            sample_fps=sample_fps,
            source_id=source_id,
        )
        # Enrich object detections with coarse color tags (best-effort).
        color_map: Dict[str, str] = {}
        try:
            from modules.memorization_agent.application.services.color_utils import infer_color_from_bbox

            color_frames = (ctx.get("slice") or {}).get("frames_clip") or frames or []
            frame_cache: Dict[int, Any] = {}
            for det in object_result.detections.get("object", []) or []:
                bbox = det.get("bbox")
                if not bbox:
                    continue
                try:
                    frame_id = int(det.get("frame_id", -1))
                except Exception:
                    frame_id = -1
                if frame_id < 0 or frame_id >= len(color_frames):
                    continue
                img = frame_cache.get(frame_id)
                if img is None:
                    try:
                        img = _decode_b64_image(color_frames[frame_id])
                    except Exception:
                        img = None
                    if img is None:
                        continue
                    frame_cache[frame_id] = img
                color = infer_color_from_bbox(img, bbox)
                if color:
                    det["color"] = color
                    det_id = det.get("id")
                    if det_id:
                        color_map[str(det_id)] = color
        except Exception:
            color_map = {}
        if color_map:
            try:
                updated_evs = []
                for ev in object_result.evidences:
                    if str(getattr(ev, "subtype", "")).lower() == "object" and ev.id in color_map:
                        updated_evs.append(ev.with_extras(color=color_map[ev.id]))
                    else:
                        updated_evs.append(ev)
                object_result.evidences = updated_evs
            except Exception:
                pass
        object_detection_output = object_result.detections
        evidence_accum.extend(object_result.evidences)
        objects_result = {"detections": object_result.detections.get("object", [])}
        for det in objects_result.get("detections", []) or []:
            label = det.get("label")
            if not label:
                continue
            frame_id = int(det.get("frame_id", -1))
            clip_info = _clip_for_frame(segments, frame_id) if frame_id >= 0 else None
            clip_id = clip_info[0] if clip_info else None
            timestamp = det.get("timestamp")
            meta = {
                "contents": [str(label)],
                "score": float(det.get("score", 0.0)),
                "source": "objects",
            }
            color = det.get("color")
            if color:
                meta["color"] = str(color)
                meta["contents"] = [f"{color} {label}", str(label)]
            if clip_id is not None:
                meta["clip_id"] = clip_id
            if timestamp is not None:
                meta["timestamp"] = timestamp
            if frame_id >= 0:
                meta["frame_id"] = frame_id
            _register_semantic(str(label), meta)

    try:
        dets = ctx.setdefault("detections", {})
        if "object" not in dets and object_detection_output.get("object"):
            dets["object"] = list(object_detection_output.get("object") or [])
    except Exception:
        pass

    scenes_result: Dict[str, Any] = {}
    enable_scenes = rctx.get("enable_scene")
    if enable_scenes is None:
        enable_scenes = True
    if (not bool(enable_scenes)) and _require(ctx, "scene"):
        _fail(ctx, "mema.vision.scene.required_disabled", "enable_scene is false but scene is required")
    if bool(enable_scenes):
        try:
            scene_op = get_operator("scene")
        except Exception:
            scene_op = None
        if callable(scene_op):
            try:
                scenes_result = scene_op(ctx) or {}
            except Exception as e:
                if _require(ctx, "scene"):
                    _fail(ctx, "mema.vision.scene.failed", f"{type(e).__name__}: {e}")
                try:
                    logger.error(
                        "mema.vision.scene.error",
                        extra={
                            "event": "mema.vision.scene.error",
                            "entity": "vision",
                            "verb": "scene",
                            "status": "error",
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
                try:
                    import logging as _rootlog
                    _rootlog.error("mema.vision.scene.error")
                except Exception:
                    pass
                scenes_result = {}
        else:
            try:
                from modules.memorization_agent.ops.scene_classify_clip import clip_scene_operator

                scenes_result = clip_scene_operator(ctx) or {}
            except Exception as e:
                if _require(ctx, "scene"):
                    _fail(ctx, "mema.vision.scene.failed", f"{type(e).__name__}: {e}")
                try:
                    logger.error(
                        "mema.vision.scene.error",
                        extra={
                            "event": "mema.vision.scene.error",
                            "entity": "vision",
                            "verb": "scene",
                            "status": "error",
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
                try:
                    import logging as _rootlog
                    _rootlog.error("mema.vision.scene.error")
                except Exception:
                    pass
                scenes_result = {}
        scene_label_store = ctx.setdefault("scene_labels", []) if scenes_result.get("scenes") else None
        for scene in scenes_result.get("scenes", []) or []:
            label = scene.get("label")
            if not label:
                continue
            clip_id = scene.get("segment_index")
            meta = {
                "contents": [str(label)],
                "score": float(scene.get("score", 0.0)),
                "source": "scene",
            }
            if clip_id is not None:
                meta["clip_id"] = int(clip_id)
            _register_semantic(str(label), meta)
            if scene_label_store is not None:
                scene_label_store.append(
                    {
                        "clip_id": int(clip_id) if clip_id is not None else None,
                        "label": str(label),
                        "score": float(scene.get("score", 0.0)),
                    }
                )

    # Segment-level clip_image aggregation + representative thumbnails (K<=3)
    try:
        # This block uses OpenCLIP by default (via memory embedding settings) and may attempt to
        # download weights on first run. Allow disabling for offline / minimal pipeline runs.
        rctx2 = ctx.get("routing_ctx", {}) or {}
        enable_clip_image = rctx2.get("enable_clip_image")
        if enable_clip_image is None:
            enable_clip_image = str(os.getenv("MEMA_PIPELINE_ENABLE_CLIP_IMAGE", "1")).strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
        if not bool(enable_clip_image):
            raise RuntimeError("clip_image_disabled")

        segs = _segments_from_ctx(ctx)
        frames_all = (ctx.get("slice") or {}).get("frames_clip") or (ctx.get("slice") or {}).get("frames") or []
        if segs and frames_all:
            cfg_mem = load_memory_config()
            emb_root = ((cfg_mem.get("memory", {}) or {}).get("vector_store", {}) or {}).get("embedding", {}) or {}
            clip_cfg = emb_root.get("clip_image") or emb_root.get("image") or {}
            clip_embed = build_image_embedding_from_settings(clip_cfg)
            art_dir = (ctx.get("orchestrator_config") or {}).get("artifacts_dir", ".artifacts/memorization")
            thumb_root = os.path.join(str(art_dir), "thumbnails")
            ensure_dir(thumb_root)
            # Build blob store from memorization config (fs default)
            mema_cfg = load_memorization_config()
            store_cfg = ((mema_cfg.get("pipeline") or {}).get("thumbnails") or {}).get("storage")
            try:
                blob_store = build_blob_store(store_cfg, default_fs_dir=thumb_root)
            except Exception:
                # fallback to FS
                blob_store = FSBlobStore({"root_dir": thumb_root})
            seg_vectors: dict[int, list[float]] = {}
            seg_thumbs: dict[int, list[str]] = {}
            for seg in segs:
                sidx = int(seg.get("index", 0))
                fs = int(seg.get("frame_start", 0)); fe = int(seg.get("frame_end", -1))
                if fe < fs:
                    continue
                frame_ids = list(range(fs, fe + 1))
                if not frame_ids:
                    continue
                # sample up to N frames for aggregation (configurable)
                agg_cfg = ((mema_cfg.get("pipeline") or {}).get("aggregation") or {})
                sample_cap_cfg = int(agg_cfg.get("sample_cap", 12))
                sample_cap = max(1, min(sample_cap_cfg, len(frame_ids)))
                step = max(1, int(len(frame_ids) / sample_cap))
                sample_ids = frame_ids[::step][:sample_cap]
                vecs: list[list[float]] = []
                # simple LRU cache for clip_image vectors across frames
                _vec_cache: dict[str, list[float]] = {}
                # Prepare batch for frames missing in cache
                to_calc_idx: list[int] = []
                to_calc_b64: list[str] = []
                for fid in sample_ids:
                    try:
                        src = frames_all[fid]
                        b64s = _ensure_b64_from_input(src)
                        hk = None
                        try:
                            hk = average_hash_b64(b64s)
                        except Exception:
                            hk = None
                        if hk and hk in _vec_cache:
                            vecs.append(_vec_cache[hk])
                        else:
                            to_calc_idx.append(fid)
                            to_calc_b64.append(b64s)
                    except Exception:
                        continue
                if to_calc_b64:
                    # Batch encode if available; else fallback per-item
                    batch_fn = getattr(clip_embed, "encode_many", None)
                    if callable(batch_fn):
                        try:
                            out_vecs = batch_fn(to_calc_b64)
                        except Exception:
                            out_vecs = []
                    else:
                        out_vecs = [clip_embed(s) for s in to_calc_b64]
                    # Merge back and update cache
                    for s, v in zip(to_calc_b64, out_vecs):
                        try:
                            hk = average_hash_b64(s)
                        except Exception:
                            hk = None
                        if isinstance(v, list) and v:
                            vecs.append(v)
                            if hk:
                                _vec_cache[hk] = v
                # mean pool
                if vecs:
                    try:
                        import numpy as _np
                        arr = _np.array(vecs, dtype=_np.float32)
                        mean_vec = arr.mean(axis=0).astype(_np.float32).ravel().tolist()
                        seg_vectors[sidx] = [float(x) for x in mean_vec]
                    except Exception:
                        pass
                # representative thumbnails up to K (configurable, default 3)
                thumbs_cfg = ((mema_cfg.get("pipeline") or {}).get("thumbnails") or {})
                k_thumbs = int(thumbs_cfg.get("count", 3))
                rep_ids = _select_rep_indices(len(frame_ids), max(1, k_thumbs))
                urls: list[str] = []
                _bytes_saved = 0
                for rid in rep_ids:
                    fid = frame_ids[rid]
                    try:
                        img = _decode_b64_image(frames_all[fid])
                        w_th = int(thumbs_cfg.get("width", 256))
                        q_th = int(thumbs_cfg.get("jpeg_quality", 80))
                        jpeg = _jpeg_bytes(img, width=max(1, w_th), quality=max(1, min(100, q_th)))
                        _bytes_saved += len(jpeg)
                        h = _sha256(jpeg)
                        fn = f"{h}.jpg"
                        url_or_path = blob_store.save_bytes(jpeg, fn, subdir=None)
                        # If FS and base_url configured, get public URL
                        try:
                            url_or_path = blob_store.get_url(url_or_path)
                        except Exception:
                            pass
                        urls.append(url_or_path)
                    except Exception:
                        continue
                if urls:
                    seg_thumbs[sidx] = urls
                    # metrics (best-effort)
                    try:
                        from modules.memory.application.metrics import inc as _inc, add as _add
                        _inc("thumbnails_saved_total", len(urls))
                        _add("thumbnails_saved_bytes_total", float(_bytes_saved))
                    except Exception:
                        pass
            if seg_vectors:
                ctx["segment_clip_image"] = seg_vectors
            # Zero-shot labels from clip_image segment vectors (optional, fast)
            try:
                zcfg = ((mema_cfg.get("pipeline") or {}).get("zero_shot") or {})
                z_enabled = bool(zcfg.get("enabled", True))
                if z_enabled and seg_vectors:
                    # label bank: use provided zero_shot.labels or union of scene/objects labels
                    labels = list(zcfg.get("labels") or [])
                    if not labels:
                        labels = list(set(
                            (mema_cfg.get("pipeline", {}).get("scene", {}).get("labels") or []) +
                            (mema_cfg.get("pipeline", {}).get("objects", {}).get("labels") or [])
                        ))
                    labels = [str(x) for x in labels if str(x).strip()]
                    if labels:
                        # Encode label prompts via CLIP text encoder
                        prompts = [str(zcfg.get("prompt_template", "a photo of a {label}")).format(label=l) for l in labels]
                        batch_fn = getattr(clip_embed, "encode_many", None)
                        if callable(batch_fn):
                            txt_vecs = batch_fn(prompts)
                        else:
                            txt_vecs = [clip_embed(p) for p in prompts]
                        # Normalize best-effort and compute cosine via dot (vectors are L2-normalized in embedder)
                        import numpy as _np
                        T = _np.array(txt_vecs, dtype=_np.float32)
                        for sidx, ivec in seg_vectors.items():
                            try:
                                v = _np.array(ivec, dtype=_np.float32)
                                sims = (T @ v).tolist()
                                k = int(zcfg.get("top_k", 1))
                                min_s = float(zcfg.get("min_score", 0.25))
                                top = sorted([(i, float(s)) for i, s in enumerate(sims)], key=lambda x: -x[1])[:max(1, k)]
                                for li, sc in top:
                                    if sc < min_s:
                                        continue
                                    _register_semantic(labels[li], {"clip_id": int(sidx), "score": float(sc), "source": "zero_shot"})
                            except Exception:
                                continue
            except Exception:
                pass
            if seg_thumbs:
                ctx["segment_thumbnails"] = seg_thumbs
            # enforce retention (TTL/quotas) for thumbnails
            try:
                mema_cfg = load_memorization_config()
                thumbs_cfg = ((mema_cfg.get("pipeline") or {}).get("thumbnails") or {})
                ttl_s = thumbs_cfg.get("ttl_seconds")
                max_files = thumbs_cfg.get("max_files")
                max_bytes = thumbs_cfg.get("max_bytes")
                # coerce types safely
                def _as_int(x, default=None):
                    try:
                        return int(x) if x is not None and str(x).strip() != "" else default
                    except Exception:
                        return default
                ttl_s = _as_int(ttl_s, None)
                max_files = _as_int(max_files, None)
                max_bytes = _as_int(max_bytes, None)
                if any(v is not None for v in (ttl_s, max_files, max_bytes)):
                    # If store supports retention, use its method; else fallback to FS utility
                    try:
                        blob_store.enforce_retention(ttl_seconds=ttl_s, max_files=max_files, max_bytes=max_bytes)
                    except Exception:
                        enforce_retention(thumb_root, ttl_seconds=ttl_s, max_files=max_files, max_bytes=max_bytes)
            except Exception:
                pass
    except Exception:
        pass

    if evidence_accum:
        ctx.setdefault("evidences", []).extend(evidence_accum)
    vision_out = {
        "id2faces": id2faces,
        "semantic_nodes": semantic_nodes,
        "detections": ctx.get("detections"),
        "evidences": ctx.get("evidences"),
        "clusters": ctx.get("clusters"),
        "segments": ctx.get("segments"),
    }
    # Debug: 打印语义标签与场景的概要（帮助定位检索词是否与图谱一致）
    try:
        vg = _ensure_videograph(ctx)
        label_counts: Dict[str, int] = {}
        for n in semantic_nodes:
            nid = n.get("node_id")
            node = getattr(vg, "nodes", {}).get(nid)
            if not node:
                continue
            try:
                lab = (node.metadata.get("contents") or [None])[0]
                if isinstance(lab, str) and lab:
                    key = lab.strip().lower()
                    label_counts[key] = 1 + int(label_counts.get(key, 0))
            except Exception:
                continue
        if label_counts:
            top = sorted(label_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
            print("🔎 语义标签 Top-15:", ", ".join([f"{k}({v})" for k, v in top]))
        # 场景概要（如已启用 scene 算子）
        scene_counts: Dict[str, int] = {}
        for n in semantic_nodes:
            nid = n.get("node_id")
            node = getattr(vg, "nodes", {}).get(nid)
            if not node:
                continue
            try:
                src = (node.metadata or {}).get("source")
                if src == "scene":
                    lab = (node.metadata.get("contents") or [None])[0]
                    if isinstance(lab, str) and lab:
                        k = lab.strip().lower()
                        scene_counts[k] = 1 + int(scene_counts.get(k, 0))
            except Exception:
                continue
        if scene_counts:
            top_s = sorted(scene_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
            print("🎬 场景 Top-10:", ", ".join([f"{k}({v})" for k, v in top_s]))
    except Exception:
        pass
    ctx["vision"] = vision_out
    return vision_out


def step_audio(ctx: Dict[str, Any]) -> Dict[str, Any]:
    # operator plugin first
    try:
        op = get_operator("audio")
    except Exception:
        op = None
    if callable(op):
        try:
            out = op(ctx) or {}
        except Exception as e:
            try:
                logger.error(
                    "mema.audio.operator.error",
                    extra={
                        "event": "mema.audio.operator.error",
                        "entity": "audio",
                        "verb": "operator",
                        "status": "error",
                        "reason": str(e),
                    },
                    exc_info=True,
                )
            except Exception:
                pass
            try:
                import logging as _rootlog
                _rootlog.error("mema.audio.operator.error")
            except Exception:
                pass
            out = {}
        ctx["audio"] = out
        return out
    rctx = ctx.get("routing_ctx", {}) or {}
    enable_diarization = bool(rctx.get("enable_diarization", False))
    if (not enable_diarization) and _require(ctx, "diarization"):
        _fail(ctx, "mema.audio.diarization.required_disabled", "enable_diarization is false but diarization is required")
    # ASR is controlled by asr.mode; it must not be implicitly disabled by diarization toggle.
    try:
        asr_mode = str(((rctx.get("asr") or {}).get("mode", "local"))).lower()
    except Exception:
        asr_mode = "local"
    audio_b64 = ctx.get("slice", {}).get("audio_b64")
    if not audio_b64:
        if _require(ctx, "asr"):
            _fail(ctx, "mema.audio.asr.required_missing_input", "slice.audio_b64 is missing")
        ctx["audio"] = {}
        ctx.setdefault("_diag", {})
        ctx["_diag"]["audio_skip_reason"] = "missing_audio_b64"
        return {}
    if asr_mode == "off":
        if _require(ctx, "asr"):
            _fail(ctx, "mema.audio.asr.required_disabled", "asr.mode is off but asr is required")
        ctx["audio"] = {}
        ctx.setdefault("_diag", {})
        ctx["_diag"]["audio_skip_reason"] = "asr_mode_off"
        return {}

    # If diarization is disabled, run ASR-only path (no speaker embeddings / voice nodes).
    if not enable_diarization:
        try:
            from modules.memorization_agent.ops.voice_processing import asr_transcribe_with_adapt

            segments, model_used = asr_transcribe_with_adapt(audio_b64, rctx=rctx)
            # Store in id2audios so existing downstream ASR derivation logic can reuse it.
            id2audios = {"asr": list(segments or [])}
            ctx["audio"] = {"id2audios": id2audios, "asr_only": True, "asr_model_used": str(model_used)}
            ctx.setdefault("_diag", {})
            ctx["_diag"]["audio_path"] = "asr_only"
        except Exception as e:
            if _require(ctx, "asr"):
                _fail(ctx, "mema.audio.asr.failed", f"{type(e).__name__}: {e}")
            ctx["audio"] = {}
            ctx.setdefault("_diag", {})
            ctx["_diag"]["audio_skip_reason"] = f"asr_only_failed:{type(e).__name__}"
        # Continue to ASR derivation block below (it reads ctx["audio"].id2audios)
        id2audios = (ctx.get("audio") or {}).get("id2audios", {}) or {}
    else:
        # Full audio pipeline (diarization + speaker embedding + voice nodes)
        # Allow test/dry-run override to avoid heavy deps
        vp_override = ctx.get("voice_processing_override")
        extractor = AudioExtractor(voice_processor=vp_override if callable(vp_override) else None)

        vg = _ensure_videograph(ctx)
        orch_cfg = ctx.get("orchestrator_config", {}) or {}
        cache_base = orch_cfg.get("cache_dir", ".cache/memorization")
        artifacts_dir = orch_cfg.get("artifacts_dir", ".artifacts/memorization")
        tenant_key = _slugify(str(rctx.get("tenant_id") or "default"))
        run_key = _slugify(str(rctx.get("run_id") or (ctx.get("video_path") or "run")))
        cache_dir = os.path.join(str(cache_base), tenant_key, run_key)
        os.makedirs(cache_dir, exist_ok=True)
        save_path = os.path.join(cache_dir, "audios.json")
        try:
            audio_result = extractor.extract(
                vg=vg,
                audio_b64=audio_b64,
                video_b64=ctx.get("slice", {}).get("video_b64"),
                cache_path=save_path,
                segments=_segments_from_ctx(ctx),
                routing_ctx=rctx,
                artifacts_dir=str(artifacts_dir) if artifacts_dir else None,
            )
            id2audios = audio_result.id2audios
            if audio_result.evidences:
                ctx.setdefault("evidences", []).extend(audio_result.evidences)
            ctx.setdefault("_diag", {})
            ctx["_diag"]["audio_path"] = "diarization"
        except Exception as e:
            if _require(ctx, "diarization"):
                _fail(ctx, "mema.audio.diarization.failed", f"{type(e).__name__}: {e}")
            try:
                logger.error(
                    "mema.audio.process.error",
                    extra={
                        "event": "mema.audio.process.error",
                        "entity": "audio",
                        "verb": "process",
                        "status": "error",
                        "reason": str(e),
                    },
                    exc_info=True,
                )
            except Exception:
                pass
            try:
                import logging as _rootlog
                _rootlog.error("mema.audio.process.error")
            except Exception:
                pass
            id2audios = {}
            ctx.setdefault("_diag", {})
            ctx["_diag"]["audio_skip_reason"] = f"diarization_failed:{type(e).__name__}"

        ctx["audio"] = {"id2audios": id2audios}

    # Derive ASR semantic texts for unified text retrieval (optional)
    try:
        segments = _segments_from_ctx(ctx)
        def _tc_to_sec(tc: str) -> float | None:
            t = _parse_timecode(tc)
            try:
                return float(t) if t is not None else None
            except Exception:
                return None
        asr_items: list[dict] = []
        for vid, arr in (id2audios or {}).items():
            for a in (arr or []):
                txt = a.get("asr")
                if not txt:
                    continue
                # map to clip by overlap with segment time range
                st = _tc_to_sec(a.get("start_time"))
                et = _tc_to_sec(a.get("end_time"))
                clip_id = None
                timestamp = None
                if st is not None:
                    timestamp = st
                for seg in segments:
                    s = float(seg.get("start", 0.0)); e = float(seg.get("end", 0.0))
                    if st is None or et is None:
                        # fallback: choose segment containing timestamp
                        if timestamp is not None and s <= timestamp <= e:
                            clip_id = int(seg.get("index", 0))
                            break
                    else:
                        # overlap condition
                        if not (et < s or st > e):
                            clip_id = int(seg.get("index", 0))
                            break
                item = {
                    "text": str(txt),
                    "clip_id": clip_id,
                    "timestamp": timestamp,
                }
                if st is not None:
                    item["start"] = float(st)
                if et is not None:
                    item["end"] = float(et)
                # diarization path: keep voice_id so downstream can create SPOKEN_BY edges
                if str(vid) != "asr":
                    try:
                        matched = a.get("matched_node", vid)
                        item["voice_id"] = str(matched)
                    except Exception:
                        item["voice_id"] = str(vid)
                asr_items.append(item)
        if asr_items:
            ctx["asr_memories"] = asr_items
        elif _require(ctx, "asr"):
            _fail(ctx, "mema.audio.asr.empty", "asr produced no segments/asr_memories")
        # Best-effort: backfill timestamp/clip_id into VG voice nodes using earliest segment
        try:
            vg_local = _ensure_videograph(ctx)
            for vid, arr in (id2audios or {}).items():
                # pick earliest timestamp among this voice's audios
                t_min = None
                for a in (arr or []):
                    st = _tc_to_sec(a.get("start_time"))
                    if st is None:
                        continue
                    if t_min is None or st < t_min:
                        t_min = st
                if t_min is None:
                    continue
                # map earliest ts to a clip_id by segment containment
                v_clip = None
                for seg in segments:
                    s = float(seg.get("start", 0.0)); e = float(seg.get("end", 0.0))
                    if s <= t_min <= e:
                        v_clip = int(seg.get("index", 0))
                        break
                # try direct node id match; fallback to populate all voice nodes missing ts/clip
                updated = False
                try:
                    node = getattr(vg_local, "nodes", {}).get(int(vid))
                    if node and hasattr(node, "metadata"):
                        mdn = dict(getattr(node, "metadata", {}) or {})
                        if "timestamp" not in mdn:
                            mdn["timestamp"] = float(t_min)
                            updated = True
                        if v_clip is not None and "clip_id" not in mdn:
                            mdn["clip_id"] = int(v_clip)
                            updated = True or updated
                        node.metadata = mdn
                except Exception:
                    updated = False
                if not updated:
                    try:
                        for n in getattr(vg_local, "nodes", {}).values():
                            if getattr(n, "type", None) == "voice":
                                mdv = dict(getattr(n, "metadata", {}) or {})
                                chg = False
                                if "timestamp" not in mdv:
                                    mdv["timestamp"] = float(t_min)
                                    chg = True
                                if v_clip is not None and "clip_id" not in mdv:
                                    mdv["clip_id"] = int(v_clip)
                                    chg = True
                                if chg:
                                    n.metadata = mdv
                    except Exception:
                        pass
        except Exception:
            pass
    except Exception:
        pass
    return ctx["audio"]


def step_fusion(ctx: Dict[str, Any]) -> Dict[str, Any]:
    vg = _ensure_videograph(ctx)
    segments = _segments_from_ctx(ctx)
    vision = ctx.get("vision") or {}
    audio = ctx.get("audio") or {}
    id2faces = vision.get("id2faces") or {}
    id2audios = audio.get("id2audios") or {}
    semantic_nodes = vision.get("semantic_nodes") or []

    episodic_nodes: List[Dict[str, Any]] = []
    face_links = 0
    voice_links = 0
    semantic_links = 0

    # voice-face cooccurrence counting across segments
    vf_counts: Dict[int, Dict[int, int]] = {}

    for seg in segments:
        clip_id = int(seg.get("index", 0))
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        frame_start = int(seg.get("frame_start", 0))
        frame_end = int(seg.get("frame_end", frame_start))
        # 注意：不要在 episodic 节点上写入占位性的 contents，否则会污染下游 MemoryEntry.text
        # 仅保留时间锚与片段元信息；若需要可视化标签，使用专用字段 segment_label
        metadata = {
            "segment_label": f"segment#{clip_id} [{start:.2f}-{end:.2f}]",
            "clip_id": clip_id,
            "timestamp": start,
            "start": start,
            "end": end,
            "frame_start": frame_start,
            "frame_end": frame_end,
        }
        episodic_id = vg.add_episodic_node(metadata)
        episodic_nodes.append({"node_id": episodic_id, "clip_id": clip_id})

        # maintain VG.event_sequence_by_clip for downstream temporal mapping
        try:
            seq_map = getattr(vg, "event_sequence_by_clip", None)
            if isinstance(seq_map, dict) and clip_id is not None:
                seq_list = seq_map.get(clip_id)
                if isinstance(seq_list, list):
                    def _seq_ts(nid: int) -> float:
                        try:
                            node_obj = getattr(vg, "nodes", {}).get(int(nid))
                            if node_obj:
                                md = dict(getattr(node_obj, "metadata", {}) or {})
                                # 优先使用 timestamp，其次 start/end
                                if md.get("timestamp") is not None:
                                    return float(md.get("timestamp"))
                                if md.get("start") is not None:
                                    return float(md.get("start"))
                                if md.get("end") is not None:
                                    return float(md.get("end"))
                            # 回退：使用 segment start（当前片段的时间基准）
                        except Exception as e:
                            # 调试日志
                            logger.debug(f"排序异常: node {nid}, error: {e}")
                            pass
                        # 最终回退：使用 segment start 时间
                        return float(start)

                    if len(seq_list) > 1:
                        original_order = list(seq_list)
                        seq_list.sort(key=_seq_ts)
                        # 验证排序是否真的发生了改变（如果节点确实有不同时间戳）
                        if seq_list != original_order:
                            logger.debug(f"Clip {clip_id}: 事件序列已按时间排序 (长度={len(seq_list)})")
                        else:
                            logger.debug(f"Clip {clip_id}: 事件序列无需排序或时间戳相同")
        except Exception as e:
            logger.warning(f"事件序列排序失败 (clip {clip_id}): {e}")
            # 降级策略：即使排序失败，也不影响基本流程
            pass

        # collect faces present in this segment
        faces_in_seg: set[int] = set()
        for faces in id2faces.values():
            for face in faces or []:
                matched = face.get("matched_node") if isinstance(face, dict) else None
                if matched is None:
                    continue
                frame_id = int(face.get("frame_id", -1))
                if frame_id < 0:
                    continue
                if frame_start <= frame_id <= frame_end:
                    mid = int(matched)
                    if vg.add_edge(episodic_id, mid):
                        face_links += 1
                    faces_in_seg.add(mid)

        seg_start = start
        seg_end = end
        # voices present in this segment (overlap by time)
        voices_in_seg: set[int] = set()
        for node_id, audios in id2audios.items():
            matched_node_default = int(node_id)
            for audio_item in audios or []:
                matched = audio_item.get("matched_node", matched_node_default)
                start_ts = _parse_timecode(audio_item.get("start_time"))
                end_ts = _parse_timecode(audio_item.get("end_time"))
                if start_ts is None and end_ts is None:
                    continue
                audio_start = start_ts if start_ts is not None else end_ts
                audio_end = end_ts if end_ts is not None else audio_start
                if audio_end is None:
                    continue
                if audio_end < seg_start or audio_start > seg_end:
                    continue
                if matched is None:
                    matched = matched_node_default
                vid = int(matched)
                if vg.add_edge(episodic_id, vid):
                    voice_links += 1
                voices_in_seg.add(vid)

        for sem in semantic_nodes:
            if sem.get("clip_id") == clip_id:
                if vg.add_edge(sem["node_id"], episodic_id):
                    semantic_links += 1

        # accumulate cooccurrence counts for this segment
        if faces_in_seg and voices_in_seg:
            for v in voices_in_seg:
                row = vf_counts.setdefault(v, {})
                for f in faces_in_seg:
                    row[f] = 1 + int(row.get(f, 0))

    if face_links:
        inc("mema_face_links_total", face_links)
    if episodic_nodes:
        inc("mema_episodic_nodes_total", len(episodic_nodes))
    if voice_links:
        inc("mema_voice_links_total", voice_links)
    if semantic_links:
        inc("mema_semantic_links_total", semantic_links)

    fus = {
        "fused": True,
        "episodic_nodes": episodic_nodes,
        "face_links": face_links,
        "voice_links": voice_links,
        "semantic_links": semantic_links,
    }
    ctx["fusion"] = fus
    if vf_counts:
        ctx["voice_face_counts"] = vf_counts
        # 关键：把“共现统计 → character_mappings”的推导放在融合阶段（纯领域推导），
        # 让后续 mapper 可以在 map() 时注入 character_id；写入层只负责 IO。
        try:
            char_map = getattr(vg, "character_mappings", None)
            if not isinstance(char_map, dict):
                char_map = {}
                setattr(vg, "character_mappings", char_map)
            for vid, row in vf_counts.items():
                best_face = None
                best_cnt = -1
                for fid, cnt in (row or {}).items():
                    if int(cnt) > best_cnt:
                        best_cnt = int(cnt)
                        best_face = int(fid)
                if best_face is None or best_cnt <= 0:
                    continue
                face_tag = f"face_{best_face}"
                voice_tag = f"voice_{int(vid)}"
                auto_char = f"auto_char_face_{best_face}"
                tags = char_map.setdefault(auto_char, [])
                if face_tag not in tags:
                    tags.append(face_tag)
                if voice_tag not in tags:
                    tags.append(voice_tag)
        except Exception:
            pass
    return fus


def step_build_graph(ctx: Dict[str, Any]) -> Dict[str, Any]:
    with stage_span("build_graph", ctx=ctx) as record:
        vg = ctx.get("vg")
        if vg is None:
            from modules.memorization_agent.ops import videograph as vg_mod

            vg = vg_mod.VideoGraph()
            ctx["vg"] = vg
        vg_nodes = dict(getattr(vg, "nodes", {}) or {})
        vg_edges = dict(getattr(vg, "edges", {}) or {})

        node_count = len(vg_nodes)
        node_types: Dict[str, int] = {}
        for node in vg_nodes.values():
            ntype = getattr(node, "type", "unknown")
            node_types[ntype] = node_types.get(ntype, 0) + 1

        seen_pairs: set[Tuple[int, int]] = set()
        edge_types: Dict[str, int] = {}
        unique_edges = 0

        for (src, dst), weight in vg_edges.items():
            if src == dst:
                continue
            key = (int(src), int(dst))
            rev_key = (int(dst), int(src))
            if key in seen_pairs or rev_key in seen_pairs:
                continue
            seen_pairs.add(key)
            seen_pairs.add(rev_key)
            unique_edges += 1

            src_node = vg_nodes.get(int(src))
            dst_node = vg_nodes.get(int(dst))
            src_type = getattr(src_node, "type", "unknown") if src_node else "unknown"
            dst_type = getattr(dst_node, "type", "unknown") if dst_node else "unknown"
            edge_label = f"{src_type}->{dst_type}"
            edge_types[edge_label] = edge_types.get(edge_label, 0) + 1

        graph_density = 0.0
        if node_count > 1:
            graph_density = (2.0 * unique_edges) / (node_count * (node_count - 1))

        record(nodes=node_count, edges=unique_edges)
        snapshot = {
            "vg_nodes": node_count,
            "vg_edges": len(vg_edges),
            "nodes_created": node_count,
            "edges_created": unique_edges,
            "graph_density": graph_density,
            "node_types": node_types,
            "edge_types": edge_types,
        }
        persist_stage_artifact(ctx, "graph_stage_build", snapshot)
        return snapshot


def step_semantic_enhance(ctx: Dict[str, Any]) -> Dict[str, Any]:
    def _load_semantic_mock() -> Optional[Dict[str, Any]]:
        mock_path_env = os.getenv("MEMA_SEMANTIC_MOCK_FILE")
        if mock_path_env:
            mock_path = Path(mock_path_env).expanduser().resolve()
        else:
            mock_path = Path(__file__).resolve().parents[3] / ".artifacts/memorization/interaction_single_mock.json"
        if not mock_path.exists():
            print(f"[LLM semantic][mock] file not found: {mock_path}")
            return None
        try:
            with mock_path.open("r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception as exc:
            print(f"[LLM semantic][mock] failed to load {mock_path}: {exc}")
            return None
        semantic = list(data.get("semantic", []) or [])
        episodic = list(data.get("episodic", []) or [])
        eq_pairs = list(data.get("equivalence", []) or [])
        timeline = data.get("semantic_timeline") or data.get("events") or []
        if timeline and isinstance(timeline, list):
            ctx["semantic_objects"] = timeline
        ctx["semantic_memories"] = semantic
        ctx["episodic_memories"] = episodic
        ctx["semantic_fallback_memories"] = []
        ctx["semantic_llm_debug"] = {
            "mode": "mock",
            "mock_path": str(mock_path),
            "facts": list(semantic),
            "timeline_count": len(timeline) if isinstance(timeline, list) else 0,
        }
        return {
            "semantic_enhance": True,
            "semantic_count": len(semantic),
            "episodic_count": len(episodic),
            "equivalence_pairs": len(eq_pairs),
            "source": "mock",
        }

    mock_enabled = bool(
        str(os.getenv("MEMA_SEMANTIC_MOCK", "")).lower() in ("1", "true", "yes")
        or (ctx.get("routing_ctx", {}).get("llm_semantic", {}) or {}).get("mock")
    )
    if mock_enabled:
        mock_res = _load_semantic_mock()
        if mock_res is not None:
            return mock_res

    # 可通过 routing_ctx.enable_llm_semantic 控制是否启用
    enable = bool(ctx.get("routing_ctx", {}).get("enable_llm_semantic", False))
    if not enable:
        if _require(ctx, "llm_semantic"):
            _fail(ctx, "mema.semantic.required_disabled", "enable_llm_semantic is false but llm_semantic is required")
        ctx["semantic_memories"] = []
        return {"semantic_enhance": False}
    
    # 诊断日志：输出routing_ctx的完整内容
    try:
        rctx = ctx.get("routing_ctx", {})
        print(f"[LLM semantic] routing_ctx keys: {list(rctx.keys())}")
        print(f"[LLM semantic] enable_llm_semantic={rctx.get('enable_llm_semantic')}")
        print(f"[LLM semantic] llm_provider_name={rctx.get('llm_provider_name')}")
        print(f"[LLM semantic] llm_semantic config={rctx.get('llm_semantic')}")
    except Exception as e:
        print(f"[LLM semantic] Error printing routing_ctx: {e}")
    
    # 选择 Provider：ctx.llm_provider 优先；否则根据 routing_ctx.llm_provider_name 选择；默认 DefaultLLMProvider
    provider_origin = "ctx" if "llm_provider" in ctx else "routing_ctx"
    provider: Optional[LLMProvider] = ctx.get("llm_provider")
    if provider is None:
        name = str(ctx.get("routing_ctx", {}).get("llm_provider_name", "default")).lower()
        print(f"[LLM semantic] Provider selection: name='{name}', will_use={'M3Style' if name in ('m3_style', 'm3style') else 'Default'}LLMProvider")
        if name in ("m3_style", "m3style"):
            provider = M3StyleLLMProvider()
        else:
            provider = DefaultLLMProvider()
        provider_origin = "routing_ctx"
    debug_stub = ctx.get("semantic_llm_debug")
    if not isinstance(debug_stub, dict):
        debug_stub = {}
    debug_stub.setdefault("provider_origin", provider_origin)
    debug_stub["provider_class"] = provider.__class__.__name__ if provider else "None"
    # record underlying adapter kind if available (litellm / openrouter_http / google_genai / glm_http)
    try:
        adapter = getattr(provider, "_adapter", None)
        if adapter is not None:
            debug_stub["adapter_kind"] = getattr(adapter, "kind", "unknown")
        elif _require(ctx, "llm_semantic"):
            _fail(ctx, "mema.semantic.adapter_missing", f"{debug_stub.get('provider_class')} has no adapter")
    except Exception:
        pass
    ctx["semantic_llm_debug"] = debug_stub
    # prefer structured if available
    episodic = []
    semantic = []
    eq_pairs = []
    ctx["semantic_fallback_memories"] = []
    if hasattr(provider, "generate_structured"):
        try:
            out = provider.generate_structured(ctx)  # type: ignore[attr-defined]
            episodic = out.get("episodic", []) or []
            semantic = out.get("semantic", []) or []
            # 对于批处理模式，semantic_timeline 包含实际的事件描述（字典格式）
            # 单次调用模式下，semantic_timeline 可能在 _raw 中（_coerce_structured 只提取 episodic/semantic/equivalence）
            semantic_timeline = out.get("semantic_timeline", []) or []
            if not semantic_timeline:
                # 尝试从 _raw 中提取原始结构
                raw_out = out.get("_raw", {}) or {}
                semantic_timeline = raw_out.get("semantic_timeline", []) or raw_out.get("events", []) or []
            if semantic_timeline and not semantic:
                # 从timeline字典中提取text字段作为语义描述字符串列表
                semantic = [str(ev.get("text", "")).strip() for ev in semantic_timeline if ev.get("text")]
            raw_eq_pairs = out.get("equivalence", []) or []
            eq_pairs = []
            dropped_eq = 0
            for item in raw_eq_pairs:
                pair: list[str] | None = None
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    a, b = str(item[0]).strip(), str(item[1]).strip()
                    if a and b:
                        pair = [a, b]
                elif isinstance(item, dict):
                    tag = item.get("tag")
                    ch = item.get("character")
                    if isinstance(tag, str) and isinstance(ch, str):
                        tag = tag.strip()
                        ch = ch.strip()
                        if tag and ch:
                            pair = [tag, ch]
                    elif isinstance(item.get("pair"), (list, tuple)) and len(item.get("pair", [])) == 2:
                        a, b = item["pair"]
                        a_s, b_s = str(a).strip(), str(b).strip()
                        if a_s and b_s:
                            pair = [a_s, b_s]
                if pair:
                    eq_pairs.append(pair)
                else:
                    dropped_eq += 1
            if dropped_eq:
                try:
                    print(f"[LLM semantic] dropped {dropped_eq} invalid equivalence items from provider output")
                except Exception:
                    pass
            # Preserve provider-populated debug fields (e.g. batched raw_batches / attach indices).
            dbg_prev = ctx.get("semantic_llm_debug") or {}
            dbg_new: Dict[str, Any] = dbg_prev if isinstance(dbg_prev, dict) else {}
            dbg_new.update(
                {
                    "mode": "structured",
                    "raw": out.get("_raw", out),  # 使用 _raw 保留完整结构（包含 semantic_timeline）
                    "facts": list(semantic),
                    "semantic_timeline_count": len(semantic_timeline),
                }
            )
            ctx["semantic_llm_debug"] = dbg_new
        except Exception as exc:
            semantic = provider.generate_semantic_memories(ctx)
            dbg_prev = ctx.get("semantic_llm_debug") or {}
            dbg_new: Dict[str, Any] = dbg_prev if isinstance(dbg_prev, dict) else {}
            dbg_new.update({"mode": "structured_error", "error": str(exc), "facts": list(semantic)})
            ctx["semantic_llm_debug"] = dbg_new
    else:
        semantic = provider.generate_semantic_memories(ctx)
        dbg_prev = ctx.get("semantic_llm_debug") or {}
        dbg_new: Dict[str, Any] = dbg_prev if isinstance(dbg_prev, dict) else {}
        dbg_new.update({"mode": "simple", "facts": list(semantic)})
        ctx["semantic_llm_debug"] = dbg_new
    ctx["episodic_memories"] = episodic
    # Fallback: if semantic is empty and enabled, synthesize sentence-like facts from tags
    semantic_fallback = bool((ctx.get("routing_ctx", {}).get("llm_semantic", {}) or {}).get("fallback_from_tags", False))
    tag_fallback: List[str] = []
    if (not semantic) and semantic_fallback:
        try:
            print("[LLM semantic] empty or parse-failed → fallback_from_tags enabled; synthesizing from labels…")
        except Exception:
            pass
        try:
            # derive simple sentences from vision.semantic_nodes grouped by clip_id
            vision = ctx.get("vision") or {}
            nodes = vision.get("semantic_nodes") or []
            by_clip: Dict[int, list[str]] = {}
            for n in nodes:
                cid = n.get("clip_id")
                if cid is None:
                    continue
                # fetch label from VG node metadata.contents if possible
                vg = _ensure_videograph(ctx)
                node_obj = getattr(vg, "nodes", {}).get(n.get("node_id"))
                label = None
                if node_obj is not None:
                    try:
                        label = (node_obj.metadata.get("contents") or [None])[0]
                    except Exception:
                        label = None
                label = label or "object"
                by_clip.setdefault(int(cid), []).append(str(label))
            synthesized: list[str] = []
            for cid, labels in sorted(by_clip.items()):
                uniq = []
                for l in labels:
                    if l not in uniq:
                        uniq.append(l)
                if uniq:
                    synthesized.append(f"clip {cid}: contains {', '.join(uniq[:6])}.")
            if synthesized:
                tag_fallback = synthesized
                semantic = synthesized
        except Exception:
            pass
    if tag_fallback:
        debug = ctx.get("semantic_llm_debug") or {}
        if isinstance(debug, dict):
            debug["fallback_from_tags"] = list(tag_fallback)
            ctx["semantic_llm_debug"] = debug
    if tag_fallback:
        ctx["semantic_fallback_memories"] = list(tag_fallback)
    ctx["semantic_memories"] = semantic
    # 从 LLM 返回中提取 semantic_timeline，结合附图顺序推断时间锚点，写入 ctx.semantic_objects
    try:
        dbg_all = (ctx.get("semantic_llm_debug") or {})
        debug_raw = dbg_all.get("raw") or {}
        timeline = []
        raw_batches = dbg_all.get("raw_batches") if isinstance(dbg_all, dict) else None
        if isinstance(raw_batches, list) and raw_batches:
            # batched: each batch has its own timeline
            timeline = []  # we'll process per batch below
        elif isinstance(debug_raw, dict):
            tl = debug_raw.get("semantic_timeline") or debug_raw.get("events")
            if isinstance(tl, list):
                timeline = tl
        # 计算附图顺序映射 img1/img2 → (frame_id, ts, clip_id)
        r_llm = (ctx.get("routing_ctx", {}) or {}).get("llm_semantic", {}) or {}
        attach_n = 0
        try:
            attach_n = int(r_llm.get("attach_frames", 0))
        except Exception:
            attach_n = 0
        frames_all = (ctx.get("slice") or {}).get("frames") or []
        segments = _segments_from_ctx(ctx)
        sample_fps = float((ctx.get("slice") or {}).get("sample_fps") or 0.0)
        img_map_batches: List[Dict[str, Dict[str, Any]]] = []
        if isinstance(raw_batches, list) and raw_batches:
            attach_idx_batches = list(ctx.get("semantic_attach_indices_batches") or [])
            for bi, idx_list in enumerate(attach_idx_batches):
                m: Dict[str, Dict[str, Any]] = {}
                for k, fid in enumerate(idx_list, start=1):
                    ts = (fid / sample_fps) if (sample_fps > 0) else None
                    clip_info = _clip_for_frame(segments, fid) if segments else None
                    cid = clip_info[0] if clip_info else None
                    m[f"img{k}"] = {"frame_id": fid, "timestamp": ts, "clip_id": cid}
                img_map_batches.append(m)
        else:
            img_map: Dict[str, Dict[str, Any]] = {}
            attach_indices = list(ctx.get("semantic_attach_indices") or [])
            if not attach_indices:
                attach_indices = list(range(min(attach_n, len(frames_all))))
            for k, fid in enumerate(attach_indices, start=1):
                ts = (fid / sample_fps) if (sample_fps > 0) else None
                clip_info = _clip_for_frame(segments, fid) if segments else None
                cid = clip_info[0] if clip_info else None
                img_map[f"img{k}"] = {"frame_id": fid, "timestamp": ts, "clip_id": cid}
        if isinstance(raw_batches, list) and raw_batches:
            objs_all: List[Dict[str, Any]] = []
            for bi, b in enumerate(raw_batches):
                tl = b.get("semantic_timeline") or b.get("events") or []
                if not isinstance(tl, list):
                    continue
                m = img_map_batches[bi] if bi < len(img_map_batches) else {}
                for ev in tl:
                    try:
                        text = str(ev.get("text") or "").strip()
                        if not text:
                            continue
                        imgs = ev.get("images") or []
                        times: List[float] = []
                        clips: List[int] = []
                        for tag in imgs or []:
                            mm = m.get(str(tag))
                            if not mm:
                                continue
                            if mm.get("timestamp") is not None:
                                times.append(float(mm["timestamp"]))
                            if mm.get("clip_id") is not None:
                                clips.append(int(mm["clip_id"]))
                        start = min(times) if times else None
                        end = max(times) if times else None
                        clip_id = None
                        if clips:
                            from collections import Counter
                            clip_id = Counter(clips).most_common(1)[0][0]
                        obj = {"text": text, "time_source": "llm_inferred", "batch_index": bi, "source": "llm"}
                        event_type = ev.get("event_type")
                        action = ev.get("action")
                        actor_tag = ev.get("actor_tag") or ev.get("actor_id")
                        place = ev.get("place") or ev.get("location") or ev.get("scene")
                        if event_type and str(event_type).lower() not in ("null", "none", ""):
                            obj["event_type"] = str(event_type)
                        if action and str(action).lower() not in ("null", "none", ""):
                            obj["action"] = str(action)
                        if actor_tag and str(actor_tag).lower() not in ("null", "none", ""):
                            obj["actor_tag"] = str(actor_tag)
                        if place and str(place).lower() not in ("null", "none", ""):
                            obj["place"] = str(place).strip()
                        if start is not None and end is not None and end >= start:
                            obj["start"] = float(start); obj["end"] = float(end)
                        elif start is not None:
                            obj["timestamp"] = float(start)
                        if clip_id is not None:
                            obj["clip_id"] = int(clip_id)
                        objs_all.append(obj)
                    except Exception:
                        continue
            if objs_all:
                ctx["semantic_objects"] = objs_all
        elif timeline:
            # Process timeline even if img_map is empty (VLM output without time anchoring)
            objs: List[Dict[str, Any]] = []
            for ev in timeline:
                try:
                    text = str(ev.get("text") or "").strip()
                    if not text:
                        continue
                    imgs = ev.get("images") or []
                    times: List[float] = []
                    clips: List[int] = []
                    for tag in imgs or []:
                        m = img_map.get(str(tag))
                        if not m:
                            continue
                        if m.get("timestamp") is not None:
                            times.append(float(m["timestamp"]))
                        if m.get("clip_id") is not None:
                            clips.append(int(m["clip_id"]))
                    start = min(times) if times else None
                    end = max(times) if times else None
                    # 简单多数投票选 clip_id
                    clip_id = None
                    if clips:
                        from collections import Counter
                        clip_id = Counter(clips).most_common(1)[0][0]
                    obj = {"text": text, "time_source": "llm_inferred", "source": "llm"}
                    event_type = ev.get("event_type")
                    action = ev.get("action")
                    actor_tag = ev.get("actor_tag") or ev.get("actor_id")
                    place = ev.get("place") or ev.get("location") or ev.get("scene")
                    if event_type and str(event_type).lower() not in ("null", "none", ""):
                        obj["event_type"] = str(event_type)
                    if action and str(action).lower() not in ("null", "none", ""):
                        obj["action"] = str(action)
                    if actor_tag and str(actor_tag).lower() not in ("null", "none", ""):
                        obj["actor_tag"] = str(actor_tag)
                    if place and str(place).lower() not in ("null", "none", ""):
                        obj["place"] = str(place).strip()
                    if start is not None and end is not None and end >= start:
                        obj["start"] = float(start)
                        obj["end"] = float(end)
                    elif start is not None:
                        obj["timestamp"] = float(start)
                    if clip_id is not None:
                        obj["clip_id"] = int(clip_id)
                    objs.append(obj)
                except Exception:
                    continue
            if objs:
                ctx["semantic_objects"] = objs
        # Fallback: If timeline is empty but semantic (string list) has content,
        # create semantic_objects from the string list directly
        if not ctx.get("semantic_objects") and semantic:
            objs_from_strings: List[Dict[str, Any]] = []
            for idx, text_item in enumerate(semantic):
                if isinstance(text_item, str) and text_item.strip():
                    objs_from_strings.append({
                        "text": text_item.strip(),
                        "source": "llm",
                        "time_source": "llm_inferred",
                        "order": idx,  # Preserve order for potential time inference
                    })
            if objs_from_strings:
                print(f"🔧 [VLM FALLBACK] Created {len(objs_from_strings)} semantic_objects from 'semantic' string list")
                ctx["semantic_objects"] = objs_from_strings
        # 调试信息
        dbg = ctx.get("semantic_llm_debug") or {}
        if isinstance(dbg, dict):
            dbg["images_map"] = img_map
            ctx["semantic_llm_debug"] = dbg
    except Exception:
        pass
    # Debug: 打印语义描述样例与计数，便于检查是否"句子型"足够
    try:
        if semantic:
            samples = ", ".join([str(s)[:48] for s in semantic[:5]])
            print(f"📝 语义描述: {len(semantic)} 条；样例: {samples}")
        else:
            print("📝 语义描述: 0 条（可能仅存在标签型语义）")
    except Exception:
        pass

    # P0-2 Debug: Trace semantic_objects from VLM to verify VLM fields propagation
    try:
        sem_objs = ctx.get("semantic_objects") or []
        if sem_objs:
            vlm_count = sum(1 for o in sem_objs if o.get("source") not in ("asr", "speech", "transcript"))
            asr_count = len(sem_objs) - vlm_count
            print(f"🎯 [VLM TRACE] semantic_objects: total={len(sem_objs)}, vlm={vlm_count}, asr={asr_count}")
            # Sample first VLM object with fields
            for o in sem_objs[:3]:
                src = o.get("source", "unknown")
                et = o.get("event_type")
                act = o.get("action")
                txt = str(o.get("text", ""))[:40]
                print(f"    [{src}] event_type={et}, action={act}, text='{txt}...'")
        else:
            print("🎯 [VLM TRACE] semantic_objects: EMPTY - VLM may not have run or parsing failed")
    except Exception as e:
        print(f"🎯 [VLM TRACE] Error: {e}")

    # 若存在 equivalence pairs（如 ["face_1","character_A"]），先把它们写入 vg.character_mappings，后续 mapper.extract_equivalence_candidates 将引用
    if eq_pairs:
        vg = ctx.get("vg")
        if vg is None:
            from modules.memorization_agent.ops import videograph as vg_mod
            vg = vg_mod.VideoGraph()
            ctx["vg"] = vg
        char_map = getattr(vg, "character_mappings", None)
        if not isinstance(char_map, dict):
            char_map = {}
            setattr(vg, "character_mappings", char_map)
        for a, b in eq_pairs:
            # 允许两种顺序：('face_1','character_A') 或 ('character_A','voice_2')
            def _is_tag(x: str) -> bool:
                s = x.lower()
                return s.startswith("face_") or s.startswith("voice_")
            tag, ch = (a, b) if _is_tag(a) else (b, a)
            char_map.setdefault(ch, [])
            if tag not in char_map[ch]:
                char_map[ch].append(tag)
    return {"semantic_enhance": True, "semantic_count": len(semantic), "episodic_count": len(episodic), "equivalence_pairs": len(eq_pairs)}


# Backward-compatible alias for older notebooks
def step_semantic(ctx: Dict[str, Any]) -> Dict[str, Any]:
    return step_semantic_enhance(ctx)


async def step_write_memory(ctx: Dict[str, Any]) -> Any:
    """Write video graph outputs to Memory Service (vector + graph).

    Extended to emit Graph v0.1 nodes/edges when available:
    - MediaSegment + NEXT_SEGMENT from slicing info
    - Evidence + CONTAINS_EVIDENCE from detection results (faces/objects/voice/ocr)
    - Entity + BELONGS_TO_ENTITY from clustering
    """
    print(f"[DEBUG] step_write_memory called")
    rctx = ctx.get("routing_ctx", {}) or {}
    print(f"[DEBUG] tenant_id: {rctx.get('tenant_id')}")
    print(f"[DEBUG] enable_graph_write: {rctx.get('enable_graph_write', True)}")
    graph_enabled = bool(rctx.get("enable_graph_write", True))
    graph_required = bool(ctx.get("graph_write_required") or rctx.get("graph_write_required"))

    stage_started = time.perf_counter()
    graph_edges_written = 0
    vg = ctx.get("vg")
    mapper = VideoGraphMapper()
    # derive three keys from routing_ctx
    defaults = {}
    rctx = ctx.get("routing_ctx", {}) or {}
    if rctx.get("user_id") is not None:
        defaults["user_id"] = rctx.get("user_id")
    if rctx.get("memory_domain") is not None:
        defaults["memory_domain"] = rctx.get("memory_domain")
    if rctx.get("run_id") is not None:
        defaults["run_id"] = rctx.get("run_id")
    if rctx.get("memory_scope") is not None:
        defaults["memory_scope"] = rctx.get("memory_scope")
    if rctx.get("tenant_id") is not None:
        defaults["tenant_id"] = rctx.get("tenant_id")
    # --- Contract guard: ensure episodic nodes carry human-readable text when structured semantics exist ---
    # 优先使用 semantic_memories（更可靠的语义描述）进行简单映射
    semantic_memories = ctx.get("semantic_memories") or ctx.get("semantic_fallback_memories") or []
    if vg is not None and semantic_memories:
        print(f"[BRIDGE] 找到 {len(semantic_memories)} 条语义描述，尝试映射到episodic节点")
        vg_nodes = getattr(vg, "nodes", {}) or {}
        # 按clip_id分组匹配episodic节点
        nodes_by_clip = {}
        for node in vg_nodes.values():
            if getattr(node, "type", None) == "episodic":
                md = dict(getattr(node, "metadata", {}) or {})
                cid = md.get("clip_id")
                if cid is not None:
                    nodes_by_clip.setdefault(int(cid), []).append(node)

        filled = 0
        for i, text in enumerate(semantic_memories[:309]):  # 最多309个clip
            text = str(text).strip()
            if not text:
                continue
            clip_nodes = nodes_by_clip.get(i, [])
            for node in clip_nodes:
                md = dict(getattr(node, "metadata", {}) or {})
                if not (md.get("contents") or []):
                    md["contents"] = [text]
                    node.metadata = md
                    filled += 1
                    break  # 每个clip只填一个
        print(f"[BRIDGE] 填充了 {filled} 个episodic节点的文本内容")

    # 降级：如果没有semantic_memories，使用复杂的结构化语义匹配
    elif vg is not None:
        structured_sem = list(ctx.get("semantic_objects") or [])
        if structured_sem:
            vg_nodes = getattr(vg, "nodes", {}) or {}
            # 预聚合：clip -> 语义对象列表（含 text/timestamp/start/end）
            sem_by_clip: dict[int, list[dict]] = {}
            for obj in structured_sem:
                try:
                    txt = str(obj.get("text") or "").strip()
                    cid = obj.get("clip_id")
                    if not txt or cid is None:
                        continue
                    sem_by_clip.setdefault(int(cid), []).append(obj)
                except Exception:
                    continue
            # 为每个 episodic 节点填充 contents（仅当为空）
            filled = 0
            missing_ts = 0
            for node in getattr(vg, "nodes", {}).values():
                try:
                    if getattr(node, "type", None) != "episodic":
                        continue
                    md = dict(getattr(node, "metadata", {}) or {})
                    if (md.get("contents") or []):
                        continue  # 已有内容
                    cid = md.get("clip_id")
                    if cid is None or int(cid) not in sem_by_clip:
                        continue
                    start = md.get("start"); end = md.get("end"); ts = md.get("timestamp")
                    if ts is None and start is None and end is None:
                        missing_ts += 1
                    # 从同 clip 的结构化语义中挑选：优先区间重叠；否则按时间最近邻
                    cands = sem_by_clip.get(int(cid)) or []
                    chosen = None
                    def _obj_ts(o):
                        if o.get("timestamp") is not None:
                            return float(o.get("timestamp"))
                        if o.get("start") is not None:
                            return float(o.get("start"))
                        if o.get("end") is not None:
                            return float(o.get("end"))
                        return None
                    if start is not None or end is not None:
                        s = float(start if start is not None else end)
                        e = float(end if end is not None else start)
                        overlap: list[tuple[float, dict]] = []
                        for o in cands:
                            try:
                                obj_start = float(o.get("start")) if o.get("start") is not None else float(o.get("timestamp")) if o.get("timestamp") is not None else None
                                obj_end = float(o.get("end")) if o.get("end") is not None else obj_start
                                if obj_start is None:
                                    continue
                                # 任意重叠视为匹配
                                if not (obj_end < s or obj_start > e):
                                    overlap.append((abs(obj_start - s), o))
                            except Exception:
                                continue
                        if overlap:
                            overlap.sort(key=lambda x: x[0])
                            chosen = overlap[0][1]
                    if chosen is None:
                        # 最近邻
                        best = None
                        base = float(ts) if ts is not None else (float(start) if start is not None else None)
                        for o in cands:
                            t = _obj_ts(o)
                            if t is None or base is None:
                                continue
                            d = abs(float(t) - base)
                            if best is None or d < best[0]:
                                best = (d, o)
                        chosen = best[1] if best else None
                    if chosen is not None:
                        txt = str(chosen.get("text") or "").strip()
                        if txt:
                            md2 = dict(md)
                            md2["contents"] = [txt]
                            node.metadata = md2
                            filled += 1
                except Exception:
                    continue
            # 诊断计数，便于生产排查
            ctx.setdefault("_diag", {})
            ctx["_diag"].update({
                "episodic_text_filled": filled,
                "episodic_missing_time": missing_ts,
                "structured_semantic_by_clip": {k: len(v) for k, v in sem_by_clip.items()},
            })

    # Final fallback: if episodic nodes still have no contents (e.g., ASR/LLM unavailable),
    # synthesize minimal searchable text from segment metadata + linked faces.
    if vg is not None:
        try:
            filled = _ensure_episodic_text_fallback(vg)
            if filled:
                ctx.setdefault("_diag", {})
                ctx["_diag"]["episodic_text_fallback_filled"] = int(filled)
        except Exception:
            pass

    # Before mapping: derive voice->character suggestions via voice-face cooccurrence
    try:
        vf = ctx.get("voice_face_counts") or {}
        if vf:
            # ensure character_mappings dict exists on vg
            if vg is None:
                from modules.memorization_agent.ops import videograph as vg_mod
                vg = vg_mod.VideoGraph()
                ctx["vg"] = vg
            char_map = getattr(vg, "character_mappings", None)
            if not isinstance(char_map, dict):
                char_map = {}
                setattr(vg, "character_mappings", char_map)
            # pick best face per voice and propose mapping to an auto character per face
            for vid, row in vf.items():
                # select face with max count
                best_face = None
                best_cnt = -1
                for fid, cnt in (row or {}).items():
                    if int(cnt) > best_cnt:
                        best_cnt = int(cnt)
                        best_face = int(fid)
                if best_face is None or best_cnt <= 0:
                    continue
                face_tag = f"face_{best_face}"
                voice_tag = f"voice_{vid}"
                auto_char = f"auto_char_face_{best_face}"
                tags = char_map.setdefault(auto_char, [])
                if face_tag not in tags:
                    tags.append(face_tag)
                if voice_tag not in tags:
                    tags.append(voice_tag)
    except Exception:
        pass

    entries, edges = mapper.map(vg, defaults=defaults)
    mapped_entries_count = len(entries)
    mapped_edges_count = len(edges)

    # --- Graph v0.1 assembly ---
    try:
        from modules.memory.contracts.graph_models import (
            MediaSegment as GMediaSegment,
            Evidence as GEvidence,
            Entity as GEntity,
            Event as GEvent,
            Place as GPlace,
            GraphEdge as GEdge,
            GraphUpsertRequest,
            TimeSlice as GTimeSlice,
            UtteranceEvidence as GUtterance,
            PendingEquiv as GPendingEquiv,
        )
        graph_segments: list[GMediaSegment] = []
        graph_evidences: list[GEvidence] = []
        graph_entities: list[GEntity] = []
        graph_events: list[GEvent] = []
        graph_places: list[GPlace] = []
        graph_edges: list[GEdge] = []
        graph_time_slices: list[GTimeSlice] = []
        graph_utterances: list[GUtterance] = []
        graph_pending: list[GPendingEquiv] = []
        edge_keys: set[tuple[str, str, str]] = set()

        def _add_graph_edge(src: str | GEdge, dst: str | None = None, rel: str | None = None, weight: float | None = None) -> None:
            # Accept either a prebuilt GraphEdge or bare components; preserve weight/metadata
            if isinstance(src, GEdge):
                edge = src
            else:
                edge = GEdge(
                    src_id=src,
                    dst_id=dst or "",
                    rel_type=rel or "",
                    weight=weight,
                )
            if edge.tenant_id is None:
                edge.tenant_id = tenant_id
            key = (edge.src_id, edge.dst_id, edge.rel_type)
            if key in edge_keys:
                return
            graph_edges.append(edge)
            edge_keys.add(key)

        # Derive tenant from routing_ctx; schema requires tenant_id.
        tenant_id = str(rctx.get("tenant_id") or "default")
        try:
            GraphUpsertRequest.model_rebuild()
        except Exception:
            pass

        # MediaSegment from slicing metadata in ctx
        slices = _segments_from_ctx(ctx)
        slice_source = (ctx.get("slice") or {}).get("source_id") or (ctx.get("video_path") or "unknown")
        clip_to_segment_id: Dict[int, str] = {}
        segment_meta_by_id: Dict[str, Dict[str, Any]] = {}
        detections_map: Dict[str, Dict[str, Any]] = {}
        for det_type, arr in (ctx.get("detections") or {}).items():
            if not isinstance(arr, list):
                continue
            for item in arr or []:
                det_id = item.get("id") or item.get("uuid")
                if det_id:
                    detections_map[str(det_id)] = item
        for idx, sl in enumerate(slices):
            try:
                seg_id = str(sl.get("segment_id") or sl.get("id") or f"seg_{idx}")
                src_id = str(sl.get("source_id") or slice_source)
                start = float(sl.get("start"))
                end = float(sl.get("end"))
                graph_segments.append(
                    GMediaSegment(
                        id=seg_id,
                        tenant_id=tenant_id,
                        source_id=src_id,
                        t_media_start=start,
                        t_media_end=end,
                        has_physical_time=False,
                        time_origin="media",
                        modality="video",
                    )
                )
                try:
                    clip_idx = int(sl.get("index", idx))
                    clip_to_segment_id[clip_idx] = seg_id
                except Exception:
                    pass
                segment_meta_by_id[seg_id] = sl
                if idx > 0:
                    _add_graph_edge(graph_segments[idx - 1].id, seg_id, "NEXT_SEGMENT")
            except Exception:
                continue

        # Evidence from detections
        dets = ctx.get("detections") or {}
        evidence_to_segment: Dict[str, str] = {}
        # Debug counts
        try:
            det_total = sum(len(v) for v in dets.values() if isinstance(v, list))
            ctx_ev_len = len(ctx.get("evidences") or [])
            print(f"[DEBUG] detections_total={det_total}, ctx_evidences_len={ctx_ev_len}, detection_keys={list(dets.keys())}")
        except Exception:
            pass
        for det_type, arr in dets.items():
            if not isinstance(arr, list):
                continue
            for i, item in enumerate(arr):
                try:
                    ev_id = str(item.get("id") or item.get("uuid") or f"{det_type}_{i}")
                    # map clip_id -> segment_id if present
                    seg_ref = item.get("segment_id")
                    if seg_ref is None and slices and item.get("clip_id") is not None:
                        try:
                            seg_entry = slices[int(item.get("clip_id"))]
                            seg_ref = seg_entry.get("segment_id") or seg_entry.get("id")
                        except Exception:
                            seg_ref = None
                    ev_obj = GEvidence(
                        id=ev_id,
                        tenant_id=tenant_id,
                        source_id=str(slice_source),
                        algorithm=str(item.get("model") or det_type or "detector"),
                        algorithm_version=str(item.get("version") or "v1"),
                        confidence=float(item.get("score") or item.get("confidence") or 1.0),
                        bbox=str(item.get("bbox")) if item.get("bbox") is not None else None,
                        offset_in_segment=float(item.get("timestamp")) if item.get("timestamp") is not None else None,
                        text=str(item.get("text")) if item.get("text") is not None else None,
                        utterance_id=str(item.get("utterance_id")) if item.get("utterance_id") is not None else None,
                        subtype=det_type,
                        extras=item.get("extras") or None,
                    )
                    graph_evidences.append(ev_obj)
                    if seg_ref:
                        _add_graph_edge(str(seg_ref), ev_id, "CONTAINS_EVIDENCE")
                        evidence_to_segment[ev_id] = str(seg_ref)
                except Exception:
                    continue

        # Also merge evidences from extractors (audio, vision) stored in ctx["evidences"]
        # These are GraphEvidence domain objects created by AudioExtractor and VisionExtractor
        ctx_evidences = ctx.get("evidences") or []

        def _norm_voice_tag(val: object) -> str | None:
            if val is None:
                return None
            s = str(val).strip()
            if not s:
                return None
            if s.startswith("voice_"):
                return s
            if s.isdigit():
                return f"voice_{s}"
            return f"voice_{s}"

        def _voice_utterance_id(ev: Any) -> str | None:
            try:
                if str(getattr(ev, "subtype", "") or "").lower() != "voice":
                    return None
                extras = getattr(ev, "extras", None) or {}
                speaker_tag = _norm_voice_tag(extras.get("voice_tag") or extras.get("speaker_id"))
                if not speaker_tag:
                    return None
                text = str(getattr(ev, "text", "") or "").strip()
                if not text:
                    return None
                start = extras.get("start_time")
                if start is None:
                    start = getattr(ev, "offset_in_segment", None)
                end = extras.get("end_time")
                from modules.memorization_agent.domain.stable_ids import stable_utterance_id

                return stable_utterance_id(
                    source_id=str(getattr(ev, "source_id", None) or slice_source),
                    segment_id=str(getattr(ev, "segment_id", None) or "") or None,
                    speaker_track_id=str(speaker_tag),
                    t_start=float(start) if start is not None else None,
                    t_end=float(end) if end is not None else None,
                    raw_text=text,
                )
            except Exception:
                return None

        # P0-1: Tenant-scoped global Person identity (face/voice embedding -> stable person_id).
        person_tag_to_person_id: Dict[str, str] = {}
        try:
            identity_cfg = rctx.get("identity") or {}
            if not isinstance(identity_cfg, dict):
                identity_cfg = {}
            if bool(identity_cfg.get("enable", True)) and ctx_evidences:
                db_path = str(identity_cfg.get("db_path") or "").strip()
                if not db_path:
                    cache_dir = (ctx.get("orchestrator_config", {}) or {}).get("cache_dir", ".cache/memorization")
                    os.makedirs(str(cache_dir), exist_ok=True)
                    db_path = os.path.join(str(cache_dir), "identity_registry.sqlite3")
                from modules.memorization_agent.adapters.sqlite_identity_registry import SqliteIdentityRegistry
                from modules.memorization_agent.application.services.identity_resolution import resolve_person_id_map, PersonIdInfo

                reg = SqliteIdentityRegistry(db_path)
                vg_local = ctx.get("vg")
                char_map = getattr(vg_local, "character_mappings", None) if vg_local is not None else None
                if not isinstance(char_map, dict):
                    char_map = None
                person_tag_to_person_id_info = await resolve_person_id_map(
                    tenant_id=str(tenant_id),
                    evidences=list(ctx_evidences),
                    character_mappings=char_map,
                    registry=reg,
                    face_cosine_threshold=float(identity_cfg.get("face_cosine_threshold", 0.75) or 0.75),
                    voice_cosine_threshold=float(identity_cfg.get("voice_cosine_threshold", 0.85) or 0.85),
                    return_embeddings=True,  # P3: Get embeddings for TKG vector writes
                )
                # Build simple tag->pid map for backward compatibility
                person_tag_to_person_id = {
                    tag: (info.person_id if isinstance(info, PersonIdInfo) else str(info))
                    for tag, info in person_tag_to_person_id_info.items()
                }
                # Store PersonIdInfo for Entity creation with embeddings
                ctx["_person_tag_to_info"] = person_tag_to_person_id_info
        except Exception:
            person_tag_to_person_id = {}
            ctx["_person_tag_to_info"] = {}

        for ev in ctx_evidences:
            try:
                # Convert domain GraphEvidence to GEvidence contract model
                ev_id = str(getattr(ev, "id", None) or f"evidence_{len(graph_evidences)}")
                seg_id = getattr(ev, "segment_id", None)
                voice_utt_id = _voice_utterance_id(ev)
                graph_evidences.append(
                    GEvidence(
                        id=ev_id,
                        tenant_id=tenant_id,
                        source_id=str(getattr(ev, "source_id", None) or slice_source),
                        algorithm=str(getattr(ev, "algorithm", None) or "extractor"),
                        algorithm_version=str(getattr(ev, "algorithm_version", None) or "v1"),
                        confidence=float(getattr(ev, "confidence", 0.0) or 0.0),
                        bbox=str(getattr(ev, "bbox", None)) if getattr(ev, "bbox", None) is not None else None,
                        offset_in_segment=float(getattr(ev, "offset_in_segment", None)) if getattr(ev, "offset_in_segment", None) is not None else None,
                        text=str(getattr(ev, "text", None)) if getattr(ev, "text", None) is not None else None,
                        utterance_id=str(voice_utt_id) if voice_utt_id else None,
                        subtype=str(getattr(ev, "subtype", None) or "unknown"),
                        extras=getattr(ev, "extras", None),
                    )
                )
                if seg_id:
                    _add_graph_edge(str(seg_id), ev_id, "CONTAINS_EVIDENCE")
                    evidence_to_segment[ev_id] = str(seg_id)
            except Exception:
                continue

        # Fallback: if graph_evidences still empty but we had ctx_evidences, force import all
        if not graph_evidences and ctx_evidences:
            print("[DEBUG] graph_evidences empty after merge; forcing import of ctx_evidences")
            for ev in ctx_evidences:
                try:
                    ev_id = str(getattr(ev, "id", None) or f"evidence_{len(graph_evidences)}")
                    seg_id = getattr(ev, "segment_id", None)
                    voice_utt_id = _voice_utterance_id(ev)
                    graph_evidences.append(
                        GEvidence(
                            id=ev_id,
                            tenant_id=tenant_id,
                            source_id=str(getattr(ev, "source_id", None) or slice_source),
                            algorithm=str(getattr(ev, "algorithm", None) or "extractor"),
                            algorithm_version=str(getattr(ev, "algorithm_version", None) or "v1"),
                            confidence=float(getattr(ev, "confidence", 0.0) or 0.0),
                            bbox=str(getattr(ev, "bbox", None)) if getattr(ev, "bbox", None) is not None else None,
                            offset_in_segment=float(getattr(ev, "offset_in_segment", None)) if getattr(ev, "offset_in_segment", None) is not None else None,
                            text=str(getattr(ev, "text", None)) if getattr(ev, "text", None) is not None else None,
                            utterance_id=str(voice_utt_id) if voice_utt_id else None,
                            subtype=str(getattr(ev, "subtype", None) or "unknown"),
                            extras=getattr(ev, "extras", None),
                        )
                    )
                    if seg_id:
                        _add_graph_edge(str(seg_id), ev_id, "CONTAINS_EVIDENCE")
                        evidence_to_segment[ev_id] = str(seg_id)
                except Exception:
                    continue

        def _fallback_person_id_for_voice(voice_tag: str) -> str:
            pid = person_tag_to_person_id.get(voice_tag)
            if pid:
                return str(pid)
            pid = f"person::{tenant_id}::{voice_tag}"
            person_tag_to_person_id[voice_tag] = str(pid)
            return str(pid)

        # Entities from clustering
        clusters = ctx.get("clusters") or []
        if person_tag_to_person_id and isinstance(clusters, list):
            remapped_clusters: list[dict] = []
            merged_by_person: dict[str, dict] = {}
            for c in clusters:
                if not isinstance(c, dict):
                    continue
                old_id = str(c.get("id") or c.get("entity_id") or "").strip()
                pid = person_tag_to_person_id.get(old_id)
                if not pid:
                    remapped_clusters.append(c)
                    continue
                existing = merged_by_person.get(pid)
                if existing is None:
                    new_c = dict(c)
                    new_c["id"] = str(pid)
                    new_c.setdefault("type", "PERSON")
                    if not new_c.get("label"):
                        new_c["label"] = old_id
                    merged_by_person[pid] = new_c
                    remapped_clusters.append(new_c)
                else:
                    evs = list(existing.get("evidence_ids") or [])
                    seen = set(str(e) for e in evs)
                    for eid in c.get("evidence_ids") or []:
                        s = str(eid)
                        if s and s not in seen:
                            evs.append(s)
                            seen.add(s)
                    existing["evidence_ids"] = evs
            clusters = remapped_clusters
        entity_clip_map: Dict[str, set[int]] = {}
        clip_to_entities: Dict[int, set[str]] = {}
        
        # Objects: only whitelisted labels get promoted to Entity(OBJECT); the rest stay as Evidence(object).
        objects_cfg = rctx.get("objects") or {}
        entity_whitelist_raw = objects_cfg.get("entity_whitelist") if isinstance(objects_cfg, dict) else None
        entity_whitelist = (
            {str(x).strip().lower() for x in (entity_whitelist_raw or []) if str(x).strip()}
            if isinstance(entity_whitelist_raw, list)
            else set()
        )
        object_dets = dets.get("object", []) or []
        object_entity_by_label: dict[str, str] = {}
        for det in object_dets:
            label = det.get("label")
            if not label:
                continue
            label_norm = str(label).strip().lower()
            if not label_norm or (not entity_whitelist) or (label_norm not in entity_whitelist):
                continue
            ent_id = object_entity_by_label.get(label_norm)
            if ent_id is None:
                slug = _slugify(label_norm)
                ent_id = f"object_{slug}"
                object_entity_by_label[label_norm] = ent_id
                graph_entities.append(
                    GEntity(
                        id=ent_id,
                        tenant_id=tenant_id,
                        type="OBJECT",
                        cluster_label=str(label),
                        manual_name=str(label),
                        # Scoping metadata for vector search (from routing_ctx)
                        user_id=defaults.get("user_id"),
                        memory_domain=defaults.get("memory_domain"),
                    )
                )
            # Link Evidence(object) -> Entity(OBJECT) with audit edge.
            ev_ref = det.get("id")
            if ev_ref:
                _add_graph_edge(str(ev_ref), ent_id, "BELONGS_TO_ENTITY")
                key_supported = (ent_id, str(ev_ref), "SUPPORTED_BY")
                if key_supported not in edge_keys:
                    graph_edges.append(
                        GEdge(
                            src_id=ent_id,
                            dst_id=str(ev_ref),
                            rel_type="SUPPORTED_BY",
                            tenant_id=tenant_id,
                            src_type="Entity",
                            dst_type="Evidence",
                            layer="fact",
                            role="primary",
                        )
                    )
                    edge_keys.add(key_supported)
            # Track clip presence for object entities
            clip_idx = det.get("clip_id")
            if clip_idx is not None:
                try:
                    clip_to_entities.setdefault(int(clip_idx), set()).add(ent_id)
                except Exception:
                    pass
        
        # Get person_tag_to_info before clusters loop (needed for P3 embeddings)
        person_tag_to_info = ctx.get("_person_tag_to_info", {})
        for j, c in enumerate(clusters):
            try:
                ent_id = str(c.get("id") or c.get("entity_id") or f"entity_{j}")
                # P3: Get embeddings from person_tag_to_info using cluster label (face_N tag)
                _cluster_label = str(c.get("label")) if c.get("label") else None
                _face_emb = None
                _voice_emb = None
                if _cluster_label and person_tag_to_info:
                    _info = person_tag_to_info.get(_cluster_label)
                    if _info and hasattr(_info, "face_embedding"):
                        _face_emb = _info.face_embedding
                        _voice_emb = _info.voice_embedding
                graph_entities.append(
                    GEntity(
                        id=ent_id,
                        tenant_id=tenant_id,
                        type=str(c.get("type") or "PERSON"),
                        cluster_label=_cluster_label,
                        manual_name=str(c.get("name")) if c.get("name") else None,
                        face_embedding=_face_emb,
                        voice_embedding=_voice_emb,
                        # Scoping metadata for vector search (from routing_ctx)
                        user_id=defaults.get("user_id"),
                        memory_domain=defaults.get("memory_domain"),
                    )
                )
                entity_clips: set[int] = set()
                _evidence_ids = c.get("evidence_ids") or []
                for ev_ref in _evidence_ids:
                    try:
                        # BELONGS_TO_ENTITY edge with confidence
                        _add_graph_edge(str(ev_ref), ent_id, "BELONGS_TO_ENTITY")
                        # SUPPORTED_BY edge with additional fields (check dedup first)
                        key_supported = (ent_id, str(ev_ref), "SUPPORTED_BY")
                        if key_supported not in edge_keys:
                            graph_edges.append(
                                GEdge(
                                    src_id=ent_id,
                                    dst_id=str(ev_ref),
                                    rel_type="SUPPORTED_BY",
                                    tenant_id=tenant_id,
                                    src_type="Entity",
                                    dst_type="Evidence",
                                    layer="fact",
                                    role="primary",
                                )
                            )
                            edge_keys.add(key_supported)
                        # Local clip_id processing
                        det_meta = detections_map.get(str(ev_ref))
                        if det_meta and det_meta.get("clip_id") is not None:
                            try:
                                entity_clips.add(int(det_meta["clip_id"]))
                            except Exception:
                                pass
                    except Exception:
                        continue
                entity_clip_map[ent_id] = entity_clips
                for clip_idx in entity_clips:
                    clip_to_entities.setdefault(clip_idx, set()).add(ent_id)
            except Exception as cluster_exc:
                continue

        # Attach voice evidences to canonical (or fallback) person entities (voice -> PERSON).
        if ctx_evidences:
            try:
                existing_ent_ids = {str(getattr(e, "id")) for e in graph_entities if getattr(e, "id", None)}
                # P3: Collect embeddings per person_id from PersonIdInfo
                person_tag_to_info = ctx.get("_person_tag_to_info", {})
                pid_face_emb: Dict[str, list] = {}
                pid_voice_emb: Dict[str, list] = {}
                pid_cluster_label: Dict[str, str] = {}
                for tag, info in person_tag_to_info.items():
                    if hasattr(info, "person_id"):
                        pid = info.person_id
                        if info.face_embedding:
                            pid_face_emb[pid] = info.face_embedding
                        if info.voice_embedding:
                            pid_voice_emb[pid] = info.voice_embedding
                        # Use first face tag as cluster_label
                        if tag.startswith("face_") and pid not in pid_cluster_label:
                            pid_cluster_label[pid] = tag
                        elif tag.startswith("voice_") and pid not in pid_cluster_label:
                            pid_cluster_label[pid] = tag
                
                for pid in set(person_tag_to_person_id.values()):
                    if pid and pid not in existing_ent_ids:
                        _face_emb = pid_face_emb.get(pid)
                        _voice_emb = pid_voice_emb.get(pid)
                        graph_entities.append(
                            GEntity(
                                id=str(pid),
                                tenant_id=tenant_id,
                                type="PERSON",
                                cluster_label=pid_cluster_label.get(pid),
                                manual_name=None,
                                face_embedding=_face_emb,
                                voice_embedding=_voice_emb,
                                # Scoping metadata for vector search (from routing_ctx)
                                user_id=defaults.get("user_id"),
                                memory_domain=defaults.get("memory_domain"),
                            )
                        )
                        existing_ent_ids.add(str(pid))

                for ev in ctx_evidences:
                    try:
                        if str(getattr(ev, "subtype", "") or "").lower() != "voice":
                            continue
                        ev_id = str(getattr(ev, "id", "") or "")
                        if not ev_id:
                            continue
                        extras = getattr(ev, "extras", None) or {}
                        voice_tag = _norm_voice_tag(extras.get("voice_tag") or extras.get("speaker_id"))
                        if not voice_tag:
                            continue
                        pid = _fallback_person_id_for_voice(voice_tag)
                        if pid not in existing_ent_ids:
                            graph_entities.append(
                                GEntity(
                                    id=str(pid),
                                    tenant_id=tenant_id,
                                    type="PERSON",
                                    cluster_label=str(voice_tag),
                                    manual_name=None,
                                    # Scoping metadata for vector search (from routing_ctx)
                                    user_id=defaults.get("user_id"),
                                    memory_domain=defaults.get("memory_domain"),
                                )
                            )
                            existing_ent_ids.add(str(pid))
                        _add_graph_edge(ev_id, str(pid), "BELONGS_TO_ENTITY")
                        key_supported = (str(pid), ev_id, "SUPPORTED_BY")
                        if key_supported not in edge_keys:
                            graph_edges.append(
                                GEdge(
                                    src_id=str(pid),
                                    dst_id=ev_id,
                                    rel_type="SUPPORTED_BY",
                                    tenant_id=tenant_id,
                                    src_type="Entity",
                                    dst_type="Evidence",
                                    layer="fact",
                                    role="primary",
                                )
                            )
                            edge_keys.add(key_supported)
                    except Exception:
                        continue
            except Exception:
                pass

        # Places derived from scene classification
        scene_labels = ctx.get("scene_labels") or []
        clip_to_place: Dict[int, str] = {}
        place_seen: set[str] = set()
        for scene in scene_labels:
            try:
                label = str(scene.get("label") or "").strip()
                if not label:
                    continue
                clip_val = scene.get("clip_id")
                if clip_val is None:
                    continue
                clip_idx = int(clip_val)
                slug = _slugify(label)
                place_id = f"{tenant_id or 'tenant'}::{slug}"
                if place_id not in place_seen:
                    graph_places.append(
                        GPlace(
                            id=place_id,
                            tenant_id=tenant_id,
                            name=label,
                        )
                    )
                    place_seen.add(place_id)
                clip_to_place.setdefault(clip_idx, place_id)
            except Exception:
                continue

        # Places derived from VLM semantic timeline (fallback when scene labels are missing).
        try:
            semantic_objects = ctx.get("semantic_objects") or []
            for obj in semantic_objects:
                place_label = obj.get("place") or obj.get("location") or obj.get("scene")
                if place_label is None:
                    continue
                label = str(place_label).strip()
                if not label:
                    continue
                if label.lower() in ("unknown", "none", "null"):
                    continue
                clip_idx = None
                clip_val = obj.get("clip_id")
                if clip_val is not None:
                    try:
                        clip_idx = int(clip_val)
                    except Exception:
                        clip_idx = None
                if clip_idx is None:
                    seg_id = str(obj.get("segment_id") or "")
                    if "#" in seg_id:
                        try:
                            clip_idx = int(seg_id.rsplit("#", 1)[-1])
                        except Exception:
                            clip_idx = None
                if clip_idx is None or clip_idx in clip_to_place:
                    continue
                label = label[:64]
                slug = _slugify(label)
                if slug == "unknown":
                    digest = hashlib.sha1(label.encode("utf-8")).hexdigest()[:8]
                    slug = f"place-{digest}"
                place_id = f"{tenant_id or 'tenant'}::{slug}"
                if place_id not in place_seen:
                    graph_places.append(
                        GPlace(
                            id=place_id,
                            tenant_id=tenant_id,
                            name=label,
                            area_type="semantic",
                        )
                    )
                    place_seen.add(place_id)
                clip_to_place.setdefault(clip_idx, place_id)
        except Exception:
            pass

        # Fallback: if scene labels missing, attach a single unknown place to all clips.
        try:
            if slices:
                clip_indices = set()
                for seg in slices:
                    clip_val = seg.get("index")
                    if clip_val is None:
                        continue
                    try:
                        clip_indices.add(int(clip_val))
                    except Exception:
                        continue
                missing = {c for c in clip_indices if c not in clip_to_place}
                if missing:
                    unknown_id = f"{tenant_id or 'tenant'}::unknown"
                    if unknown_id not in place_seen:
                        graph_places.append(
                            GPlace(
                                id=unknown_id,
                                tenant_id=tenant_id,
                                name="unknown",
                                area_type="unknown",
                            )
                        )
                        place_seen.add(unknown_id)
                    for clip_idx in sorted(missing):
                        clip_to_place[clip_idx] = unknown_id
        except Exception:
            pass

        # P0-1: Utterances from ASR memories (time-aligned, identity-aware).
        asr_memories = ctx.get("asr_memories") or []
        audio_data = ctx.get("audio", {}) or {}
        asr_model_used = str(audio_data.get("asr_model_used") or "whisper-v1")

        from modules.memorization_agent.application.services.speaker_tracks import (
            UNKNOWN_SPEAKER_TRACK_ID,
            infer_speaker_track_id,
        )
        from modules.memorization_agent.domain.stable_ids import stable_utterance_id

        for asr_item in asr_memories:
            try:
                text = str(asr_item.get("text") or "").strip()
                if not text:
                    continue

                clip_val = asr_item.get("clip_id")
                clip_idx = None
                if clip_val is not None:
                    try:
                        clip_idx = int(clip_val)
                    except (ValueError, TypeError):
                        pass

                seg_id = asr_item.get("segment_id")
                if seg_id is None and clip_idx is not None:
                    seg_id = clip_to_segment_id.get(clip_idx)

                speaker_track_id = infer_speaker_track_id(asr_item)

                start_raw = asr_item.get("start")
                end_raw = asr_item.get("end")
                if start_raw is None:
                    start_raw = asr_item.get("t_media_start")
                if end_raw is None:
                    end_raw = asr_item.get("t_media_end")
                if start_raw is None:
                    start_raw = asr_item.get("timestamp")

                t_start = float(start_raw) if start_raw is not None else 0.0
                if end_raw is not None:
                    t_end = float(end_raw)
                else:
                    t_end = t_start + 3.0
                if t_end < t_start:
                    t_end = t_start

                utt_id = stable_utterance_id(
                    source_id=str(slice_source),
                    segment_id=str(seg_id) if seg_id else None,
                    speaker_track_id=str(speaker_track_id) if speaker_track_id is not None else None,
                    t_start=t_start,
                    t_end=t_end,
                    raw_text=text,
                )

                graph_utterances.append(
                    GUtterance(
                        id=utt_id,
                        raw_text=text,
                        t_media_start=t_start,
                        t_media_end=t_end,
                        speaker_track_id=str(speaker_track_id),
                        asr_model_version=asr_model_used,
                        lang=asr_item.get("lang"),
                        segment_id=str(seg_id) if seg_id else None,
                        tenant_id=tenant_id,
                    )
                )

                if seg_id:
                    _add_graph_edge(str(seg_id), utt_id, "CONTAINS")
                    _add_graph_edge(str(seg_id), utt_id, "CONTAINS_UTTERANCE")
            except Exception:
                continue

        # UtteranceEvidence -> Entity(Person): SPOKEN_BY (if resolved; else UnknownSpeaker placeholder).
        try:
            existing_ent_ids = {str(getattr(e, "id")) for e in graph_entities if getattr(e, "id", None)}
            unknown_pid = f"person::{tenant_id}::{UNKNOWN_SPEAKER_TRACK_ID}"
            for u in graph_utterances:
                try:
                    track = getattr(u, "speaker_track_id", None)
                    if not track or str(track) == UNKNOWN_SPEAKER_TRACK_ID:
                        if unknown_pid not in existing_ent_ids:
                            graph_entities.append(
                                GEntity(
                                    id=unknown_pid,
                                    tenant_id=tenant_id,
                                    type="PERSON",
                                    cluster_label="UnknownSpeaker",
                                    manual_name=None,
                                    # Scoping metadata for vector search (from routing_ctx)
                                    user_id=defaults.get("user_id"),
                                    memory_domain=defaults.get("memory_domain"),
                                )
                            )
                            existing_ent_ids.add(unknown_pid)
                        _add_graph_edge(
                            GEdge(
                                src_id=str(u.id),
                                dst_id=unknown_pid,
                                rel_type="SPOKEN_BY",
                                tenant_id=tenant_id,
                                src_type="UtteranceEvidence",
                                dst_type="Entity",
                                layer="identity",
                                role="speaker",
                                confidence=0.1,
                            )
                        )
                        continue

                    voice_tag = _norm_voice_tag(track)
                    pid = person_tag_to_person_id.get(str(voice_tag)) if voice_tag else None
                    if not pid and voice_tag:
                        pid = _fallback_person_id_for_voice(str(voice_tag))
                    if pid:
                        if pid not in existing_ent_ids:
                            graph_entities.append(
                                GEntity(
                                    id=str(pid),
                                    tenant_id=tenant_id,
                                    type="PERSON",
                                    cluster_label=str(voice_tag) if voice_tag else None,
                                    manual_name=None,
                                    # Scoping metadata for vector search (from routing_ctx)
                                    user_id=defaults.get("user_id"),
                                    memory_domain=defaults.get("memory_domain"),
                                )
                            )
                            existing_ent_ids.add(str(pid))
                        _add_graph_edge(
                            GEdge(
                                src_id=str(u.id),
                                dst_id=str(pid),
                                rel_type="SPOKEN_BY",
                                tenant_id=tenant_id,
                                src_type="UtteranceEvidence",
                                dst_type="Entity",
                                layer="identity",
                                role="speaker",
                                confidence=1.0,
                            )
                        )
                except Exception:
                    continue
        except Exception:
            pass

        # UtteranceEvidence -> Evidence (voice): bind transcript to the actual audio snippet.
        try:
            voice_evidences = [ev for ev in graph_evidences if str(ev.subtype or "").lower() == "voice"]
            if voice_evidences and graph_utterances:
                voice_by_utt: Dict[str, List[GEvidence]] = {}
                voice_candidates: list[tuple[GEvidence, str | None, float | None, float | None, str | None]] = []
                for ev in voice_evidences:
                    if getattr(ev, "utterance_id", None):
                        voice_by_utt.setdefault(str(ev.utterance_id), []).append(ev)
                    extras = getattr(ev, "extras", None) or {}
                    start_raw = extras.get("start_time")
                    end_raw = extras.get("end_time")
                    if start_raw is None:
                        start_raw = getattr(ev, "offset_in_segment", None)
                    try:
                        start_val = float(start_raw) if start_raw is not None else None
                    except Exception:
                        start_val = None
                    try:
                        end_val = float(end_raw) if end_raw is not None else None
                    except Exception:
                        end_val = None
                    voice_tag = _norm_voice_tag(extras.get("voice_tag") or extras.get("speaker_id"))
                    voice_candidates.append((ev, evidence_to_segment.get(ev.id), start_val, end_val, voice_tag))

                for utt in graph_utterances:
                    utt_id = str(getattr(utt, "id", "") or "")
                    if not utt_id:
                        continue
                    matched = voice_by_utt.get(utt_id)
                    if matched:
                        for ev in matched:
                            _add_graph_edge(
                                GEdge(
                                    src_id=utt_id,
                                    dst_id=str(ev.id),
                                    rel_type="SUPPORTED_BY",
                                    tenant_id=tenant_id,
                                    src_type="UtteranceEvidence",
                                    dst_type="Evidence",
                                    layer="audio",
                                    role="voice_segment",
                                    confidence=0.9,
                                )
                            )
                        continue
                    try:
                        utt_start = float(getattr(utt, "t_media_start", None))
                    except Exception:
                        continue
                    try:
                        utt_end = float(getattr(utt, "t_media_end", None))
                    except Exception:
                        utt_end = utt_start
                    utt_seg = getattr(utt, "segment_id", None)
                    utt_tag = _norm_voice_tag(getattr(utt, "speaker_track_id", None))
                    best_ev: GEvidence | None = None
                    best_score: float | None = None
                    for ev, seg_id, start_val, end_val, voice_tag in voice_candidates:
                        if utt_seg and seg_id and utt_seg != seg_id:
                            continue
                        if utt_tag and voice_tag and utt_tag != voice_tag:
                            continue
                        if start_val is None:
                            continue
                        ev_end = end_val if end_val is not None else start_val
                        overlap = min(utt_end, ev_end) - max(utt_start, start_val)
                        if overlap < -0.25:
                            continue
                        score = overlap
                        if best_score is None or score > best_score:
                            best_score = score
                            best_ev = ev
                    if best_ev is not None:
                        _add_graph_edge(
                            GEdge(
                                src_id=utt_id,
                                dst_id=str(best_ev.id),
                                rel_type="SUPPORTED_BY",
                                tenant_id=tenant_id,
                                src_type="UtteranceEvidence",
                                dst_type="Evidence",
                                layer="audio",
                                role="voice_segment",
                                confidence=0.6,
                            )
                        )
        except Exception:
            pass

        # Optional: apply person_id redirects from SaaS identity registry merges.
        try:
            from modules.memorization_agent.application.services.identity_merge import remap_person_ids

            rctx_local = ctx.get("routing_ctx") or {}
            pid_map = rctx_local.get("person_id_map") or {}
            if isinstance(pid_map, dict) and pid_map:
                remap_person_ids(edges=graph_edges, entities=graph_entities, person_id_map=pid_map)
        except Exception:
            pass

        # Optional: apply manual person names from SaaS registry (Apple Photos-like UX).
        try:
            from modules.memorization_agent.application.services.person_naming import apply_person_name_overrides

            rctx_local = ctx.get("routing_ctx") or {}
            overrides = rctx_local.get("person_name_overrides") or {}
            if isinstance(overrides, dict) and overrides:
                apply_person_name_overrides(graph_entities, overrides)
        except Exception:
            pass

        # =================================================================
        # Two-Layer Event Synthesis (L1: Detection, L2: Semantic)
        # =================================================================
        # L1: Synthesize events from Evidence aggregation (guaranteed baseline)
        # L2: Enhance with LLM semantic descriptions (optional, graceful degradation)

        try:
            # Build domain evidences for event synthesis
            domain_evidences: list[GraphEvidence] = []
            for ev in graph_evidences:
                domain_evidences.append(
                    GraphEvidence(
                        id=ev.id,
                        segment_id=evidence_to_segment.get(ev.id),
                        source_id=ev.source_id,
                        algorithm=ev.algorithm,
                        algorithm_version=ev.algorithm_version,
                        confidence=ev.confidence,
                        modality=ev.subtype or "unknown",
                        text=ev.text,
                        subtype=ev.subtype,
                    )
                )

            # Build domain entities for event synthesis
            domain_entities: list[GraphEntity] = []
            for ent in graph_entities:
                # Collect evidence IDs from edges
                ev_ids = [
                    edge.src_id for edge in graph_edges
                    if edge.dst_id == ent.id and edge.rel_type == "BELONGS_TO_ENTITY"
                ]
                domain_entities.append(
                    GraphEntity(
                        id=ent.id,
                        type=ent.type,
                        evidence_ids=tuple(ev_ids),
                        label=ent.cluster_label,
                        name=ent.manual_name,
                    )
                )

            # Build places_by_segment mapping (segment_id -> place_id)
            places_by_segment: Dict[str, str] = {}
            for clip_idx, place_id in clip_to_place.items():
                seg_id = clip_to_segment_id.get(clip_idx)
                if seg_id:
                    places_by_segment[seg_id] = place_id

            # L1: Synthesize detection events from evidences
            detection_events, det_edges = synthesize_detection_events(
                segments=slices,
                evidences=domain_evidences,
                entities=domain_entities,
                places_by_segment=places_by_segment,
            )

            # L2: Enhance with semantic descriptions (if available)
            semantic_objects = list(ctx.get("semantic_objects") or [])
            if semantic_objects is None:
                semantic_objects = []
            # Append ASR-derived semantic stubs so LLM summaries carry speaker+time anchors
            try:
                asr_items = ctx.get("asr_memories") or []
                if asr_items:
                    from modules.memorization_agent.application.services.speaker_tracks import infer_speaker_track_id

                    def _float_or_none(val: Any) -> float | None:
                        try:
                            return float(val)  # type: ignore[arg-type]
                        except Exception:
                            return None

                    for item in asr_items:
                        txt = str(item.get("text") or "").strip()
                        if not txt:
                            continue
                        actor_tag = infer_speaker_track_id(item)
                        start_val = item.get("start")
                        if start_val is None:
                            start_val = item.get("timestamp")
                        end_val = item.get("end")
                        start_num = _float_or_none(start_val)
                        end_num = _float_or_none(end_val) if end_val is not None else None
                        clip_val = item.get("clip_id")
                        seg_val = item.get("segment_id")
                        # P0-2: Use clean text without metadata prefix for event summary.
                        # Metadata (speaker, time range) is stored in separate fields.
                        semantic_objects.append(
                            {
                                "text": txt,  # Clean text, no [voice_*] [time] prefix
                                "clip_id": clip_val,
                                "segment_id": seg_val,
                                "start": start_num,
                                "end": end_num,
                                "actor_tag": actor_tag,
                                "source": "asr",
                            }
                        )
            except Exception:
                pass

            if semantic_objects:
                # Helper function to create a semantic-only event
                def _create_semantic_event(obj: Dict[str, Any]) -> Optional[GraphEvent]:
                    text = str(obj.get("text") or "").strip()
                    if not text:
                        return None
                    clip_val = obj.get("clip_id")
                    clip_idx = None
                    if clip_val is not None:
                        try:
                            clip_idx = int(clip_val)
                        except (ValueError, TypeError):
                            pass
                    seg_id = obj.get("segment_id")
                    if seg_id is None and clip_idx is not None:
                        seg_id = clip_to_segment_id.get(clip_idx)
                    # Use explicit None check to preserve valid 0.0 start times
                    start_sec = obj.get("start")
                    if start_sec is None:
                        start_sec = obj.get("timestamp")
                    end_sec = obj.get("end")
                    event_id = obj.get("id") or _stable_event_id(
                        tenant_id, slice_source, clip_idx, start_sec, obj.get("timestamp"), text
                    )
                    # Extract importance with explicit None check to preserve valid 0.0
                    raw_importance = obj.get("importance")
                    importance_val = float(raw_importance) if raw_importance is not None else 0.5
                    
                    # P0-2: Extract VLM structured output fields
                    event_type = obj.get("event_type")
                    if event_type and str(event_type).lower() in ("null", "none", ""):
                        event_type = None
                    action = obj.get("action")
                    if action and str(action).lower() in ("null", "none", ""):
                        action = None
                    actor_tag = obj.get("actor_tag")
                    if actor_tag and str(actor_tag).lower() in ("null", "none", ""):
                        actor_tag = None
                    # actor_tag is a tag like "face_1" or "voice_2", not an entity_id yet
                    # We'll map it to entity_id later if needed
                    
                    # Preserve original source (asr, llm, etc.) instead of hardcoding to "llm"
                    # This prevents ASR transcripts from being incorrectly labeled as LLM semantic events
                    obj_source = obj.get("source", "llm")
                    return GraphEvent(
                        id=event_id,
                        summary=text,
                        segment_id=str(seg_id) if seg_id else None,
                        t_media_start=float(start_sec) if start_sec is not None else None,
                        t_media_end=float(end_sec) if end_sec is not None else None,
                        importance=importance_val,
                        source=str(obj_source) if obj_source else "llm",
                        event_type=str(event_type) if event_type else None,
                        action=str(action) if action else None,
                        actor_id=str(actor_tag) if actor_tag else None,  # Store actor_tag in actor_id for now
                    )

                def _add_semantic_event_edges(event_id: str, seg_id: Optional[str], clip_idx: Optional[int]) -> None:
                    # Build SUMMARIZES edge if segment exists
                    # Note: Using GEdge (alias for GraphEdge from contracts) to avoid import issues
                    if seg_id:
                        det_edges.append(GEdge(src_id=event_id, dst_id=str(seg_id), rel_type="SUMMARIZES", weight=1.0))
                    # Build INVOLVES edges for entities in this clip
                    if clip_idx is not None:
                        for ent_id in clip_to_entities.get(clip_idx, set()):
                            det_edges.append(GEdge(src_id=event_id, dst_id=ent_id, rel_type="INVOLVES", weight=0.5))
                    # Build OCCURS_AT edge if place exists
                    if clip_idx is not None:
                        place_id = clip_to_place.get(clip_idx)
                        if place_id:
                            det_edges.append(GEdge(src_id=event_id, dst_id=place_id, rel_type="OCCURS_AT", weight=0.5))

                if detection_events:
                    # P0-2 Debug: Log before merge
                    try:
                        vlm_objs = [o for o in semantic_objects if o.get("source") not in ("asr", "speech", "transcript")]
                        asr_objs = [o for o in semantic_objects if o.get("source") in ("asr", "speech", "transcript")]
                        print(f"🔀 [MERGE TRACE] Before merge: detection_events={len(detection_events)}, semantic_objects={len(semantic_objects)} (vlm={len(vlm_objs)}, asr={len(asr_objs)})")
                        for det in detection_events[:2]:
                            print(f"    Detection: id={det.id[:30]}, summary='{det.summary[:40]}...', source={det.source}")
                        for obj in vlm_objs[:2]:
                            print(f"    VLM obj: text='{str(obj.get('text', ''))[:40]}...', event_type={obj.get('event_type')}, action={obj.get('action')}")
                    except Exception as e:
                        print(f"🔀 [MERGE TRACE] Pre-merge log error: {e}")
                    
                    # Merge semantic descriptions into existing detection events
                    detection_events = merge_semantic_events(detection_events, semantic_objects)
                    
                    # P0-2 Debug: Log after merge
                    try:
                        llm_sourced = [ev for ev in detection_events if ev.source == "llm"]
                        with_event_type = [ev for ev in detection_events if ev.event_type]
                        with_action = [ev for ev in detection_events if ev.action]
                        print(f"🔀 [MERGE TRACE] After merge: total={len(detection_events)}, source=llm:{len(llm_sourced)}, with_event_type:{len(with_event_type)}, with_action:{len(with_action)}")
                        for ev in detection_events[:3]:
                            print(f"    Result: id={ev.id[:30]}, summary='{ev.summary[:40]}...', source={ev.source}, event_type={ev.event_type}, action={ev.action}")
                    except Exception as e:
                        print(f"🔀 [MERGE TRACE] Post-merge log error: {e}")

                    # CRITICAL: Also create events for semantic objects in clips WITHOUT detections
                    # This prevents data loss in mixed videos where some clips have detections and others don't
                    segments_with_detections: Set[str] = {
                        ev.segment_id for ev in detection_events if ev.segment_id
                    }
                    clips_with_detections: Set[int] = set()
                    for ev in detection_events:
                        if ev.segment_id:
                            # Extract clip_id from segment_id pattern (e.g., "video.mp4#0" -> 0)
                            parts = ev.segment_id.rsplit("#", 1)
                            if len(parts) == 2:
                                try:
                                    clips_with_detections.add(int(parts[1]))
                                except (ValueError, TypeError):
                                    pass

                    for obj in semantic_objects:
                        # Check if this semantic object belongs to a segment/clip without detections
                        obj_seg_id = obj.get("segment_id")
                        obj_clip_val = obj.get("clip_id")
                        obj_clip_idx: Optional[int] = None
                        if obj_clip_val is not None:
                            try:
                                obj_clip_idx = int(obj_clip_val)
                            except (ValueError, TypeError):
                                pass

                        # Determine the segment_id for this object
                        effective_seg_id = obj_seg_id
                        if effective_seg_id is None and obj_clip_idx is not None:
                            effective_seg_id = clip_to_segment_id.get(obj_clip_idx)

                        # Skip if this segment/clip already has a detection event
                        if effective_seg_id and effective_seg_id in segments_with_detections:
                            continue
                        if obj_clip_idx is not None and obj_clip_idx in clips_with_detections:
                            continue

                        # Create semantic-only event for this clip without detections
                        sem_event = _create_semantic_event(obj)
                        if sem_event:
                            detection_events.append(sem_event)
                            _add_semantic_event_edges(sem_event.id, sem_event.segment_id, obj_clip_idx)
                else:
                    # No detection events at all - create events from ALL semantic_objects
                    for obj in semantic_objects:
                        sem_event = _create_semantic_event(obj)
                        if sem_event:
                            clip_val = obj.get("clip_id")
                            clip_idx = None
                            if clip_val is not None:
                                try:
                                    clip_idx = int(clip_val)
                                except (ValueError, TypeError):
                                    pass
                            detection_events.append(sem_event)
                            _add_semantic_event_edges(sem_event.id, sem_event.segment_id, clip_idx)

            # Map actor_tag (face_/voice_) to canonical person entity IDs when possible.
            try:
                from dataclasses import replace as _dc_replace

                def _map_actor_tag(tag: object) -> str | None:
                    if tag is None:
                        return None
                    s = str(tag).strip()
                    if not s:
                        return None
                    if s.startswith("voice_"):
                        vtag = _norm_voice_tag(s)
                        if vtag:
                            return _fallback_person_id_for_voice(vtag)
                    pid = person_tag_to_person_id.get(s)
                    return str(pid) if pid else None

                updated_events: list[GraphEvent] = []
                for ev in detection_events:
                    actor_tag = getattr(ev, "actor_id", None)
                    actor_id = _map_actor_tag(actor_tag)
                    if actor_id and actor_id != actor_tag:
                        updated_events.append(_dc_replace(ev, actor_id=actor_id))
                    else:
                        updated_events.append(ev)
                detection_events = updated_events
            except Exception:
                pass

            # Sort events chronologically before building NEXT_EVENT chain to avoid reversed order
            def _event_sort_key(ev: GraphEvent) -> tuple[int, float, str]:
                t = ev.t_media_start
                # Extract clip index if present; this becomes the primary key when time is missing
                clip_idx = None
                if ev.segment_id:
                    parts = ev.segment_id.rsplit("#", 1)
                    if len(parts) == 2:
                        try:
                            clip_idx = int(parts[1])
                        except (ValueError, TypeError):
                            clip_idx = None
                clip_key = clip_idx if clip_idx is not None else 10**9
                t_key = t if t is not None else float("inf")
                # Sort primarily by clip order; fall back to time within clip; finally by segment_id
                return (clip_key, t_key, ev.segment_id or "")

            detection_events = sorted(detection_events, key=_event_sort_key)

            # Generate NEXT_EVENT chain edges
            event_chain_edges = link_events(detection_events)

            # Convert domain events to contract models and add to graph
            for ev in detection_events:
                graph_events.append(
                    GEvent(
                        id=ev.id,
                        tenant_id=tenant_id,
                        summary=ev.summary,
                        t_abs_start=_seconds_to_datetime(ev.t_media_start),
                        t_abs_end=_seconds_to_datetime(ev.t_media_end),
                        time_origin="media",
                        importance=ev.importance,
                        source=ev.source,
                        # P0-2: Propagate VLM structured output fields
                        event_type=getattr(ev, "event_type", None),
                        action=getattr(ev, "action", None),
                        actor_id=getattr(ev, "actor_id", None),
                        # Scoping metadata for vector search (from routing_ctx)
                        user_id=defaults.get("user_id"),
                        memory_domain=defaults.get("memory_domain"),
                    )
                )
            
            # P0-2 Debug: Log GEvent contract models before Neo4j write
            try:
                with_vlm = [g for g in graph_events if g.event_type or g.action]
                print(f"📦 [CONTRACT TRACE] graph_events: total={len(graph_events)}, with_vlm_fields={len(with_vlm)}")
                for g in graph_events[:3]:
                    print(f"    GEvent: id={g.id[:30]}, summary='{g.summary[:35]}...', event_type={g.event_type}, action={g.action}")
            except Exception as e:
                print(f"📦 [CONTRACT TRACE] Error: {e}")

            # Event/Utterance binding: Event SUPPORTED_BY UtteranceEvidence (v1.0 schema).
            try:
                from modules.memorization_agent.application.services.event_support import (
                    build_event_supported_by_utterances,
                )

                ev_pairs = [(str(ev.id), getattr(ev, "segment_id", None)) for ev in detection_events]
                for e in build_event_supported_by_utterances(
                    tenant_id=str(tenant_id),
                    events=ev_pairs,
                    utterances=graph_utterances,
                ):
                    _add_graph_edge(e)
            except Exception:
                pass

            # Add event edges (SUMMARIZES, INVOLVES, OCCURS_AT from detection)
            for edge in det_edges:
                _add_graph_edge(edge)

            # Add NEXT_EVENT chain edges
            for edge in event_chain_edges:
                _add_graph_edge(edge)

            # Log event synthesis stats
            ctx.setdefault("_diag", {}).update({
                "events_synthesized": len(detection_events),
                "event_edges": len(det_edges) + len(event_chain_edges),
                "semantic_enhanced": sum(1 for ev in detection_events if ev.source == "llm"),
            })

        except Exception as e:
            logging.warning(f"Event synthesis failed, falling back to legacy: {e}")
            # Fallback to legacy semantic_objects-only approach
            semantic_objects = ctx.get("semantic_objects") or []
            for obj in semantic_objects:
                try:
                    text = str(obj.get("text") or "").strip()
                    if not text:
                        continue
                    clip_val = obj.get("clip_id")
                    clip_idx = None
                    if clip_val is not None:
                        try:
                            clip_idx = int(clip_val)
                        except Exception:
                            clip_idx = None
                    event_id = obj.get("id")
                    if not event_id:
                        event_id = _stable_event_id(tenant_id, slice_source, clip_idx, obj.get("start"), obj.get("timestamp"), text)
                    start_sec = obj.get("start")
                    if start_sec is None and obj.get("timestamp") is not None:
                        start_sec = obj.get("timestamp")
                    end_sec = obj.get("end")
                    # P0-2: Extract VLM fields from semantic object (fallback path)
                    fb_event_type = obj.get("event_type")
                    fb_action = obj.get("action")
                    fb_actor_id = obj.get("actor_tag") or obj.get("actor_id")
                    graph_events.append(
                        GEvent(
                            id=event_id,
                            tenant_id=tenant_id,
                            summary=text,
                            t_abs_start=_seconds_to_datetime(start_sec),
                            t_abs_end=_seconds_to_datetime(end_sec),
                            time_origin="media",
                            importance=obj.get("importance"),
                            source=obj.get("source") or obj.get("time_source") or "llm",
                            event_type=str(fb_event_type) if fb_event_type else None,
                            action=str(fb_action) if fb_action else None,
                            actor_id=str(fb_actor_id) if fb_actor_id else None,
                            # Scoping metadata for vector search (from routing_ctx)
                            user_id=defaults.get("user_id"),
                            memory_domain=defaults.get("memory_domain"),
                        )
                    )
                    if clip_idx is not None:
                        seg_id = clip_to_segment_id.get(clip_idx)
                        if seg_id:
                            _add_graph_edge(event_id, seg_id, "SUMMARIZES")
                        for ent_id in clip_to_entities.get(clip_idx, set()):
                            _add_graph_edge(event_id, ent_id, "INVOLVES")
                        place_id = clip_to_place.get(clip_idx)
                        if place_id:
                            _add_graph_edge(event_id, place_id, "OCCURS_AT")
                except Exception:
                    continue

        # TimeSlice wrapper per source (v1.0) + COVERS_SEGMENT + TEMPORALLY_CONTAINS edges
        if graph_segments:
            try:
                from modules.memorization_agent.application.services.temporal_binding import (
                    build_timeslices_and_temporal_edges,
                )

                ts_nodes, ts_edges = build_timeslices_and_temporal_edges(
                    tenant_id=str(tenant_id),
                    slice_source=str(slice_source),
                    segments=graph_segments,
                    utterances=graph_utterances,
                )
                if ts_nodes:
                    graph_time_slices.extend(ts_nodes)
                for e in ts_edges:
                    _add_graph_edge(e)
            except Exception:
                pass

        # CO_OCCURS_WITH (segment-level) as semantic layer
        try:
            seg_to_entities: Dict[str, set[str]] = {}
            for edge in graph_edges:
                if edge.rel_type != "BELONGS_TO_ENTITY":
                    continue
                ev_id = edge.src_id
                seg_id = evidence_to_segment.get(ev_id)
                if not seg_id:
                    continue
                seg_to_entities.setdefault(seg_id, set()).add(edge.dst_id)
            co_edges = set()
            for ents in seg_to_entities.values():
                ents_list = sorted(ents)
                for idx, eid in enumerate(ents_list):
                    for eid2 in ents_list[idx + 1 :]:
                        key = (eid, eid2)
                        if key in co_edges:
                            continue
                        co_edges.add(key)
                        graph_edges.append(
                            GEdge(
                                src_id=eid,
                                dst_id=eid2,
                                rel_type="CO_OCCURS_WITH",
                                tenant_id=tenant_id,
                                layer="semantic",
                                kind="segment",
                                weight=1.0,
                            )
                        )
        except Exception:
            pass

        # Only attempt graph write when tenant_id exists and there is content
        print(f"[DEBUG] Checking write condition: tenant_id={tenant_id}")
        print(f"[DEBUG] segments={len(graph_segments)}")
        print(f"[DEBUG] evidences={len(graph_evidences)}")
        print(f"[DEBUG] entities={len(graph_entities)}")
        print(f"[DEBUG] events={len(graph_events)}")
        print(f"[DEBUG] places={len(graph_places)}")
        print(f"[DEBUG] edges={len(graph_edges)}")
        print(f"[DEBUG] time_slices={len(graph_time_slices)}")
        print(f"[DEBUG] utterances={len(graph_utterances)}")

        if not graph_enabled:
            if graph_required:
                raise AdapterError("graph_write_disabled")
            ctx.setdefault("_diag", {})["graph_write_disabled"] = True
        elif tenant_id and (
            graph_segments
            or graph_evidences
            or graph_entities
            or graph_events
            or graph_places
            or graph_edges
            or graph_time_slices
            or graph_utterances
        ):
            try:
                from modules.memory import GraphUpsertRequest as _Req
                req = _Req(
                    segments=graph_segments,
                    evidences=graph_evidences,
                    entities=graph_entities,
                    events=graph_events,
                    places=graph_places,
                    time_slices=graph_time_slices,
                    utterances=graph_utterances,
                    edges=graph_edges,
                    pending_equivs=graph_pending,
                )
                graph_edges_written = len(graph_edges)
                graph_upsert_ok = False
                try:
                    persist_stage_artifact(ctx, "graph_upsert_request", req.model_dump(mode="json"))
                except Exception:
                    pass
                mem_client = ctx.get("memory_client")
                api_base = (ctx.get("memory_api_url") or "").rstrip("/")
                if mem_client and hasattr(mem_client, "graph_upsert_v0"):
                    try:
                        await mem_client.graph_upsert_v0(req, tenant_id=tenant_id)
                        graph_upsert_ok = True
                    except Exception as exc:
                        if graph_required:
                            raise AdapterError(f"graph_write_failed: {exc}") from exc
                        logging.warning(f"Graph upsert failed: {exc}")
                elif api_base:
                    try:
                        import httpx
                    except Exception as exc:
                        if graph_required:
                            raise AdapterError("graph_write_httpx_missing") from exc
                        logging.warning("Graph upsert skipped: httpx not available")
                        httpx = None  # type: ignore
                    if httpx:
                        url = f"{api_base}/graph/v0/upsert"
                        headers = {"Content-Type": "application/json"}
                        if ctx.get("memory_api_token"):
                            headers["X-API-Token"] = str(ctx.get("memory_api_token"))
                        effective_tenant = ctx.get("memory_api_tenant") or tenant_id
                        if effective_tenant:
                            headers["X-Tenant-ID"] = str(effective_tenant)
                        try:
                            async with httpx.AsyncClient(timeout=10.0) as client:
                                resp = await client.post(url, json=req.model_dump(mode="json"), headers=headers)
                        except Exception as exc:
                            if graph_required:
                                raise AdapterError(f"graph_write_failed: {exc}") from exc
                            logging.warning(f"Graph upsert failed: {exc}")
                            resp = None
                        if resp is not None and resp.status_code == 200:
                            graph_upsert_ok = True
                        elif resp is not None and resp.status_code != 200:
                            msg = f"graph_write_failed: {resp.status_code} {resp.text}"
                            if graph_required:
                                raise AdapterError(msg)
                            logging.warning(f"Graph upsert failed: {resp.status_code} {resp.text}")
                else:
                    if graph_required:
                        raise AdapterError("graph_write_missing_target")
                    logging.warning("Graph upsert skipped: missing memory_client and memory_api_url")
                if graph_upsert_ok:
                    try:
                        def _as_bool(value: Any, default: bool = False) -> bool:
                            if value is None:
                                return default
                            if isinstance(value, bool):
                                return value
                            return str(value).strip().lower() in ("1", "true", "yes", "on")

                        postprocess_flag = ctx.get("graph_postprocess")
                        if postprocess_flag is None:
                            postprocess_flag = os.getenv("MEMA_GRAPH_POSTPROCESS", "1")
                        if _as_bool(postprocess_flag, True):
                            build_timeslices = _as_bool(os.getenv("MEMA_GRAPH_BUILD_TIMESLICES"), True)
                            build_relations = _as_bool(os.getenv("MEMA_GRAPH_BUILD_EVENT_RELATIONS"), True)
                            build_cooccurs = _as_bool(os.getenv("MEMA_GRAPH_BUILD_COOCCURS", "1"), True)
                            build_first_meetings = _as_bool(os.getenv("MEMA_GRAPH_BUILD_FIRST_MEETINGS", "1"), True)
                            if mem_client and hasattr(mem_client, "build_time_slices") and build_timeslices:
                                await mem_client.build_time_slices(
                                    tenant_id=tenant_id,
                                    source_id=str(slice_source),
                                    modality="video",
                                )
                            if mem_client and hasattr(mem_client, "build_event_relations") and build_relations:
                                await mem_client.build_event_relations(
                                    tenant_id=tenant_id,
                                    source_id=str(slice_source),
                                )
                            if mem_client and hasattr(mem_client, "build_cooccurs") and build_cooccurs:
                                await mem_client.build_cooccurs(tenant_id=tenant_id)
                            if mem_client and hasattr(mem_client, "build_first_meetings") and build_first_meetings:
                                await mem_client.build_first_meetings(tenant_id=tenant_id)
                    except Exception as exc:
                        logging.warning(f"Graph postprocess failed: {exc}")
            except AdapterError:
                raise
            except Exception as e:
                logging.warning(f"Graph upsert exception: {e}")
    except AdapterError:
        raise
    except Exception as e:
        logging.warning(f"Graph v0.1 assembly exception: {e}")

    # 🔧 创建semantic_objects（供Inspector使用）
    # 从所有episodic节点（包括已填充的）创建时间序列数据
    episodic_objects = []
    for entry in entries:
        if entry.kind == "episodic" and entry.metadata:
            md = entry.metadata
            obj = {
                "text": (entry.contents[0] if entry.contents else ""),
                "timestamp": md.get("timestamp"),
                "start": md.get("start"),
                "end": md.get("end"),
                "clip_id": md.get("clip_id"),
                "time_source": md.get("time_source") or "episodic_metadata",
                "source": md.get("source") or "pipeline",
            }
            episodic_objects.append(obj)
    if episodic_objects:
        ctx["semantic_objects"] = episodic_objects

    # 冲突合并（批内去重）：统一条目/边，避免重复写入
    entries, edges = VideoGraphMapper.merge_in_batch(entries, edges)
    after_batch_entries_count = len(entries)
    after_batch_edges_count = len(edges)

    # ---- Build explicit Time nodes + OCCURS_AT edges (model-level temporal nodes) ----
    try:
        # local import to avoid heavy deps at module import time
        from modules.memory import MemoryEntry, Edge  # type: ignore
        # helper: fabricate stable time-id scoped by domain/run/clip/timestamp(ms)
        def _time_id(md: Dict[str, Any]) -> str:
            cid = md.get("clip_id")
            ts = md.get("timestamp")
            dom = md.get("memory_domain") or defaults.get("memory_domain")
            run = md.get("run_id") or defaults.get("run_id")
            try:
                ms = int(round(float(ts) * 1000.0)) if ts is not None else None
            except Exception:
                ms = None
            return f"time:{dom or '-'}:{run or '-'}:{cid if cid is not None else '-'}:{ms if ms is not None else '-'}"

        time_entries: Dict[str, MemoryEntry] = {}
        occ_edges: List[Edge] = []

        for e in list(entries):
            try:
                if getattr(e, "kind", None) != "episodic":
                    continue
                md = dict(e.metadata or {})
                if md.get("timestamp") is None:
                    continue  # 无时间锚，跳过
                # construct/create time entry
                tid = _time_id(md)
                if tid not in time_entries:
                    t_md = {
                        "user_id": defaults.get("user_id"),
                        "memory_domain": defaults.get("memory_domain"),
                        "run_id": defaults.get("run_id"),
                        "entity_type": "time",
                        "clip_id": md.get("clip_id"),
                        "timestamp": md.get("timestamp"),
                    }
                    # human-friendly text (optional)
                    try:
                        clip_txt = f"clip {int(md.get('clip_id'))}" if md.get("clip_id") is not None else "clip -"
                    except Exception:
                        clip_txt = "clip -"
                    try:
                        ts_txt = f"t={float(md.get('timestamp')):.2f}s" if md.get("timestamp") is not None else "t=-"
                    except Exception:
                        ts_txt = "t=-"
                    time_entries[tid] = MemoryEntry(
                        id=tid,
                        kind="semantic",
                        modality="structured",
                        contents=[f"{clip_txt}, {ts_txt}"],
                        metadata=t_md,
                    )
                # add OCCURS_AT edge from episodic -> time
                occ_edges.append(Edge(src_id=e.id, dst_id=tid, rel_type="occurs_at", weight=1.0))
            except Exception:
                continue

        if time_entries:
            entries.extend(list(time_entries.values()))
        if occ_edges:
            edges.extend(occ_edges)
    except Exception:
        pass
    # 附加 LLM 语义增强 + ASR 文本事实为 semantic 文本条目
    extra: list[MemoryEntry] = []

    def _cleanup_semantic_strings(items: List[Any]) -> List[str]:
        cleaned: List[str] = []
        seen: set[str] = set()
        for fact in items:
            try:
                s = str(fact).strip()
            except Exception:
                continue
            if not s:
                continue
            lowered = s.lower()
            if lowered.startswith("let's ") or lowered.startswith("we need") or lowered.startswith("first,") or lowered.startswith("the goal") or lowered.startswith("here") or lowered.startswith("all right"):
                continue
            if lowered.startswith("1.") or lowered.startswith("2.") or lowered.startswith("3.") or lowered.startswith("4.") or lowered.startswith("5."):
                continue
            if s in seen:
                continue
            seen.add(s)
            cleaned.append(s)
        return cleaned[:12]

    def _gather_llm_facts(debug: Any) -> List[str]:
        if isinstance(debug, str):
            try:
                import json as _json

                parsed = _json.loads(debug)
            except Exception:
                parsed = None
            if isinstance(parsed, dict):
                debug = parsed
        if not isinstance(debug, dict):
            return []
        candidates: List[str] = []
        raw_lists: list[Any] = []
        for key in ("facts", "raw_facts"):
            val = debug.get(key)
            if isinstance(val, list):
                raw_lists.append(val)
        raw_payload = debug.get("raw")
        if isinstance(raw_payload, str):
            try:
                import json as _json

                raw_payload = _json.loads(raw_payload)
            except Exception:
                raw_payload = None
        if isinstance(raw_payload, dict):
            for key in ("facts", "semantic", "episodic"):
                val = raw_payload.get(key)
                if isinstance(val, list):
                    raw_lists.append(val)
        for seq in raw_lists:
            for item in seq:
                try:
                    candidates.append(str(item))
                except Exception:
                    continue
        return candidates

    # 若存在结构化语义（含时间信息），优先使用
    structured_sem: List[Dict[str, Any]] = []
    try:
        structured_sem = list(ctx.get("semantic_objects") or [])
    except Exception:
        structured_sem = []

    stored_semantics = ctx.get("semantic_memories") or []
    fallback_from_ctx = _cleanup_semantic_strings(list(ctx.get("semantic_fallback_memories") or []))
    fallback_semantics = fallback_from_ctx if fallback_from_ctx else _cleanup_semantic_strings(list(stored_semantics))
    llm_debug = ctx.get("semantic_llm_debug") or {}
    fact_candidates = _cleanup_semantic_strings(_gather_llm_facts(llm_debug))

    if fact_candidates:
        llm_semantics = fact_candidates
        if fallback_semantics:
            ctx["semantic_fallback_memories"] = fallback_semantics
    else:
        llm_semantics = fallback_semantics

    ctx["semantic_memories"] = llm_semantics
    fallback_count = len(ctx.get("semantic_fallback_memories") or [])
    ctx["semantic_write_stats"] = {
        "llm_semantics_count": len(llm_semantics),
        "fallback_semantics_count": fallback_count,
        "asr_count": len(ctx.get("asr_memories") or []),
    }

    if structured_sem:
        for obj in structured_sem:
            try:
                txt = str(obj.get("text") or "").strip()
                if not txt:
                    continue
                md = {
                    "user_id": defaults.get("user_id"),
                    "memory_domain": defaults.get("memory_domain"),
                    "run_id": defaults.get("run_id"),
                    "source": "llm_semantic",
                    "time_source": str(obj.get("time_source") or "llm_inferred"),
                }
                if obj.get("timestamp") is not None:
                    md["timestamp"] = float(obj.get("timestamp"))
                if obj.get("start") is not None:
                    md["start"] = float(obj.get("start"))
                if obj.get("end") is not None:
                    md["end"] = float(obj.get("end"))
                if obj.get("clip_id") is not None:
                    md["clip_id"] = int(obj.get("clip_id"))
                extra.append(MemoryEntry(kind="semantic", modality="text", contents=[txt], metadata=md))
            except Exception:
                continue
    else:
        for txt in llm_semantics:
            extra.append(
                MemoryEntry(
                    kind="semantic",
                    modality="text",
                    contents=[str(txt)],
                    metadata={
                        "user_id": defaults.get("user_id"),
                        "memory_domain": defaults.get("memory_domain"),
                        "run_id": defaults.get("run_id"),
                        "source": "llm_semantic",
                    },
                )
            )
    for item in (ctx.get("asr_memories") or []):
        try:
            txt = str(item.get("text"))
            md = {
                "user_id": defaults.get("user_id"),
                "memory_domain": defaults.get("memory_domain"),
                "run_id": defaults.get("run_id"),
                "source": "asr",
            }
            if item.get("timestamp") is not None:
                md["timestamp"] = float(item.get("timestamp"))
            if item.get("clip_id") is not None:
                md["clip_id"] = int(item.get("clip_id"))
            extra.append(
                MemoryEntry(
                    kind="semantic",
                    modality="text",
                    contents=[txt],
                    metadata=md,
                )
            )
        except Exception:
            continue
    # Optional bilingual duplication (heuristic, domain-limited)
    try:
        rctx = ctx.get("routing_ctx", {}) or {}
        if bool((rctx.get("semantic") or {}).get("bilingual_duplicate", False)):
            from modules.shared.lib.bilingual import bilingual_variants  # type: ignore
            dup: list[MemoryEntry] = []
            for e in list(extra):
                try:
                    txt = (e.contents or [""])[0]
                    vars = bilingual_variants(txt)
                    for v in vars[:2]:  # cap small
                        dup.append(
                            MemoryEntry(
                                kind=e.kind,
                                modality=e.modality,
                                contents=[v],
                                metadata={**(e.metadata or {}), "bilingual": True},
                            )
                        )
                except Exception:
                    continue
            if dup:
                extra.extend(dup)
    except Exception:
        pass
    # Add segment-level image entries from thumbnails + aggregated clip_image vector
    try:
        seg_vectors = ctx.get("segment_clip_image") or {}
        seg_thumbs = ctx.get("segment_thumbnails") or {}
        if isinstance(seg_thumbs, dict) and seg_thumbs:
            for cid, urls in seg_thumbs.items():
                if not urls:
                    continue
                int_cid = int(cid)
                md = {
                    "user_id": defaults.get("user_id"),
                    "memory_domain": defaults.get("memory_domain"),
                    "run_id": defaults.get("run_id"),
                    "source": "thumbnail",
                    "clip_id": int_cid,
                }
                vectors = {}
                try:
                    v = seg_vectors.get(int(cid))
                    if isinstance(v, list) and v:
                        vectors = {"clip_image": [float(x) for x in v]}
                except Exception:
                    vectors = {}
                extra.append(
                    MemoryEntry(
                        kind="semantic",
                        modality="image",
                        contents=[str(urls[0])],
                        vectors=vectors,
                        metadata=md,
                    )
                )
    except Exception:
        pass

    # ---- Extra → Edge generation (before merging into entries) ----
    try:
        from modules.memory import Edge  # type: ignore

        # Build episodic index from mapped entries (by clip_id and timestamp)
        episodic_by_clip: dict[Any, list[tuple[str, float]]] = {}
        episodic_all: list[tuple[str, float]] = []
        for e in entries:
            try:
                if getattr(e, "kind", None) != "episodic":
                    continue
                md = e.metadata or {}
                clip = md.get("clip_id")
                ts = md.get("timestamp")
                if ts is None:
                    continue
                tsf = float(ts)
                eid = e.id or ""
                if not eid:
                    continue
                if clip is not None:
                    episodic_by_clip.setdefault(clip, []).append((eid, tsf))
                episodic_all.append((eid, tsf))
            except Exception:
                continue
        for k in list(episodic_by_clip.keys()):
            episodic_by_clip[k].sort(key=lambda x: x[1])
        episodic_all.sort(key=lambda x: x[1])

        def _nearest_in_seq(seq: list[tuple[str, float]], ts: float | None) -> str | None:
            if not seq:
                return None
            if ts is None:
                return seq[0][0]
            # binary search nearest
            import bisect
            times = [t for _, t in seq]
            i = bisect.bisect_left(times, ts)
            cand = []
            if i > 0:
                cand.append(seq[i - 1])
            if i < len(seq):
                cand.append(seq[i])
            best = None
            bestd = 1e99
            for eid, t in cand:
                d = abs(t - ts)
                if d < bestd:
                    bestd = d
                    best = eid
            return best

        def _stable_extra_id(ex: MemoryEntry) -> str:
            try:
                md = ex.metadata or {}
                basis = f"{ex.kind}:{ex.modality}:{ex.contents}:{md.get('clip_id')}:{md.get('timestamp')}"
                h = _sha256(basis.encode("utf-8"))[:16]
                return f"tmp-extra-{h}"
            except Exception:
                return f"tmp-extra-{idx}"

        # Assign temporary ids to extras to enable stable edge references
        for idx, ex in enumerate(extra):
            try:
                if not getattr(ex, "id", None):
                    ex.id = _stable_extra_id(ex)
            except Exception:
                continue

        # Generate edges from extras to episodic nodes
        new_edges: list[Edge] = []
        for ex in extra:
            try:
                md = ex.metadata or {}
                src = (md.get("source") or "").strip().lower()
                clip = md.get("clip_id")
                ts_raw = md.get("timestamp")
                tsf = None
                try:
                    tsf = float(ts_raw) if ts_raw is not None else None
                except Exception:
                    tsf = None
                tgt_id: str | None = None
                if clip is not None and clip in episodic_by_clip:
                    tgt_id = _nearest_in_seq(episodic_by_clip.get(clip, []), tsf)
                if tgt_id is None:
                    tgt_id = _nearest_in_seq(episodic_all, tsf)
                if not tgt_id:
                    continue
                if src == "thumbnail" and ex.modality == "image":
                    # text/episodic → image (APPEARS_IN) for consistency with VG mapping
                    new_edges.append(Edge(src_id=tgt_id, dst_id=ex.id, rel_type="appears_in", weight=1.0))
                elif src in {"llm_semantic", "asr"} and ex.modality == "text":
                    # semantic → episodic (DESCRIBES)
                    new_edges.append(Edge(src_id=ex.id, dst_id=tgt_id, rel_type="describes", weight=1.0))
            except Exception:
                continue
        if new_edges:
            edges.extend(new_edges)
    except Exception:
        pass
    entries.extend(extra)
    # 合并一次，避免 LLM 追加的文本与 VG 派生文本重复
    entries, edges = VideoGraphMapper.merge_in_batch(entries, edges)

    # 追加：为文本条目注入场景/对象/zero-shot 标签关键词，便于下游检索命中（不中断原有内容）
    try:
        # 从 vision 语义节点聚合标签
        vision = ctx.get("vision") or {}
        sem_nodes = vision.get("semantic_nodes") or []
        label_set: set[str] = set()

        def _add_label_variants(label: str) -> None:
            s = str(label).strip()
            if not s:
                return
            label_set.add(s)
            label_set.add(s.lower())
            label_set.add(s.replace("_", " "))

        if sem_nodes and vg is not None:
            for n in sem_nodes:
                try:
                    nid = n.get("node_id")
                    node_obj = getattr(vg, "nodes", {}).get(nid)
                    if not node_obj:
                        continue
                    lab = (node_obj.metadata.get("contents") or [None])[0]
                    if isinstance(lab, str) and lab.strip():
                        _add_label_variants(lab)
                except Exception:
                    continue
        # 若没有 vision 标签，尝试从配置的 zero_shot/scene/objects 提供一组静态关键词
        if not label_set:
            try:
                mema_cfg = load_memorization_config()
                labels = []
                labels += list((mema_cfg.get("pipeline", {}).get("zero_shot", {}).get("labels") or []))
                labels += list((mema_cfg.get("pipeline", {}).get("scene", {}).get("labels") or []))
                labels += list((mema_cfg.get("pipeline", {}).get("objects", {}).get("labels") or []))
                for lab in labels:
                    _add_label_variants(lab)
            except Exception:
                pass
        # 注入关键词：
        # - 将标签保存到 metadata.keywords（不污染主 contents）
        # - 限制数量到最多3个，减少噪声
        # - 默认不修改文本内容；仅在显式配置开启时才拼接到 contents
        if label_set:
            kw = list({w for w in label_set if isinstance(w, str) and len(w) <= 24})[:3]
            if kw:
                for e in entries:
                    try:
                        if getattr(e, "kind", "") in ("semantic", "episodic") and getattr(e, "modality", "") == "text":
                            # 确保保留原有metadata，避免丢失source等关键字段
                            if not hasattr(e, "metadata") or e.metadata is None:
                                e.metadata = {}
                            md = dict(e.metadata)
                            # 避免重复注入
                            if md.get("keywords_injected"):
                                continue
                            # 写入到 metadata.keywords
                            prev_kw = md.get("keywords")
                            try:
                                prev_kw_list = [str(x) for x in (prev_kw or [])] if isinstance(prev_kw, list) else []
                            except Exception:
                                prev_kw_list = []
                            merged_kw = list(dict.fromkeys(prev_kw_list + kw))[:3]
                            md["keywords"] = merged_kw
                            md["keywords_injected"] = True
                            # 可选：按配置拼接到文本（默认关闭以避免污染）
                            try:
                                inject_conf = (rctx.get("semantic") or {}).get("inject_keywords_into_contents", False)
                            except Exception:
                                inject_conf = False
                            if inject_conf and e.contents and isinstance(e.contents[0], str) and e.kind == "semantic":
                                src = str(md.get("source") or "").lower()
                                if src not in {"llm_semantic", "asr"}:
                                    suffix = " " + " ".join(merged_kw)
                                    e.contents[0] = (e.contents[0] + suffix).strip()
                            e.metadata = md
                    except Exception:
                        continue
    except Exception:
        pass

    # 如果有跨批历史索引（由上游/服务层提供），先做跨批折叠，并收集补写建议
    existing_index: Dict[tuple, str] | None = ctx.get("existing_index")
    meta_update_suggs: list[Dict[str, Any]] = []
    # 如果上游未提供 existing_index，但提供了 existing_entries，则在本地构建一个兼容索引，
    # 以支持 metadata_backfill（包含旧版 contents 被 keywords 注入的回退匹配）。
    if (not isinstance(existing_index, dict) or not existing_index) and isinstance(ctx.get("existing_entries"), list):
        try:
            from modules.memory.contracts.memory_models import MemoryEntry as _ME  # type: ignore
            ex_list = [e for e in ctx.get("existing_entries") if isinstance(e, _ME)]  # type: ignore[arg-type]

            def _norm_users(uids: Any) -> tuple:
                if isinstance(uids, list):
                    try:
                        return tuple(sorted([str(x) for x in uids]))
                    except Exception:
                        return tuple()
                return (str(uids),) if uids is not None else tuple()

            def _dedup_key_local(e: _ME) -> tuple:
                md = e.metadata or {}
                dom = md.get("memory_domain")
                run = md.get("run_id")
                ukey = _norm_users(md.get("user_id"))
                src = (md.get("source") or "").strip().lower()
                if e.modality == "text" and e.kind == "episodic":
                    clip = md.get("clip_id")
                    ts = md.get("timestamp")
                    if ts is None:
                        ts = md.get("start") if md.get("start") is not None else md.get("end")
                    try:
                        ts_norm = float(ts) if ts is not None else None
                    except Exception:
                        ts_norm = None
                    return (e.kind, e.modality, (clip, ts_norm), dom, run, ukey, src)
                if e.modality == "text" and e.contents:
                    norm = str(e.contents[0]).strip().lower()
                    return (e.kind, e.modality, norm, dom, run, ukey, src)
                return (e.kind, e.modality, tuple(e.contents or []), dom, run, ukey, src)

            def _strip_keywords_suffix(text: str, keywords: list[str]) -> str:
                if not isinstance(text, str) or not text:
                    return text
                t = text.strip()
                # 反复剥离位于末尾的关键词（顺序不敏感，宽松匹配）
                changed = True
                kw = [str(k).strip() for k in (keywords or []) if isinstance(k, str) and k.strip()]
                while changed and t:
                    changed = False
                    for k in kw:
                        suf = (" " + k)
                        if t.endswith(suf):
                            t = t[: -len(suf)]
                            t = t.strip()
                            changed = True
                return t.strip()

            ex_index: Dict[tuple, str] = {}
            for ee in ex_list:
                try:
                    k0 = _dedup_key_local(ee)
                    if k0 not in ex_index and ee.id:
                        ex_index[k0] = ee.id
                    # 兼容：缺少 source 的老键（去掉最后一个元素 src）
                    try:
                        k_legacy = tuple(list(k0)[:-1])
                        if k_legacy not in ex_index and ee.id:
                            ex_index[k_legacy] = ee.id
                    except Exception:
                        pass
                    # 兼容：旧版关键词注入污染了 contents，将 suffix 关键词剥离后再建键
                    try:
                        if ee.modality == "text" and ee.contents and isinstance(ee.contents[0], str):
                            md = ee.metadata or {}
                            kws = md.get("keywords") if isinstance(md.get("keywords"), list) else []
                            if (md.get("keywords_injected") is True) or (kws):
                                trimmed = _strip_keywords_suffix(str(ee.contents[0]), [str(x) for x in (kws or [])])
                                if trimmed and trimmed.lower() != str(ee.contents[0]).strip().lower():
                                    md2 = dict(md)
                                    # 构造一个临时键：仅替换规范化文本，其他维度不变
                                    k_list = list(k0)
                                    # 文本键位于索引2
                                    if len(k_list) >= 3:
                                        k_list[2] = trimmed.strip().lower()
                                        k_trim = tuple(k_list)
                                        if k_trim not in ex_index and ee.id:
                                            ex_index[k_trim] = ee.id
                                        # 缺少 source 的 trim 版本
                                        try:
                                            ex_index[tuple(k_list[:-1])] = ee.id
                                        except Exception:
                                            pass
                    except Exception:
                        pass
                except Exception:
                    continue
            if ex_index:
                existing_index = ex_index
                print(f"[DEBUG] Built existing_index with {len(ex_index)} keys")
                # Debug: print first few keys
                for i, (k, v) in enumerate(list(ex_index.items())[:3]):
                    print(f"[DEBUG]   key[{i}]: {k} -> {v}")
            else:
                print(f"[DEBUG] existing_index build resulted in empty dict")
        except Exception as e:
            # 构建失败则保持现状（无 existing_index）
            print(f"[DEBUG] existing_index build failed: {e}")
            pass
    print(f"[DEBUG] Before merge check: existing_index type={type(existing_index)}, is_dict={isinstance(existing_index, dict)}, bool={bool(existing_index) if isinstance(existing_index, dict) else 'N/A'}")
    if isinstance(existing_index, dict) and existing_index:
        print(f"[DEBUG] Calling merge_with_existing_collect_updates with {len(entries)} entries and index size {len(existing_index)}")
        # Debug: print new entry keys for comparison
        for i, e in enumerate(entries[:3]):
            try:
                if e.modality == "text" and e.contents:
                    norm_txt = str(e.contents[0]).strip().lower()
                    md = e.metadata or {}
                    src = (md.get("source") or "").strip().lower()
                    print(f"[DEBUG]   new_entry[{i}]: modality=text, norm_text='{norm_txt}', source='{src}'")
            except Exception:
                pass
        try:
            kept, new_edges2, _, patches = VideoGraphMapper.merge_with_existing_collect_updates(entries, edges, existing_index)  # type: ignore[attr-defined]
            print(f"[DEBUG] merge result: kept={len(kept)}, patches={len(patches)}")
            if patches:
                for tid, patch in list(patches.items())[:2]:
                    print(f"[DEBUG]   patch for {tid}: {patch}")
            entries, edges = kept, new_edges2
            # 生成补写建议（不强制自动应用，受 merge_policy.auto_apply_update 控制）
            for tid, patch in (patches or {}).items():
                try:
                    meta_update_suggs.append({
                        "action": "UPDATE",
                        "target_id": tid,
                        "patch": {"metadata": dict(patch.get("metadata") or {})},
                        "reason": "metadata_backfill",
                        "applied": False,
                    })
                except Exception:
                    continue
        except Exception:
            # 兼容旧版本（无 collect_updates 方法时）
            entries, edges, _ = VideoGraphMapper.merge_with_existing(entries, edges, existing_index)

    # 基于 existing_entries（如有）做合并建议；可选自动应用
    suggestions = []
    # 先注入 metadata 补写建议，后续与 LLM/规则建议统一处理
    if meta_update_suggs:
        suggestions.extend(meta_update_suggs)
    existing_entries = ctx.get("existing_entries") or []
    merge_policy = (rctx.get("merge_policy") or {}) if isinstance(rctx.get("merge_policy"), dict) else {}
    auto_apply_update = bool(merge_policy.get("auto_apply_update", False))
    auto_apply_reinforce = bool(merge_policy.get("auto_apply_reinforce", False))
    # 新增：metadata_backfill 的自动应用默认开启（仅限白名单安全字段，不更改文本/三键）。
    auto_apply_backfill = merge_policy.get("auto_apply_backfill")
    if auto_apply_backfill is None:
        auto_apply_backfill = True
    merge_mode = str(merge_policy.get("mode", "rule")).lower()  # rule | llm | hybrid

    # 准备适配器（允许测试替换注入）
    mode = str(rctx.get("memory_mode", "local"))
    base = rctx.get("memory_base_url")
    adapter = ctx.get("memory_adapter") or MemoryAdapter(mode=mode, base_url=base)
    adapter.set_routing_headers(build_routing_headers(rctx))
    ctx["memory_adapter"] = adapter

    applied_versions: list[str] = []
    if isinstance(existing_entries, list) and existing_entries:
        # 记录写前 entries 备查（用于生成 UPDATE 补丁）
        ctx["_entries_before_write"] = list(entries)
        update_fold_index = {}
        if merge_mode in ("llm", "hybrid"):
            dec = ctx.get("merge_decider") or LLMMergeDecider()
            try:
                llm_suggs = dec.decide_batch(existing_entries, list(entries), rctx)
            except Exception:
                llm_suggs = []
            # 如果 hybrid 且 LLM 无建议，回退规则
            if not llm_suggs and merge_mode == "hybrid":
                merge_mode_effective = "rule"
            else:
                merge_mode_effective = "llm"
            if merge_mode_effective == "llm":
                for s in llm_suggs:
                    try:
                        action = str(s.get("action", "")).upper()
                        if action not in ("UPDATE", "REINFORCE", "ADD"):
                            continue
                        item = {
                            "new_id": s.get("new_id"),
                            "action": action,
                            "target_id": s.get("target_id"),
                            "score": round(float(s.get("score", 0.0)), 3),
                            "reason": s.get("reason") or "",
                            "applied": False,
                        }
                        suggestions.append(item)
                        if auto_apply_update and action == "UPDATE" and s.get("target_id"):
                            # 找出对应 new entry
                            ne = next((e for e in entries if e.id == s.get("new_id")), None)
                            if ne is not None and hasattr(VideoGraphMapper, "_dedup_key"):
                                try:
                                    k = VideoGraphMapper._dedup_key(ne)  # type: ignore[attr-defined]
                                    update_fold_index[k] = s.get("target_id")  # type: ignore[arg-type]
                                    item["applied"] = True
                                except Exception:
                                    pass
                    except Exception:
                        pass
        if merge_mode == "rule" or (merge_mode in ("llm", "hybrid") and not suggestions):
            for e in list(entries):
                try:
                    d = decide_merge(existing_entries, e)
                    if d.action in ("UPDATE", "REINFORCE"):
                        item = {
                            "new_id": e.id,
                            "action": d.action,
                            "target_id": d.target_id,
                            "score": round(float(d.score), 3),
                            "reason": d.reason,
                            "applied": False,
                        }
                        suggestions.append(item)
                        try:
                            inc("mema_merge_suggestions_total", labels={"action": d.action})
                        except Exception:
                            pass
                        if auto_apply_update and d.action == "UPDATE" and d.target_id and hasattr(VideoGraphMapper, "_dedup_key"):
                            try:
                                k = VideoGraphMapper._dedup_key(e)  # type: ignore[attr-defined]
                                update_fold_index[k] = d.target_id
                                item["applied"] = True
                            except Exception:
                                pass
                except Exception:
                    pass
        # 写前折叠 UPDATE 建议，避免重复写入
        if update_fold_index:
            entries, edges, _ = VideoGraphMapper.merge_with_existing(entries, edges, update_fold_index)
    prev_write_override = rtconf.get_write_override()
    dedup_flag = rctx.get("memory_dedup_enabled")
    restore_write_override = False
    if dedup_flag is not None:
        try:
            rtconf.set_write_params(dedup_enabled=bool(dedup_flag))
            restore_write_override = True
        except Exception:
            restore_write_override = False
    try:
        result = await adapter.write(entries, edges)
    finally:
        if restore_write_override:
            try:
                if "dedup_enabled" in prev_write_override:
                    rtconf.set_write_params(dedup_enabled=prev_write_override.get("dedup_enabled"))
                else:
                    rtconf.set_write_params(dedup_enabled=None)
            except Exception:
                pass

    # 尝试建立 equivalence 候选（受编辑安全保护，默认不确认将失败，此处记录 pending）
    pendings = []
    try:
        eq_pairs = mapper.extract_equivalence_candidates(vg)
        for src_eid, char_eid in eq_pairs:
            resp = await adapter.link(src_eid, char_eid, "equivalence", confirm=False)
            if not resp.get("ok"):
                pendings.append({"src": src_eid, "dst": char_eid, "error": resp.get("error")})
    except Exception:
        pass

    # 写后：应用 UPDATE/REINFORCE 补丁（最小安全实现）
    if suggestions:
        for s in suggestions:
            try:
                if s.get("applied") and auto_apply_update and s.get("action") == "UPDATE" and s.get("target_id"):
                    # 找回 new entry 内容
                    new_e = None
                    for e in (ctx.get("_entries_before_write") or []):
                        if e.id == s.get("new_id"):
                            new_e = e
                            break
                    if new_e is not None:
                        patch = {"contents": list(new_e.contents or []), "metadata": {"updated_by": "auto_merge"}}
                        resp = await adapter.update(str(s.get("target_id")), patch, reason="auto_merge_update")
                        ver = resp.get("version") if isinstance(resp, dict) else None
                        if ver:
                            s["version"] = ver
                            applied_versions.append(ver)
                        try:
                            inc("mema_auto_merge_update_total")
                        except Exception:
                            pass
                # 直接携带 patch 的 UPDATE 建议（例如 metadata_backfill）
                if (auto_apply_update or (auto_apply_backfill and str(s.get("reason")) == "metadata_backfill")) and s.get("action") == "UPDATE" and s.get("target_id") and isinstance(s.get("patch"), dict):
                    resp = await adapter.update(str(s.get("target_id")), s.get("patch"), reason=str(s.get("reason") or "auto_merge_update"))
                    ver = resp.get("version") if isinstance(resp, dict) else None
                    if ver:
                        s["version"] = ver
                        applied_versions.append(ver)
                    s["applied"] = True
                    try:
                        inc("mema_auto_merge_update_total")
                    except Exception:
                        pass
                elif auto_apply_reinforce and s.get("action") == "REINFORCE" and s.get("target_id"):
                    resp = await adapter.update(str(s.get("target_id")), {"metadata": {"reinforced": True}}, reason="auto_merge_reinforce")
                    ver = resp.get("version") if isinstance(resp, dict) else None
                    if ver:
                        s["version"] = ver
                        applied_versions.append(ver)
                    try:
                        inc("mema_auto_merge_reinforce_total")
                    except Exception:
                        pass
            except Exception:
                pass

    # 采样日志（可选）
    slog_cfg = (ctx.get("sampling_log") or {}) if isinstance(ctx.get("sampling_log"), dict) else {}
    if slog_cfg.get("enabled"):
        try:
            logger = SamplingLogger(
                path=str(slog_cfg.get("path", ".logs/memorization_agent.jsonl")),
                sample_rate=float(slog_cfg.get("sample_rate", 0.1)),
                max_bytes=int(slog_cfg.get("max_bytes", 5_000_000)),
                masking=(slog_cfg.get("masking") or {}),
            )
            logger.log({
                "video_path": ctx.get("video_path"),
                "written": int(result.get("count", len(entries))),
                "merge_suggestions": suggestions,
                "equivalence_pending": pendings,
            })
        except Exception:
            pass
    latency_ms = int((time.perf_counter() - stage_started) * 1000)
    try:
        log_stage(
            "write_memory",
            status="ok",
            latency_ms=latency_ms,
            counts={
                "entries": len(entries),
                "edges": len(edges),
                "graph_edges": graph_edges_written,
                "pending_equiv": len(pendings),
                "written": result.get("count", len(entries)),
            },
        )
    except Exception:
        pass

    return True, {
        "written": result.get("count", len(entries)),
        "version": result.get("version"),
        "equivalence_pending": pendings,
        "merge_suggestions": suggestions,
        "applied_versions": applied_versions,
        # observability on batch/merge effects
        "mapped_entries": mapped_entries_count,
        "mapped_edges": mapped_edges_count,
        "after_batch_entries": after_batch_entries_count,
        "after_batch_edges": after_batch_edges_count,
    }


def step_report(ctx: Dict[str, Any]) -> Dict[str, Any]:
    # respect summary control at orchestrator level; here we just assemble a dict
    s = {
        "video_path": ctx.get("video_path"),
        "meta": ctx.get("meta"),
        "vg_nodes": len(getattr(ctx.get("vg"), "nodes", {})) if ctx.get("vg") else 0,
        "vg_edges": len(getattr(ctx.get("vg"), "edges", {})) if ctx.get("vg") else 0,
    }
    return s
