#!/usr/bin/env python3
"""
Memorization Agent graph visualization generator.

Features:
- Loads latest graph/VLM JSON artifacts (glob patterns) from a data directory.
- Renders an interactive vis-network HTML (`pipeline_viz.html` by default).
- Defaults output to repo `docs/visualizations/` for easy documentation linking.

Config precedence: CLI args > viz_config.json (if present) > built-in defaults.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIRS = [
    REPO_ROOT / ".artifacts/memorization",
    REPO_ROOT / ".artifacts/memorization_real",
    REPO_ROOT / ".artifacts/mema_dev/graph_builder",
]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "docs/visualizations"
DEFAULT_CONFIG_FILE = Path(__file__).with_name("viz_config.json")


@dataclass(frozen=True)
class VizConfig:
    data_dirs: List[Path]
    output_dir: Path
    graph_pattern: str
    vlm_pattern: str
    output: str


def load_json_file(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception as exc:  # pragma: no cover - defensive log
        print(f"[WARN] Failed to load config {path}: {exc}")
        return None


def _gather_files(base_dirs: Sequence[Path], pattern: str) -> List[Path]:
    out: List[Path] = []
    for base in base_dirs:
        if not base.exists():
            continue
        out.extend(base.rglob(pattern))
    return out


def _pick_latest(candidates: List[Path]) -> Optional[Path]:
    if not candidates:
        return None
    # Prefer non-mock if available
    non_mock = [p for p in candidates if "mock" not in p.name.lower()]
    pool = non_mock if non_mock else candidates
    return max(pool, key=lambda p: p.stat().st_ctime)


def load_latest_json(base_dirs: Sequence[Path], pattern: str) -> Optional[Dict[str, Any]]:
    files = _gather_files(base_dirs, pattern)
    chosen = _pick_latest(files)
    if not chosen:
        print(f"[WARN] No files matched pattern '{pattern}' under {list(base_dirs)}")
        return None
    print(f"[INFO] Loading: {chosen}")
    try:
        with chosen.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception as exc:
        print(f"[WARN] Failed to load {chosen}: {exc}")
        return None


def build_stats(graph_data: Optional[Dict[str, Any]]) -> Dict[str, int]:
    if not graph_data:
        return {k: 0 for k in ("segments", "entities", "events", "places", "evidences", "utterances", "edges", "time_slices")}
    return {
        "segments": len(graph_data.get("segments", [])),
        "entities": len(graph_data.get("entities", [])),
        "events": len(graph_data.get("events", [])),
        "places": len(graph_data.get("places", [])),
        "evidences": len(graph_data.get("evidences", [])),
        "utterances": len(graph_data.get("utterances", [])),
        "edges": len(graph_data.get("edges", [])),
        "time_slices": len(graph_data.get("time_slices", [])),
    }


def _load_thumbnails_base64() -> List[str]:
    import base64

    cand_dirs = [
        REPO_ROOT / ".artifacts/memorization/thumbnails",
        REPO_ROOT / ".artifacts/thumbnails",
    ]
    thumbs: List[str] = []
    for d in cand_dirs:
        if not d.exists():
            continue
        for img in sorted(d.glob("*.jpg")):
            try:
                data = img.read_bytes()
                thumbs.append(base64.b64encode(data).decode("utf-8"))
            except Exception:
                continue
    return thumbs


def build_vlm_snapshot(
    vlm_data: Optional[Dict[str, Any]], graph_data: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Best-effort extraction of VLM inputs/outputs for snapshot rendering.
    Tries to stay defensive against sparse/unknown schemas.
    """
    snapshot: Dict[str, Any] = {
        "frame_count": 0,
        "frame_images": [],  # base64 or data URIs
        "prompts": [],
        "outputs": [],
        "equivalences": [],
    }

    def _append_unique(target: List[str], val: Optional[str]) -> None:
        if not val:
            return
        val = str(val).strip()
        if val and val not in target:
            target.append(val)

    def _maybe_frames(data: Any) -> List[Any]:
        if not data:
            return []
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in ("frames", "images", "inputs"):
                v = data.get(k)
                if isinstance(v, list):
                    return v
        return []

    def _maybe_str_list(data: Any, keys: Sequence[str]) -> List[str]:
        out: List[str] = []
        if not isinstance(data, dict):
            return out
        for k in keys:
            v = data.get(k)
            if isinstance(v, str):
                _append_unique(out, v)
            elif isinstance(v, list):
                for itm in v:
                    if isinstance(itm, str):
                        _append_unique(out, itm)
        return out

    def _maybe_messages(data: Any) -> List[str]:
        out: List[str] = []
        if not isinstance(data, dict):
            return out
        msgs = data.get("messages")
        if not isinstance(msgs, list):
            return out
        for m in msgs:
            if isinstance(m, dict):
                _append_unique(out, m.get("content") or m.get("text"))
            elif isinstance(m, str):
                _append_unique(out, m)
        return out

    def _extract_frame_images(frames: List[Any]) -> List[str]:
        imgs: List[str] = []
        for f in frames:
            if isinstance(f, str):
                if len(f) > 50:  # likely base64/data uri
                    imgs.append(f)
            elif isinstance(f, dict):
                cand = f.get("image") or f.get("base64") or f.get("content")
                if isinstance(cand, str) and len(cand) > 50:
                    imgs.append(cand)
            if len(imgs) >= 4:
                break
        return imgs

    frames = _maybe_frames(vlm_data)
    snapshot["frame_count"] = len(frames)
    snapshot["frame_images"] = _extract_frame_images(frames)

    # Prompts: prompt/instruction/query/messages
    for s in _maybe_str_list(vlm_data, ("prompt", "instruction", "query", "question", "system", "user")):
        _append_unique(snapshot["prompts"], s)
    for s in _maybe_messages(vlm_data):
        _append_unique(snapshot["prompts"], s)

    # Outputs: semantic/episodic/timeline/answer/response/caption
    for s in _maybe_str_list(vlm_data, ("semantic", "episodic", "answer", "response", "caption", "output", "result")):
        _append_unique(snapshot["outputs"], s)
    if isinstance(vlm_data, dict):
        timeline = vlm_data.get("semantic_timeline") or vlm_data.get("timeline")
        if isinstance(timeline, list):
            for item in timeline:
                if isinstance(item, dict):
                    _append_unique(snapshot["outputs"], item.get("text"))

    # Equivalence pairs for re-id
    if isinstance(vlm_data, dict):
        eqs = vlm_data.get("equivalence") or vlm_data.get("equivalences")
        if isinstance(eqs, list):
            snapshot["equivalences"] = [
                [str(p[0]), str(p[1])] for p in eqs if isinstance(p, (list, tuple)) and len(p) == 2
            ]

    # Fallback thumbnails from graph evidences/entities when VLM frames unavailable
    if not snapshot["frame_images"] and isinstance(graph_data, dict):
        imgs: List[str] = []
        for ev in (graph_data.get("evidences") or []):
            if not isinstance(ev, dict):
                continue
            b64 = ev.get("face_image") or (ev.get("extras") or {}).get("face_base64")
            if isinstance(b64, str) and len(b64) > 50:
                imgs.append(b64)
            if len(imgs) >= 4:
                break
        if not imgs:
            for ent in (graph_data.get("entities") or []):
                if not isinstance(ent, dict):
                    continue
                b64 = ent.get("face_image")
                if isinstance(b64, str) and len(b64) > 50:
                    imgs.append(b64)
                if len(imgs) >= 4:
                    break
        snapshot["frame_images"] = imgs
    # If frames were missing but we found images, use them to infer count for display
    if snapshot.get("frame_count", 0) == 0 and snapshot.get("frame_images"):
        snapshot["frame_count"] = len(snapshot["frame_images"])

    return snapshot


