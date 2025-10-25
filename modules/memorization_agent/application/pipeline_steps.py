from __future__ import annotations

"""
Default pipeline steps used by Orchestrator (DAG mode).
These wrap ops.* functions and coordinate a VideoGraph instance.

Notes:
- Audio/diarization step is optional; only imported if enabled in config to avoid heavy deps before adaptation.
"""

from typing import Dict, Any, List, Optional, Tuple
from contextlib import contextmanager
import os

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
from modules.memory.application import runtime_config as rtconf
from modules.memory import MemoryEntry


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
    try:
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
    except Exception:
        yield


def step_probe(ctx: Dict[str, Any]) -> Dict[str, Any]:
    vp = ctx["video_path"]
    from modules.memorization_agent.ops import video_processing
    meta = video_processing.get_video_info(vp)
    _ensure_processing_config(ctx)
    ctx["meta"] = meta
    return meta


def step_slice(ctx: Dict[str, Any]) -> Dict[str, Any]:
    vp = ctx["video_path"]
    fps_cfg = ctx.get("routing_ctx", {}).get("fps", 5)
    try:
        fps = float(fps_cfg)
    except Exception:
        fps = 5.0
    if fps <= 0:
        fps = 5.0
    from modules.memorization_agent.ops import video_processing
    b64_video, frames, b64_audio = video_processing.process_video_clip(vp, fps=fps)

    cfg = _ensure_processing_config(ctx)
    meta = ctx.get("meta") or {}
    duration = float(meta.get("duration") or 0.0)
    if duration <= 0 and frames:
        duration = len(frames) / float(fps or 1.0)
    duration = max(duration, 0.0)
    effective_fps = (len(frames) / duration) if (duration > 0 and frames) else float(fps or 0.0)

    slice_duration = cfg.get("slice_duration", 30)
    try:
        slice_duration = float(slice_duration)
    except Exception:
        slice_duration = 30.0
    if slice_duration <= 0:
        slice_duration = duration if duration > 0 else 30.0

    segments: list[dict[str, Any]] = []
    if frames and effective_fps:
        frames_per_segment = max(int(effective_fps * slice_duration), 1)
        for start in range(0, len(frames), frames_per_segment):
            end = min(len(frames), start + frames_per_segment)
            start_time = start / effective_fps
            end_time = min(duration, end / effective_fps)
            segments.append(
                {
                    "index": len(segments),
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
                "start": 0.0,
                "end": duration,
                "frame_start": 0,
                "frame_end": len(frames) - 1,
                "frame_count": len(frames),
            }
        )

    out = {
        "video_b64": b64_video,
        "frames": frames,
        "audio_b64": b64_audio,
        "segments": segments,
        "total_duration": duration,
        "sample_fps": effective_fps,
    }
    ctx["slice"] = out
    return out