def enrich_face_images(graph: Optional[Dict[str, Any]]) -> None:
    """
    Attach face_image (base64) to face evidences and person entities.
    Priority:
    1) evidence.extras.face_base64 if present
    2) extras.thumbnail_ref (read file)
    3) decode from video frame using bbox/offset/source_id
    4) existing evidence.face_image
    5) fallback thumbnails (deterministic per-node)
    """
    if not isinstance(graph, dict):
        return

    evidences: List[Dict[str, Any]] = [e for e in (graph.get("evidences") or []) if isinstance(e, dict)]
    entities: List[Dict[str, Any]] = [e for e in (graph.get("entities") or []) if isinstance(e, dict)]

    thumbs = _load_thumbnails_base64()

    import hashlib
    import re
    import base64

    # lazy import for cv2
    def _maybe_crop_from_video(ev: Dict[str, Any]) -> Optional[str]:
        try:
            import cv2  # type: ignore
        except Exception:
            return None
        src = ev.get("source_id") or ev.get("video_id") or ""
        if not src:
            return None
        # assume demo/data/<source_id> relative to repo
        video_path = (REPO_ROOT / "demo/data" / src).resolve()
        if not video_path.exists():
            return None
        bbox_raw = ev.get("bbox")
        try:
            if isinstance(bbox_raw, str):
                import json as _json
                bbox = _json.loads(bbox_raw)
            else:
                bbox = bbox_raw
            x1, y1, x2, y2 = map(int, bbox)
        except Exception:
            return None
        offset = ev.get("offset_in_segment")
        if offset is None:
            return None
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        duration_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        frame_idx = int(offset)
        # if offset seems seconds (small), convert; if big, keep as frame index
        if offset < 300:  # <5min likely seconds
            frame_idx = int(offset * fps)
        elif duration_frames and offset < duration_frames:
            frame_idx = int(offset)
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.release()
            return None
        h, w, _ = frame.shape
        x1c = max(0, min(w - 1, x1))
        y1c = max(0, min(h - 1, y1))
        x2c = max(x1c + 1, min(w, x2))
        y2c = max(y1c + 1, min(h, y2))
        crop = frame[y1c:y2c, x1c:x2c]
        if crop.size == 0:
            cap.release()
            return None
        ok, buf = cv2.imencode(".jpg", crop)
        cap.release()
        if not ok:
            return None
        return base64.b64encode(buf.tobytes()).decode("utf-8")

    def _hash_pick(key: str) -> Optional[str]:
        if not thumbs:
            return None
        h = hashlib.md5(key.encode("utf-8")).hexdigest()
        idx = int(h, 16) % len(thumbs)
        return thumbs[idx]

    def _extract_face_id(text: str) -> Optional[str]:
        # match face_123 or cluster_5
        m = re.search(r"(face_\\d+|cluster_\\d+)", text or "", re.IGNORECASE)
        return m.group(1).lower() if m else None

    face_image_by_cluster: Dict[str, str] = {}
    face_source_by_cluster: Dict[str, str] = {}

    def _assign(ev: Dict[str, Any], b64: str, source: str) -> None:
        ev["face_image"] = b64
        ev["face_image_source"] = source

    def _maybe_from_thumb_ref(ev: Dict[str, Any]) -> Optional[str]:
        ref = (ev.get("extras") or {}).get("thumbnail_ref")
        if not ref:
            return None
        p = Path(ref)
        if not p.is_absolute():
            p = REPO_ROOT / ref
        if not p.exists():
            return None
        try:
            return base64.b64encode(p.read_bytes()).decode("utf-8")
        except Exception:
            return None

    # attach to evidences
    for ev in evidences:
        if ev.get("face_image"):
            continue
        extras = ev.get("extras") or {}
        face_b64 = extras.get("face_base64")
        if face_b64:
            _assign(ev, face_b64, "provided")
            cid = _extract_face_id(str(extras.get("cluster_id") or ev.get("id") or ""))
            if cid:
                face_image_by_cluster.setdefault(cid, face_b64)
                face_source_by_cluster.setdefault(cid, "provided")
            continue
        ref_b64 = _maybe_from_thumb_ref(ev)
        if ref_b64:
            _assign(ev, ref_b64, "thumbnail_ref")
            cid = _extract_face_id(str(extras.get("cluster_id") or ev.get("id") or ""))
            if cid:
                face_image_by_cluster.setdefault(cid, ref_b64)
                face_source_by_cluster.setdefault(cid, "thumbnail_ref")
            continue
        cropped = _maybe_crop_from_video(ev)
        if cropped:
            _assign(ev, cropped, "video_crop")
            cid = _extract_face_id(str(extras.get("cluster_id") or ev.get("id") or ""))
            if cid:
                face_image_by_cluster.setdefault(cid, cropped)
                face_source_by_cluster.setdefault(cid, "video_crop")
            continue
        cid = _extract_face_id(str(extras.get("cluster_id") or ev.get("id") or ""))
        if cid and cid in face_image_by_cluster:
            _assign(ev, face_image_by_cluster[cid], face_source_by_cluster.get(cid, "cluster"))
        elif str(ev.get("subtype", "")).lower() == "face":
            pick = _hash_pick(str(ev.get("id") or cid or "face"))
            if pick:
                _assign(ev, pick, "fallback_thumb")
                if cid:
                    face_image_by_cluster.setdefault(cid, pick)
                    face_source_by_cluster.setdefault(cid, "fallback_thumb")

    # reuse cluster-based face for entities
    for ent in entities:
        if ent.get("face_image"):
            continue
        cid = _extract_face_id(str(ent.get("id") or ent.get("cluster_label") or ""))
        if cid and cid in face_image_by_cluster:
            _assign(ent, face_image_by_cluster[cid], face_source_by_cluster.get(cid, "cluster"))
            continue
        kind = str(ent.get("kind") or ent.get("type") or "").lower()
        name = str(ent.get("name") or "").lower()
        if kind in ("person", "people", "face") or "face" in name or "person" in name or "speaker" in name:
            pick = _hash_pick(str(ent.get("id") or cid or "person"))
            if pick:
                _assign(ent, pick, "fallback_thumb")


def generate_html(
    graph_data: Optional[Dict[str, Any]],
    vlm_data: Optional[Dict[str, Any]],
    stats: Dict[str, int],
    vlm_snapshot: Dict[str, Any],
) -> str:
    generated_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    graph_json = json.dumps(graph_data) if graph_data else "null"
    vlm_json = json.dumps(vlm_data) if vlm_data else "null"
    snapshot_json = json.dumps(vlm_snapshot) if vlm_snapshot else "null"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Memorization Pipeline Visualization</title>
    <script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <style>
        :root {{
            --bg-primary: #0f0f1a;
            --bg-secondary: #1a1a2e;
            --bg-card: #16213e;
            --accent: #7f5af0;
            --accent-hover: #9d7afa;
            --text-primary: #fffffe;
            --text-secondary: #94a1b2;
            --success: #2cb67d;
            --warning: #f9c74f;
            --error: #e63946;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, var(--bg-primary) 0%, var(--bg-secondary) 100%);
            color: var(--text-primary);
            min-height: 100vh;
            padding: 2rem;
        }}
        .container {{ max-width: 1400px; margin: 0 auto; }}
        header {{ text-align: center; margin-bottom: 3rem; }}
        h1 {{ font-size: 2.5rem; background: linear-gradient(135deg, var(--accent) 0%, #2cb67d 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 0.5rem; }}
        .subtitle {{ color: var(--text-secondary); font-size: 1.1rem; }}
        .stats-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1rem; margin-bottom: 2rem; }}
        .stat-card {{ background: var(--bg-card); border-radius: 12px; padding: 1.5rem; text-align: center; border: 1px solid rgba(127, 90, 240, 0.2); transition: transform 0.2s, box-shadow 0.2s; }}
        .stat-card:hover {{ transform: translateY(-4px); box-shadow: 0 8px 30px rgba(127, 90, 240, 0.3); }}
        .stat-value {{ font-size: 2.5rem; font-weight: 700; color: var(--accent); }}
        .stat-label {{ color: var(--text-secondary); font-size: 0.9rem; text-transform: uppercase; letter-spacing: 0.05em; margin-top: 0.5rem; }}
        .section {{ background: var(--bg-card); border-radius: 16px; padding: 2rem; margin-bottom: 2rem; border: 1px solid rgba(127, 90, 240, 0.1); }}
        .section-title {{ font-size: 1.5rem; margin-bottom: 1.5rem; display: flex; align-items: center; gap: 0.75rem; }}
        .section-title::before {{ content: ''; width: 4px; height: 24px; background: var(--accent); border-radius: 2px; }}
        #graph-container {{ height: 600px; background: rgba(0, 0, 0, 0.3); border-radius: 12px; border: 1px solid rgba(127, 90, 240, 0.2); }}
        .legend {{ display: flex; flex-wrap: wrap; gap: 1rem; margin-top: 1rem; }}
        .legend-item {{ display: flex; align-items: center; gap: 0.5rem; padding: 0.5rem 1rem; background: rgba(0, 0, 0, 0.3); border-radius: 8px; font-size: 0.9rem; }}
        .legend-dot {{ width: 12px; height: 12px; border-radius: 50%; }}
        .filters {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin-top: 1rem; }}
        .filter-chip {{ background: rgba(0,0,0,0.25); border: 1px solid rgba(127,90,240,0.3); border-radius: 10px; padding: 0.35rem 0.75rem; color: var(--text-secondary); font-size: 0.9rem; display: flex; align-items: center; gap: 0.35rem; }}
        .timeline {{ display: flex; flex-direction: column; gap: 1rem; max-height: 400px; overflow-y: auto; padding-right: 1rem; }}
        .timeline-item {{ display: flex; gap: 1rem; padding: 1rem; background: rgba(0, 0, 0, 0.2); border-radius: 8px; border-left: 3px solid var(--accent); }}
        .timeline-time {{ color: var(--accent); font-weight: 600; min-width: 80px; }}
        .timeline-content {{ flex: 1; }}
        .json-viewer {{ background: rgba(0, 0, 0, 0.4); border-radius: 8px; padding: 1rem; overflow-x: auto; max-height: 400px; overflow-y: auto; }}
        .json-viewer pre {{ font-family: 'Fira Code', monospace; font-size: 0.85rem; color: var(--text-secondary); white-space: pre-wrap; word-break: break-all; }}
        .side-panel {{ margin-top: 1rem; background: var(--bg-card); border: 1px solid rgba(127, 90, 240, 0.2); border-radius: 12px; padding: 1rem; }}
        .side-panel h3 {{ margin-bottom: 0.5rem; }}
        .side-panel pre {{ background: rgba(0,0,0,0.35); padding: 0.75rem; border-radius: 8px; max-height: 280px; overflow: auto; font-size: 0.85rem; }}
        .tab-container {{ display: flex; gap: 0.5rem; margin-bottom: 1rem; }}
        .tab {{ padding: 0.75rem 1.5rem; background: rgba(0, 0, 0, 0.3); border: none; border-radius: 8px; color: var(--text-secondary); cursor: pointer; transition: all 0.2s; }}
        .tab:hover {{ background: rgba(127, 90, 240, 0.2); }}
        .tab.active {{ background: var(--accent); color: white; }}
        .tab-content {{ display: none; }}
        .tab-content.active {{ display: block; }}
        footer {{ text-align: center; color: var(--text-secondary); margin-top: 3rem; font-size: 0.9rem; }}
        .snapshot-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; }}
        .snapshot-card {{ background: rgba(0,0,0,0.25); border: 1px solid rgba(127,90,240,0.2); border-radius: 12px; padding: 1rem; }}
        .thumbs {{ display: flex; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.5rem; }}
        .thumbs img {{ width: 80px; height: 80px; object-fit: cover; border-radius: 8px; border: 1px solid rgba(255,255,255,0.1); }}
        .kv {{ color: var(--text-secondary); font-size: 0.95rem; margin-top: 0.25rem; }}
        .list {{ margin: 0.35rem 0 0 0; padding-left: 1rem; color: var(--text-secondary); }}
        .list li {{ margin: 0.2rem 0; }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>🧠 Memorization Pipeline</h1>
            <p class="subtitle">Graph Building Visualization • Generated {generated_ts}</p>
        </header>
        
        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-value">{stats["segments"]}</div>
                <div class="stat-label">Segments</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats["entities"]}</div>
                <div class="stat-label">Entities</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats["events"]}</div>
                <div class="stat-label">Events</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats["evidences"]}</div>
                <div class="stat-label">Evidences</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats["edges"]}</div>
                <div class="stat-label">Edges</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{stats["time_slices"]}</div>
                <div class="stat-label">Time Slices</div>
            </div>
        </div>
        
        <div class="section">
            <h2 class="section-title">VLM I/O Snapshot</h2>
            <div class="snapshot-grid">
                <div class="snapshot-card" id="vlm-input-card">
                    <h3>Inputs</h3>
                    <div class="kv" id="vlm-frame-count"></div>
                    <div class="kv" id="vlm-prompts-label">Prompts:</div>
                    <ul class="list" id="vlm-prompts"></ul>
                    <div class="thumbs" id="vlm-frames"></div>
                </div>
                <div class="snapshot-card" id="vlm-output-card">
                    <h3>Outputs</h3>
                    <ul class="list" id="vlm-outputs"></ul>
                    <div class="kv">Equivalence / ReID pairs:</div>
                    <ul class="list" id="vlm-equivalences"></ul>
                </div>
                <div class="snapshot-card" id="vlm-reid-card">
                    <h3>ReID Explanation</h3>
                    <ul class="list" id="vlm-reid-explain">
                        <li>输入：采样帧/人脸裁剪 + ASR 文本/标签。</li>
                        <li>模型：VLM 融合视觉与文本，输出语义描述与等价线索。</li>
                        <li>作用：等价对 (face_x ↔ entity/voice) 帮助合并多模态观测，实现跨镜/跨模态 ReID。</li>
                    </ul>
                </div>
            </div>
        </div>

        <div class="section">
            <h2 class="section-title">Graph Structure</h2>
            <div id="graph-container"></div>
            <div class="legend">
                <div class="legend-item"><div class="legend-dot" style="background: #7f5af0;"></div>Segment</div>
                <div class="legend-item"><div class="legend-dot" style="background: #2cb67d;"></div>Entity</div>
                <div class="legend-item"><div class="legend-dot" style="background: #f9c74f;"></div>Event</div>
                <div class="legend-item"><div class="legend-dot" style="background: #e63946;"></div>Place</div>
                <div class="legend-item"><div class="legend-dot" style="background: #4cc9f0;"></div>Evidence</div>
            </div>
            <div class="filters">
                <label class="filter-chip"><input type="checkbox" id="filter-seg" checked> Segments</label>
                <label class="filter-chip"><input type="checkbox" id="filter-entity" checked> Entities</label>
                <label class="filter-chip"><input type="checkbox" id="filter-event" checked> Events</label>
                <label class="filter-chip"><input type="checkbox" id="filter-evidence" checked> Evidences</label>
                <label class="filter-chip"><input type="checkbox" id="filter-place" checked> Places</label>
            </div>
        </div>
        
        <div class="section">
            <h2 class="section-title">Data Explorer</h2>
            <div class="tab-container">
                <button class="tab active" onclick="showTab('segments')">Segments</button>
                <button class="tab" onclick="showTab('edges')">Edges</button>
                <button class="tab" onclick="showTab('vlm')">VLM Interaction</button>
                <button class="tab" onclick="showTab('raw')">Raw Graph</button>
            </div>
            <div id="segments" class="tab-content active">
                <div class="timeline" id="segments-timeline"></div>
            </div>
            <div id="edges" class="tab-content">
                <div class="json-viewer"><pre id="edges-json"></pre></div>
            </div>
            <div id="vlm" class="tab-content">
                <div class="json-viewer"><pre id="vlm-json"></pre></div>
            </div>
            <div id="raw" class="tab-content">
                <div class="json-viewer"><pre id="raw-json"></pre></div>
            </div>
            <div class="side-panel">
                <h3>Selection Detail</h3>
                <pre id="detail-json">Click a node or edge to inspect details.</pre>
            </div>
        </div>
        
        <footer>
            <p>Memorization Agent Pipeline • MOYAN_AGENT_INFRA</p>
        </footer>
    </div>
    
    <script>
        const graphData = {graph_json};
        const vlmData = {vlm_json};
        const vlmSnapshot = {snapshot_json};
        const fmt = (v) => (v === null || v === undefined) ? '' : Number(v).toFixed(1);
        
        if (graphData) {{
            const nodes = new vis.DataSet();
            const edges = new vis.DataSet();
            const seenNodeIds = new Set();
            function addNodeIfNew(nodeData) {{
                if (!seenNodeIds.has(nodeData.id)) {{
                    seenNodeIds.add(nodeData.id);
                    nodes.add(nodeData);
                }}
            }}
            (graphData.segments || []).forEach((s, i) => {{
                addNodeIfNew({{
                    id: s.id,
                    label: `Seg ${{i}}\\n${{fmt(s.t_media_start)}}s`,
                    color: '#7f5af0',
                    shape: 'box',
                    title: `Start: ${{s.t_media_start}}s\\nEnd: ${{s.t_media_end}}s`,
                    node_type: 'segment'
                }});
            }});
            (graphData.entities || []).forEach(e => {{
                addNodeIfNew({{
                    id: e.id,
                    label: e.name || e.id,
                    color: '#2cb67d',
                    shape: 'ellipse',
                    title: JSON.stringify(e, null, 2),
                    face_image: e.face_image,
                    node_type: 'entity'
                }});
            }});
            (graphData.events || []).forEach(e => {{
                addNodeIfNew({{
                    id: e.id,
                    label: e.event_type || 'Event',
                    color: '#f9c74f',
                    shape: 'diamond',
                    title: e.summary || JSON.stringify(e, null, 2),
                    node_type: 'event'
                }});
            }});
            (graphData.evidences || []).forEach(e => {{
                let titleHtml = `Algorithm: ${{e.algorithm}}\\nConfidence: ${{e.confidence}}`;
                if (e.text) titleHtml += `\\nText: ${{e.text}}`;
                addNodeIfNew({{
                    id: e.id,
                    label: e.subtype || 'Evidence',
                    color: '#4cc9f0',
                    shape: 'triangle',
                    title: titleHtml,
                    face_image: e.face_image || e.extras?.face_base64,
                    node_type: 'evidence'
                }});
            }});
            (graphData.places || []).forEach(p => {{
                addNodeIfNew({{
                    id: p.id,
                    label: p.name || p.id || 'Place',
                    color: '#e63946',
                    shape: 'hexagon',
                    title: JSON.stringify(p, null, 2),
                    node_type: 'place'
                }});
            }});
            (graphData.edges || []).forEach((e, i) => {{
                edges.add({{
                    id: i,
                    from: e.src_id,
                    to: e.dst_id,
                    label: e.rel_type,
                    arrows: 'to',
                    color: {{ color: '#94a1b2', opacity: 0.6 }},
                    font: {{ size: 10, color: '#94a1b2' }}
                }});
            }});
            const nodeCount = nodes.length;
            const edgeCount = edges.length;
            console.log("Graph loaded:", nodeCount, "nodes,", edgeCount, "edges");
            if (nodeCount === 0) {{
                document.getElementById('graph-container').innerText = 'No graph data found.';
            }}
            const network = new vis.Network(
                document.getElementById('graph-container'),
                {{ nodes, edges }},
                {{
                    physics: {{ stabilization: {{ iterations: 100 }}, barnesHut: {{ gravitationalConstant: -2000, springLength: 150 }} }},
                    nodes: {{ font: {{ color: '#fffffe' }} }},
                    interaction: {{ hover: true, tooltipDelay: 100 }}
                }}
            );
            function applyFilters() {{
                const showSeg = document.getElementById('filter-seg').checked;
                const showEnt = document.getElementById('filter-entity').checked;
                const showEvt = document.getElementById('filter-event').checked;
                const showEvd = document.getElementById('filter-evidence').checked;
                const showPla = document.getElementById('filter-place').checked;
                const hiddenNodes = new Set();
                nodes.get().forEach(n => {{
                    const t = n.node_type;
                    const keep = (t === 'segment' && showSeg) ||
                                 (t === 'entity' && showEnt) ||
                                 (t === 'event' && showEvt) ||
                                 (t === 'evidence' && showEvd) ||
                                 (t === 'place' && showPla) ||
                                 (!t);
                    if (!keep) hiddenNodes.add(n.id); else hiddenNodes.delete(n.id);
                    nodes.update({{ id: n.id, hidden: !keep }});
                }});
                edges.get().forEach(e => {{
                    const hide = hiddenNodes.has(e.from) || hiddenNodes.has(e.to);
                    edges.update({{ id: e.id, hidden: hide }});
                }});
            }}
            ['filter-seg','filter-entity','filter-event','filter-evidence','filter-place'].forEach(id => {{
                const el = document.getElementById(id);
                if (el) el.addEventListener('change', applyFilters);
            }});
            applyFilters();
            function updateDetail(obj, kind) {{
                const pre = document.getElementById('detail-json');
                try {{
                    pre.textContent = kind.toUpperCase() + ":\\n" + JSON.stringify(obj, null, 2);
                }} catch (e) {{
                    pre.textContent = kind.toUpperCase() + ":\\n" + String(obj);
                }}
            }}
            network.on("click", function (params) {{
                if (params.nodes.length > 0) {{
                    const nodeId = params.nodes[0];
                    const node = nodes.get(nodeId);
                    updateDetail(node, "node");
                    if (node.face_image) {{
                        let overlay = document.getElementById('face-overlay');
                        if (!overlay) {{
                            overlay = document.createElement('div');
                            overlay.id = 'face-overlay';
                            overlay.style.cssText = 'position:fixed; top:50%; left:50%; transform:translate(-50%, -50%); background:white; padding:10px; border-radius:8px; box-shadow:0 0 20px rgba(0,0,0,0.5); z-index:1000; text-align:center;';
                            document.body.appendChild(overlay);
                            document.addEventListener('click', (e) => {{
                                if (e.target !== overlay && !overlay.contains(e.target) && e.target.tagName !== 'CANVAS') {{
                                    overlay.style.display = 'none';
                                }}
                            }});
                        }}
                        overlay.innerHTML = `
                            <h3 style="margin:0 0 10px 0; color:black;">Face Crop</h3>
                            <img src="data:image/jpeg;base64,${{node.face_image}}" style="max-width:300px; max-height:300px; display:block;">
                            <p style="margin:5px 0 0 0; color:#666; font-size:12px;">${{node.label}}</p>
                        `;
                        overlay.style.display = 'block';
                    }}
                }}
                if (params.edges.length > 0) {{
                    const edgeId = params.edges[0];
                    const edge = edges.get(edgeId);
                    updateDetail(edge, "edge");
                }}
            }});
            const timeline = document.getElementById('segments-timeline');
            (graphData.segments || []).forEach((s, i) => {{
                timeline.innerHTML += `
                    <div class="timeline-item">
                        <div class="timeline-time">${{fmt(s.t_media_start)}}s</div>
                        <div class="timeline-content">
                            <strong>Segment ${{i}}</strong><br>
                            Duration: ${{fmt((s.t_media_end || 0) - (s.t_media_start || 0))}}s
                        </div>
                    </div>
                `;
            }});
            document.getElementById('edges-json').textContent = JSON.stringify(graphData.edges || [], null, 2);
            document.getElementById('raw-json').textContent = JSON.stringify(graphData, null, 2);
        }}
        if (vlmData) {{
            document.getElementById('vlm-json').textContent = JSON.stringify(vlmData, null, 2);
        }} else {{
            document.getElementById('vlm-json').textContent = 'No VLM interaction data available';
        }}
        function renderVlmSnapshot() {{
            const snap = vlmSnapshot || {{}};
            const frameCount = (snap.frame_count || 0) || ((snap.frame_images || []).length || 0);
            document.getElementById('vlm-frame-count').textContent = `Frames sent: ${{
                frameCount > 0 ? frameCount : 'N/A'
            }}`;
            const promptsEl = document.getElementById('vlm-prompts');
            promptsEl.innerHTML = '';
            (snap.prompts || []).slice(0, 6).forEach(p => {{
                const li = document.createElement('li');
                li.textContent = p;
                promptsEl.appendChild(li);
            }});
            if ((snap.prompts || []).length === 0) {{
                const li = document.createElement('li');
                li.textContent = 'No prompts captured.';
                promptsEl.appendChild(li);
            }}
            const framesEl = document.getElementById('vlm-frames');
            framesEl.innerHTML = '';
            (snap.frame_images || []).slice(0, 6).forEach(b64 => {{
                const img = document.createElement('img');
                img.src = b64.startsWith('data:') ? b64 : `data:image/jpeg;base64,${{b64}}`;
                framesEl.appendChild(img);
            }});
            if ((snap.frame_images || []).length === 0) {{
                const span = document.createElement('span');
                span.style.color = '#94a1b2';
                span.textContent = 'No frame thumbnails available.';
                framesEl.appendChild(span);
            }}
            const outputsEl = document.getElementById('vlm-outputs');
            outputsEl.innerHTML = '';
            (snap.outputs || []).slice(0, 8).forEach(o => {{
                const li = document.createElement('li');
                li.textContent = o;
                outputsEl.appendChild(li);
            }});
            if ((snap.outputs || []).length === 0) {{
                const li = document.createElement('li');
                li.textContent = 'No outputs captured.';
                outputsEl.appendChild(li);
            }}
            const eqEl = document.getElementById('vlm-equivalences');
            eqEl.innerHTML = '';
            (snap.equivalences || []).slice(0, 6).forEach(pair => {{
                const li = document.createElement('li');
                li.textContent = Array.isArray(pair) ? pair.join('  ↔  ') : String(pair);
                eqEl.appendChild(li);
            }});
            if ((snap.equivalences || []).length === 0) {{
                const li = document.createElement('li');
                li.textContent = 'No equivalence pairs captured.';
                eqEl.appendChild(li);
            }}
        }}
        renderVlmSnapshot();
        function showTab(tabId) {{
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            document.querySelector(`[onclick="showTab('${{tabId}}')"]`).classList.add('active');
            document.getElementById(tabId).classList.add('active');
        }}
    </script>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Memorization Agent graph visualization HTML.")
    parser.add_argument("--config", type=str, default=None, help="Path to viz_config.json (overrides defaults).")
    parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Comma-separated directories containing graph JSON artifacts (searched recursively).",
    )
    parser.add_argument(
        "--graph",
        type=str,
        default=None,
        help="Direct path to a graph JSON file; if set, skips directory search.",
    )
    parser.add_argument("--output-dir", type=str, default=None, help="Directory to write the HTML output.")
    parser.add_argument("--graph-pattern", type=str, default=None, help="Glob pattern for graph JSON files.")
    parser.add_argument("--vlm-pattern", type=str, default=None, help="Glob pattern for VLM interaction JSON files.")
    parser.add_argument("--output", type=str, default=None, help="Output HTML filename.")
    return parser.parse_args()