def step_vision(ctx: Dict[str, Any]) -> Dict[str, Any]:
    try:
        op = get_operator("vision")
    except Exception:
        op = None
    if callable(op):
        out = op(ctx) or {}
        ctx["vision"] = out
        return out

    frames = (ctx.get("slice") or {}).get("frames") or []
    if not frames:
        ctx["vision"] = {"id2faces": {}, "semantic_nodes": []}
        return ctx["vision"]

    vg = _ensure_videograph(ctx)
    cfg = _ensure_processing_config(ctx)
    cache_dir = ctx.get("orchestrator_config", {}).get("cache_dir", ".cache/memorization")
    os.makedirs(cache_dir, exist_ok=True)
    cluster_min_size = int(cfg.get("face_cluster_min_size", 0))
    cache_name = f"faces_min{cluster_min_size}.json"
    save_path = os.path.join(cache_dir, cache_name)
    if bool((ctx.get("routing_ctx") or {}).get("refresh_faces")) and os.path.exists(save_path):
        try:
            os.remove(save_path)
        except OSError:
            pass

    from modules.memorization_agent.ops import face_processing

    # suppress native outputs from onnxruntime/insightface during heavy init
    with _suppress_native_output():
        id2faces = face_processing.process_faces(vg, frames, save_path, preprocessing=[])
    segments = _segments_from_ctx(ctx)
    sample_fps = float((ctx.get("slice") or {}).get("sample_fps") or 0.0)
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
    if bool(enable_objects):
        try:
            obj_op = get_operator("objects")
        except Exception:
            obj_op = None
        if callable(obj_op):
            try:
                objects_result = obj_op(ctx) or {}
            except Exception:
                objects_result = {}
        else:
            try:
                from modules.memorization_agent.ops.object_detection_yolo import yolo_objects_operator

                objects_result = yolo_objects_operator(ctx) or {}
            except Exception:
                objects_result = {}
        for det in objects_result.get("detections", []) or []:
            label = det.get("label")
            if not label:
                continue
            frame_id = int(det.get("frame_id", -1))
            clip_info = _clip_for_frame(segments, frame_id) if frame_id >= 0 else None
            clip_id = clip_info[0] if clip_info else None
            timestamp = None
            if frame_id >= 0 and sample_fps > 0:
                timestamp = frame_id / sample_fps
            meta = {
                "contents": [str(label)],
                "score": float(det.get("score", 0.0)),
                "source": "objects",
            }
            if clip_id is not None:
                meta["clip_id"] = clip_id
            if timestamp is not None:
                meta["timestamp"] = timestamp
            if frame_id >= 0:
                meta["frame_id"] = frame_id
            _register_semantic(str(label), meta)

    scenes_result: Dict[str, Any] = {}
    enable_scenes = rctx.get("enable_scene")
    if enable_scenes is None:
        enable_scenes = True
    if bool(enable_scenes):
        try:
            scene_op = get_operator("scene")
        except Exception:
            scene_op = None
        if callable(scene_op):
            try:
                scenes_result = scene_op(ctx) or {}
            except Exception:
                scenes_result = {}
        else:
            try:
                from modules.memorization_agent.ops.scene_classify_clip import clip_scene_operator

                scenes_result = clip_scene_operator(ctx) or {}
            except Exception:
                scenes_result = {}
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

    vision_out = {"id2faces": id2faces, "semantic_nodes": semantic_nodes}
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
        out = op(ctx) or {}
        ctx["audio"] = out
        return out
    # optional: only import when enabled
    enable = bool(ctx.get("routing_ctx", {}).get("enable_diarization", False))
    audio_b64 = ctx.get("slice", {}).get("audio_b64")
    if not enable or not audio_b64:
        ctx["audio"] = {}
        return {}
    from modules.memorization_agent.ops import voice_processing  # local import to avoid import-time deps

    vg = _ensure_videograph(ctx)
    cache_dir = ctx.get("orchestrator_config", {}).get("cache_dir", ".cache/memorization")
    os.makedirs(cache_dir, exist_ok=True)
    save_path = os.path.join(cache_dir, "audios.json")
    id2audios = voice_processing.process_voices(vg, audio_b64, ctx.get("slice", {}).get("video_b64"), save_path, preprocessing=[])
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
        for arr in (id2audios or {}).values():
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
                asr_items.append({
                    "text": str(txt),
                    "clip_id": clip_id,
                    "timestamp": timestamp,
                })
        if asr_items:
            ctx["asr_memories"] = asr_items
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

    for seg in segments:
        clip_id = int(seg.get("index", 0))
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        frame_start = int(seg.get("frame_start", 0))
        frame_end = int(seg.get("frame_end", frame_start))
        metadata = {
            "contents": [f"segment#{clip_id} [{start:.2f}-{end:.2f}]"],
            "clip_id": clip_id,
            "timestamp": start,
            "start": start,
            "end": end,
            "frame_start": frame_start,
            "frame_end": frame_end,
        }
        episodic_id = vg.add_episodic_node(metadata)
        episodic_nodes.append({"node_id": episodic_id, "clip_id": clip_id})

        for faces in id2faces.values():
            for face in faces or []:
                matched = face.get("matched_node") if isinstance(face, dict) else None
                if matched is None:
                    continue
                frame_id = int(face.get("frame_id", -1))
                if frame_id < 0:
                    continue
                if frame_start <= frame_id <= frame_end:
                    if vg.add_edge(episodic_id, int(matched)):
                        face_links += 1

        seg_start = start
        seg_end = end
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
                if vg.add_edge(episodic_id, int(matched)):
                    voice_links += 1

        for sem in semantic_nodes:
            if sem.get("clip_id") == clip_id:
                if vg.add_edge(sem["node_id"], episodic_id):
                    semantic_links += 1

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
    return fus