def _parse_dirs(val: Optional[str], fallback: List[Path]) -> List[Path]:
    if not val:
        return fallback
    parts = [p.strip() for p in val.split(",") if p.strip()]
    if not parts:
        return fallback
    return [Path(p).expanduser().resolve() for p in parts]


def resolve_config(args: argparse.Namespace) -> VizConfig:
    cfg_from_file: Dict[str, Any] = {}
    cfg_path = Path(args.config) if args.config else DEFAULT_CONFIG_FILE
    if cfg_path.exists():
        loaded = load_json_file(cfg_path)
        if isinstance(loaded, dict):
            cfg_from_file = loaded

    def _pick(key: str, default: Any) -> Any:
        val = getattr(args, key, None)
        if val:
            return val
        if key in cfg_from_file and cfg_from_file[key]:
            return cfg_from_file[key]
        return default

    data_dirs = _parse_dirs(_pick("data_dir", None), DEFAULT_DATA_DIRS)
    output_dir = Path(_pick("output_dir", str(DEFAULT_OUTPUT_DIR))).expanduser().resolve()
    graph_pattern = str(_pick("graph_pattern", "graph_upsert_*.json"))
    vlm_pattern = str(_pick("vlm_pattern", "interaction_single_*.json"))
    output = str(_pick("output", "pipeline_viz.html"))

    return VizConfig(
        data_dirs=data_dirs,
        output_dir=output_dir,
        graph_pattern=graph_pattern,
        vlm_pattern=vlm_pattern,
        output=output,
    )