def step_build_graph(ctx: Dict[str, Any]) -> Dict[str, Any]:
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

    return {
        "vg_nodes": node_count,
        "vg_edges": len(vg_edges),
        "nodes_created": node_count,
        "edges_created": unique_edges,
        "graph_density": graph_density,
        "node_types": node_types,
        "edge_types": edge_types,
    }


def step_semantic_enhance(ctx: Dict[str, Any]) -> Dict[str, Any]:
    # 可通过 routing_ctx.enable_llm_semantic 控制是否启用
    enable = bool(ctx.get("routing_ctx", {}).get("enable_llm_semantic", False))
    if not enable:
        ctx["semantic_memories"] = []
        return {"semantic_enhance": False}
    # 选择 Provider：ctx.llm_provider 优先；否则根据 routing_ctx.llm_provider_name 选择；默认 DefaultLLMProvider
    provider: Optional[LLMProvider] = ctx.get("llm_provider")
    if provider is None:
        name = str(ctx.get("routing_ctx", {}).get("llm_provider_name", "default")).lower()
        if name in ("m3_style", "m3style"):
            provider = M3StyleLLMProvider()
        else:
            provider = DefaultLLMProvider()
    # prefer structured if available
    episodic = []
    semantic = []
    eq_pairs = []
    if hasattr(provider, "generate_structured"):
        try:
            out = provider.generate_structured(ctx)  # type: ignore[attr-defined]
            episodic = out.get("episodic", []) or []
            semantic = out.get("semantic", []) or []
            eq_pairs = out.get("equivalence", []) or []
        except Exception:
            semantic = provider.generate_semantic_memories(ctx)
    else:
        semantic = provider.generate_semantic_memories(ctx)
    ctx["episodic_memories"] = episodic
    # Fallback: if semantic is empty and enabled, synthesize sentence-like facts from tags
    semantic_fallback = bool((ctx.get("routing_ctx", {}).get("llm_semantic", {}) or {}).get("fallback_from_tags", False))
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
                semantic = synthesized
        except Exception:
            pass
    ctx["semantic_memories"] = semantic
    # Debug: 打印语义描述样例与计数，便于检查是否“句子型”足够
    try:
        if semantic:
            samples = ", ".join([str(s)[:48] for s in semantic[:5]])
            print(f"📝 语义描述: {len(semantic)} 条；样例: {samples}")
        else:
            print("📝 语义描述: 0 条（可能仅存在标签型语义）")
    except Exception:
        pass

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
    entries, edges = mapper.map(vg, defaults=defaults)
    mapped_entries_count = len(entries)
    mapped_edges_count = len(edges)
    # 冲突合并（批内去重）：统一条目/边，避免重复写入
    entries, edges = VideoGraphMapper.merge_in_batch(entries, edges)
    after_batch_entries_count = len(entries)
    after_batch_edges_count = len(edges)
    # 附加 LLM 语义增强 + ASR 文本事实为 semantic 文本条目
    extra = []
    for txt in (ctx.get("semantic_memories") or []):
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
    entries.extend(extra)
    # 合并一次，避免 LLM 追加的文本与 VG 派生文本重复
    entries, edges = VideoGraphMapper.merge_in_batch(entries, edges)

    # 如果有跨批历史索引（由上游/服务层提供），先做跨批折叠
    existing_index = ctx.get("existing_index")
    if isinstance(existing_index, dict) and existing_index:
        entries, edges, _ = VideoGraphMapper.merge_with_existing(entries, edges, existing_index)

    # 基于 existing_entries（如有）做合并建议；可选自动应用
    suggestions = []
    existing_entries = ctx.get("existing_entries") or []
    merge_policy = (rctx.get("merge_policy") or {}) if isinstance(rctx.get("merge_policy"), dict) else {}
    auto_apply_update = bool(merge_policy.get("auto_apply_update", False))
    auto_apply_reinforce = bool(merge_policy.get("auto_apply_reinforce", False))
    merge_mode = str(merge_policy.get("mode", "rule")).lower()  # rule | llm | hybrid

    # 准备适配器（允许测试替换注入）
    mode = str(rctx.get("memory_mode", "local"))
    base = rctx.get("memory_base_url")
    adapter = ctx.get("memory_adapter") or MemoryAdapter(mode=mode, base_url=base)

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