def main() -> None:
    args = parse_args()
    cfg = resolve_config(args)

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    # If user provides --graph, load it directly (absolute or repo-relative) to avoid rglob issues.
    if args.graph:
        direct_path = Path(args.graph)
        if not direct_path.is_absolute():
            direct_path = REPO_ROOT / direct_path
        print(f"[INFO] Loading graph (direct): {direct_path}")
        graph_data = load_json_file(direct_path)
    else:
        graph_data = load_latest_json(cfg.data_dirs, cfg.graph_pattern)
    vlm_data = load_latest_json(cfg.data_dirs, cfg.vlm_pattern)
    vlm_snapshot = build_vlm_snapshot(vlm_data, graph_data)
    enrich_face_images(graph_data)
    stats = build_stats(graph_data)

    html = generate_html(graph_data, vlm_data, stats, vlm_snapshot)
    output_path = Path(cfg.output)
    if output_path.is_absolute():
        pass
    else:
        # If user supplied a subpath (e.g., docs/visualizations/foo.html), treat it as repo-relative
        if output_path.parent != Path("."):
            output_path = REPO_ROOT / output_path
        else:
            output_path = cfg.output_dir / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")

    print(f"\n✅ Visualization generated: {output_path}")
    print("   Open in browser to view the graph building process")


if __name__ == "__main__":
    main()

