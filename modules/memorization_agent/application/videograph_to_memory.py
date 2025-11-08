from __future__ import annotations

"""
VideoGraph → Memory mapping interface.

Responsibilities:
- Map VideoGraph nodes/edges to MemoryEntry/Edge
- Enrich with three-key scoping fields (user_id[], memory_domain, run_id)
- Apply governance overrides (ttl/importance) when writing
"""

from typing import Dict, Any, List, Tuple, Optional, Callable
import struct


from modules.memory import MemoryEntry, Edge
from modules.memorization_agent.application.runtime_config import get_cooccurs
from modules.memorization_agent.application.metrics import inc
from modules.memorization_agent.application.vg_access import iter_nodes, iter_edges
from modules.memory.application.config import load_memory_config
from modules.memory.application.embedding_adapter import (
    build_embedding_from_settings,
    build_image_embedding_from_settings,
    build_audio_embedding_from_settings,
)


class VideoGraphMapper:
    def __init__(self) -> None:
        """Mapper from VideoGraph (ops.videograph) to MemoryEntry/Edge.

        Mapping规则（简化版，后续可扩展）：
        - 节点映射：
          - text(episodic/semantic) → MemoryEntry(kind=同名, modality='text')
          - img → MemoryEntry(kind='semantic', modality='image')
          - voice → MemoryEntry(kind='semantic', modality='audio')
        - 边映射：
          - text → img → rel='appears_in'
          - text → voice → rel='said_by'
          - episodic 序列（同 clip_id 的相邻事件）→ rel='temporal_next'
        - 三键：在 defaults 中传入 {user_id: list[str], memory_domain: str, run_id: str}
        """
        # Lazy embedders constructed from memory.config.yaml
        self._text_embed: Optional[Callable[[str], List[float]]] = None
        self._img_embed: Optional[Callable[[str], List[float]]] = None
        self._audio_embed: Optional[Callable[[str], List[float]]] = None

    def _apply_three_keys(self, md: Dict[str, Any], defaults: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        md2 = dict(md)
        if defaults:
            if defaults.get("user_id") is not None:
                uid = defaults.get("user_id")
                md2["user_id"] = list(uid) if isinstance(uid, list) else [str(uid)]
            if defaults.get("memory_domain") is not None:
                md2["memory_domain"] = str(defaults.get("memory_domain"))
            if defaults.get("run_id") is not None:
                md2["run_id"] = str(defaults.get("run_id"))
            if defaults.get("memory_scope") is not None:
                md2["memory_scope"] = str(defaults.get("memory_scope"))
        return md2

    def map(self, videograph: Any, *, defaults: Dict[str, Any] | None = None) -> Tuple[List[MemoryEntry], List[Edge]]:
        entries: List[MemoryEntry] = []
        edges: List[Edge] = []

        # 1) 节点映射
        node_id_to_entry_id: Dict[int, str] = {}
        node_id_to_type: Dict[int, str] = {}
        node_id_to_clip: Dict[int, Any] = {}
        # 收集位置实体（room/scene）与设备实体（device），生成结构化节点，避免重复
        location_to_entry_id: Dict[str, str] = {}
        device_to_entry_id: Dict[str, str] = {}

        def _to_float_list(x: Any) -> List[float]:
            """Best-effort convert various embedding forms to List[float].

            Supported inputs:
            - list/tuple of numbers → list[float]
            - bytes/bytearray (packed float32 little-endian) → list[float]
            - numpy array → list[float]（若环境可用）
            Fallback: return empty list.
            """
            try:
                # numpy array
                try:
                    import numpy as _np  # type: ignore

                    if isinstance(x, _np.ndarray):
                        return [float(v) for v in x.astype("float32").ravel().tolist()]
                except Exception:
                    pass

                # list/tuple → flatten one level if nested single vector
                if isinstance(x, (list, tuple)):
                    if len(x) > 0 and isinstance(x[0], (list, tuple)):
                        # take the first vector if nested
                        x = x[0]
                    return [float(v) for v in x]  # type: ignore[arg-type]

                # bytes/bytearray → assume little-endian float32
                if isinstance(x, (bytes, bytearray)):
                    b = bytes(x)
                    if len(b) % 4 == 0 and len(b) > 0:
                        cnt = len(b) // 4
                        try:
                            return list(struct.unpack(f"<{cnt}f", b))
                        except Exception:
                            # fallback try big-endian
                            return list(struct.unpack(f">{cnt}f", b))
                    return []
            except Exception:
                return []
            return []

        # prepare embedders lazily using memory.config.yaml
        if any(x is None for x in (self._text_embed, self._img_embed, self._audio_embed)):
            try:
                cfg = load_memory_config()
            except Exception:
                cfg = {}
            emb_root = (
                cfg.get("memory", {})
                .get("vector_store", {})
                .get("embedding", {})
                or {}
            )
            if self._text_embed is None:
                try:
                    self._text_embed = build_embedding_from_settings(emb_root)
                except Exception:
                    self._text_embed = build_embedding_from_settings({})
            if self._img_embed is None:
                try:
                    self._img_embed = build_image_embedding_from_settings(emb_root.get("image") or {})
                except Exception:
                    self._img_embed = build_image_embedding_from_settings({})
            if self._audio_embed is None:
                try:
                    self._audio_embed = build_audio_embedding_from_settings(emb_root.get("audio") or {})
                except Exception:
                    self._audio_embed = build_audio_embedding_from_settings({})

        for nid, node in iter_nodes(videograph):
            ntype = getattr(node, "type", None)
            md = dict(getattr(node, "metadata", {}) or {})
            contents = list(md.get("contents") or [])
            ts = md.get("timestamp")
            # do not fallback to timestamp here; missing clip_id should remain None
            clip_id = md.get("clip_id")
            # Preserve rich metadata from VG node and then apply three-key scoping.
            # Keep commonly used fields to avoid losing source/score/time-range semantics.
            mmd = {}
            try:
                _preserve_keys = (
                    "timestamp",
                    "clip_id",
                    "source",
                    "score",
                    "start",
                    "end",
                    "frame_id",
                    "time_source",
                    "room",
                    "scene",
                    "device",
                    "speaker_id",
                )
                for k in _preserve_keys:
                    v = md.get(k)
                    if v is not None:
                        mmd[k] = v
            except Exception:
                # fallback minimal
                if ts is not None:
                    mmd["timestamp"] = ts
                if clip_id is not None:
                    mmd["clip_id"] = clip_id
            node_id_to_clip[int(nid)] = clip_id

            if ntype in ("episodic", "semantic"):
                kind = ntype
                modality = "text"
                # default source for episodic text when not provided
                try:
                    if ntype == "episodic" and ("source" not in mmd or not str(mmd.get("source") or "").strip()):
                        mmd["source"] = "episodic"
                except Exception:
                    pass
            elif ntype == "img":
                kind = "semantic"
                modality = "image"
            elif ntype == "voice":
                kind = "semantic"
                modality = "audio"
                # voice 节点通常 contents 是 ASR 文本集合
            else:
                # 未知类型，跳过
                continue

            me = MemoryEntry(
                kind=kind,
                modality=modality,
                contents=list(contents) if contents else [],
                metadata=self._apply_three_keys(mmd, defaults),
            )
            # 关键修复：为 VG 对应的 MemoryEntry 在创建时就分配稳定临时 ID，
            # 使用 VG 节点 id 作为后缀，避免后续边映射阶段出现空/重复 id 导致所有边折叠
            if not me.id:
                me.id = f"tmp-vg-{int(nid)}"
            # P2: Inject character_id if vg.character_mappings includes this node's tag
            try:
                char_map = getattr(videograph, "character_mappings", None) or {}
                if isinstance(char_map, dict) and ntype in ("img", "voice"):
                    tag = f"face_{nid}" if ntype == "img" else f"voice_{nid}"
                    for ch, tags in char_map.items():
                        try:
                            if tag in (tags or []):
                                md2 = dict(me.metadata)
                                md2["character_id"] = str(ch)
                                me.metadata = md2
                                break
                        except Exception:
                            continue
            except Exception:
                pass
            # Attach vectors
            try:
                if modality == "image":
                    # Face identity vector (from node.embeddings)
                    face_vec: List[float] = []
                    embs = getattr(node, "embeddings", None)
                    if embs:
                        face_vec = _to_float_list(embs)
                        if not face_vec and isinstance(embs, (list, tuple)) and len(embs) > 0:
                            face_vec = _to_float_list(embs[0])
                    if face_vec:
                        me.vectors = me.vectors or {}
                        me.vectors["face"] = face_vec
                    # CLIP-aligned image vector for cross-modal search (from first non-empty content)
                    content0 = None
                    for c in contents:
                        try:
                            s = str(c).strip()
                            if s:
                                content0 = s
                                break
                        except Exception:
                            continue
                    if content0:
                        try:
                            ci_vec = (self._img_embed or (lambda t: []))(content0)
                            if isinstance(ci_vec, list) and ci_vec:
                                me.vectors = me.vectors or {}
                                me.vectors["clip_image"] = [float(v) for v in ci_vec]
                        except Exception:
                            pass
                elif modality == "audio":
                    # Prefer node.embeddings; else embed ASR text contents via audio embedder
                    embs = getattr(node, "embeddings", None)
                    vec: List[float] = []
                    if embs:
                        vec = _to_float_list(embs)
                        if not vec and isinstance(embs, (list, tuple)) and len(embs) > 0:
                            vec = _to_float_list(embs[0])
                    if not vec and contents:
                        txt0 = None
                        for c in contents:
                            try:
                                s = str(c).strip()
                                if s:
                                    txt0 = s
                                    break
                            except Exception:
                                continue
                        if txt0:
                            try:
                                avec = (self._audio_embed or (lambda t: []))(txt0)
                                if isinstance(avec, list) and avec:
                                    vec = [float(v) for v in avec]
                            except Exception:
                                vec = []
                    if vec:
                        me.vectors = {"audio": vec}
                elif modality == "text":
                    # Prefer existing embedded text vector if present on node.embeddings; else embed from contents
                    embs = getattr(node, "embeddings", None)
                    used_existing = False
                    if isinstance(embs, dict):
                        existing_vec = embs.get("text")
                        if isinstance(existing_vec, list) and existing_vec:
                            me.vectors = {"text": existing_vec if not isinstance(existing_vec[0], list) else existing_vec[0]}
                            used_existing = True
                    if not used_existing and contents:
                        txt = None
                        for c in contents:
                            try:
                                s = str(c).strip()
                                if s:
                                    txt = s
                                    break
                            except Exception:
                                continue
                        if txt:
                            try:
                                tvec = (self._text_embed or (lambda t: []))(txt)
                                if isinstance(tvec, list) and tvec:
                                    me.vectors = {"text": [float(v) for v in tvec]}
                            except Exception:
                                pass
            except Exception:
                pass
            entries.append(me)
            node_id_to_entry_id[int(nid)] = me.id or ""
            node_id_to_type[int(nid)] = ntype or ""

            # 位置实体采集（room/scene）
            for key in ("room", "scene"):
                val = md.get(key)
                if val is None:
                    continue
                loc_key = f"{key}:{val}"
                if loc_key not in location_to_entry_id:
                    # assign a temporary id to ensure downstream edges can reference it immediately
                    le = MemoryEntry(
                        kind="semantic",
                        modality="structured",
                        contents=[str(val)],
                        metadata=self._apply_three_keys({"entity_type": key}, defaults),
                    )
                    if not le.id:
                        le.id = f"loc-{len(entries)}"
                    entries.append(le)
                    location_to_entry_id[loc_key] = le.id or ""

            # 设备实体采集（device）
            dev = md.get("device")
            if dev is not None:
                dkey = f"device:{dev}"
                if dkey not in device_to_entry_id:
                    de = MemoryEntry(
                        kind="semantic",
                        modality="structured",
                        contents=[str(dev)],
                        metadata=self._apply_three_keys({"entity_type": "device"}, defaults),
                    )
                    if not de.id:
                        de.id = f"dev-{len(entries)}"
                    entries.append(de)
                    device_to_entry_id[dkey] = de.id or ""

        # 为非 VG 衍生的结构条目（如 location/device/character）补全 id（VG 节点已在创建时赋了稳定临时 id）
        for idx, e in enumerate(entries):
            if not e.id:
                e.id = f"tmp-{idx}"

        # 2) 边映射（基于 node 类型推断关系）
        for (src, dst), w in iter_edges(videograph):
            s = getattr(videograph, "nodes", {}).get(src)
            d = getattr(videograph, "nodes", {}).get(dst)
            if not s or not d:
                continue
            s_t = getattr(s, "type", None)
            d_t = getattr(d, "type", None)
            rel = None
            if s_t in ("episodic", "semantic") and d_t == "img":
                rel = "appears_in"
            elif s_t in ("episodic", "semantic") and d_t == "voice":
                rel = "said_by"
            elif s_t == "semantic" and d_t == "episodic":
                rel = "describes"
            # 其他组合暂不处理
            if rel:
                edges.append(Edge(src_id=node_id_to_entry_id.get(src, f"tmp-{src}"), dst_id=node_id_to_entry_id.get(dst, f"tmp-{dst}"), rel_type=rel, weight=float(w or 1.0)))

        # 3) temporal_next：依据 event_sequence_by_clip（主策略）+ timestamp降级（备用策略）
        seqs = getattr(videograph, "event_sequence_by_clip", {}) or {}

        # 主策略：基于 event_sequence_by_clip
        used_edge_keys = set()  # 避免重复边
        temporal_edge_count = 0

        for clip_id, seq in seqs.items():
            # seq 是按时间排序的事件节点 id
            for i in range(len(seq) - 1):
                a = int(seq[i])
                b = int(seq[i + 1])
                if a in node_id_to_entry_id and b in node_id_to_entry_id:
                    src_id = node_id_to_entry_id[a]
                    dst_id = node_id_to_entry_id[b]
                    edge_key = (src_id, dst_id, "temporal_next")
                    if edge_key not in used_edge_keys:
                        edges.append(
                            Edge(
                                src_id=src_id,
                                dst_id=dst_id,
                                rel_type="temporal_next",
                                weight=1.0,
                            )
                        )
                        used_edge_keys.add(edge_key)
                        temporal_edge_count += 1

        # 降级策略：如果没有 event_sequence_by_clip 或没有生成任何边，仅在“同 clip 内”按时间戳生成相邻 TEMPORAL_NEXT
        if temporal_edge_count == 0:
            # 分 clip 收集 episodic 节点（忽略无 clip 的节点，避免跨 clip 误联）
            episodic_by_clip: Dict[Any, List[tuple[int, float]]] = {}
            # 从 entries 中反查对应的 VG nid，并按 clip_ID 分组
            for entry in entries:
                if entry.kind != "episodic":
                    continue
                md = entry.metadata or {}
                clip = md.get("clip_id")
                ts = md.get("timestamp")
                if clip is None or ts is None:
                    continue
                # 通过 entry_id 找回 nid
                nid = None
                for k, v in node_id_to_entry_id.items():
                    if v == entry.id:
                        nid = k
                        break
                if nid is None:
                    continue
                try:
                    episodic_by_clip.setdefault(clip, []).append((int(nid), float(ts)))
                except Exception:
                    continue

            # 按 clip 内时间排序，相邻生成 TEMPORAL_NEXT 边（主降级）
            for clip, seq in episodic_by_clip.items():
                if len(seq) < 2:
                    continue
                seq.sort(key=lambda x: x[1])
                for i in range(len(seq) - 1):
                    a_id = seq[i][0]
                    b_id = seq[i + 1][0]
                    if a_id in node_id_to_entry_id and b_id in node_id_to_entry_id:
                        src_id = node_id_to_entry_id[a_id]
                        dst_id = node_id_to_entry_id[b_id]
                        edge_key = (src_id, dst_id, "temporal_next")
                        if edge_key in used_edge_keys:
                            continue
                        edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                        used_edge_keys.add(edge_key)
                        temporal_edge_count += 1

            # 若仍未生成任何时序边，作为最后降级：按 clip 顺序使用每个 clip 的最早事件进行跨 clip 串联
            if temporal_edge_count == 0 and episodic_by_clip:
                try:
                    all_clips = []
                    for clip, seq in episodic_by_clip.items():
                        if not seq:
                            continue
                        seq.sort(key=lambda x: x[1])
                        all_clips.append((clip, seq[0]))  # 取每 clip 最早事件
                    # clip 排序：优先使用数值大小；若不可比，按 str 排序
                    def _clip_key(c):
                        try:
                            return (0, int(c))
                        except Exception:
                            return (1, str(c))
                    all_clips.sort(key=lambda x: _clip_key(x[0]))
                    for i in range(len(all_clips) - 1):
                        (clip_a, (nid_a, _tsa)) = all_clips[i]
                        (clip_b, (nid_b, _tsb)) = all_clips[i + 1]
                        if nid_a in node_id_to_entry_id and nid_b in node_id_to_entry_id:
                            src_id = node_id_to_entry_id[nid_a]
                            dst_id = node_id_to_entry_id[nid_b]
                            k1 = (src_id, dst_id, "temporal_next")
                            if k1 not in used_edge_keys:
                                edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                                used_edge_keys.add(k1)
                                temporal_edge_count += 1
                            # 同步添加 AFTER 语义边（方便下游统计）
                            k2 = (src_id, dst_id, "after")
                            if k2 not in used_edge_keys:
                                edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="after", weight=1.0))
                                used_edge_keys.add(k2)
                except Exception:
                    pass

        # 4) describes（clip 内 semantic→episodic）
        # 反向索引 clip -> nodes by type
        by_clip: Dict[Any, Dict[str, List[int]]] = {}
        for nid, clip in node_id_to_clip.items():
            # 对于缺失 clip 的节点，归入特殊分组 "__noclip__"，避免遗漏
            key = clip if clip is not None else "__noclip__"
            by_clip.setdefault(key, {"semantic": [], "episodic": [], "img": [], "voice": []})
            t = node_id_to_type.get(nid)
            if t in by_clip[key]:
                by_clip[key][t].append(nid)
        for clip, groups in by_clip.items():
            for s in groups.get("semantic", []):
                for e in groups.get("episodic", []):
                    edges.append(
                        Edge(
                            src_id=node_id_to_entry_id.get(s, f"tmp-{s}"),
                            dst_id=node_id_to_entry_id.get(e, f"tmp-{e}"),
                            rel_type="describes",
                            weight=1.0,
                        )
                    )

        # 5) located_in：若节点 metadata 带 room/scene，则建立到位置实体的边
        for nid, node in iter_nodes(videograph):
            md = dict(getattr(node, "metadata", {}) or {})
            for key in ("room", "scene"):
                val = md.get(key)
                if val is None:
                    continue
                loc_key = f"{key}:{val}"
                loc_eid = location_to_entry_id.get(loc_key)
                if not loc_eid:
                    continue
                src_eid = node_id_to_entry_id.get(int(nid))
                if not src_eid:
                    continue
                edges.append(Edge(src_id=src_eid, dst_id=loc_eid, rel_type="located_in", weight=1.0))

        # 6) executed：若 episodic 节点 metadata 带 device，则建立事件→设备 executed 边
        for nid, node in iter_nodes(videograph):
            ntype = getattr(node, "type", None)
            if ntype != "episodic":
                continue
            md = dict(getattr(node, "metadata", {}) or {})
            dev = md.get("device")
            if dev is None:
                continue
            dkey = f"device:{dev}"
            dev_eid = device_to_entry_id.get(dkey)
            if not dev_eid:
                continue
            src_eid = node_id_to_entry_id.get(int(nid))
            if not src_eid:
                continue
            edges.append(Edge(src_id=src_eid, dst_id=dev_eid, rel_type="executed", weight=1.0))

        # 7) co_occurs：同 clip_id 内的 episodic 文本节点之间互相 co_occurs
        # 7) co_occurs：同 clip_id 内的 episodic 文本节点之间互相 co_occurs（受限于窗口与实体重叠，可配置）
        # 读取可选 gating 配置（从 defaults 或全局配置中不可见，保持函数纯度：此处从节点 metadata 的 timestamp 计算窗口）
        # 优先使用 runtime_config（可热更新），其次回退 environment（保持兼容）
        cfg_co = get_cooccurs() or {}
        time_window = float(cfg_co.get("time_window_s", 3.0))
        entity_overlap_only = bool(cfg_co.get("entity_overlap_only", False))
        max_pairs_per_clip = int(cfg_co.get("max_pairs_per_clip", 20))
        try:
            from os import getenv as _getenv
            # env fallback only if keys explicitly set
            if str(_getenv("CO_OCCURS_TIME_WINDOW_S", "")).strip():
                time_window = float(_getenv("CO_OCCURS_TIME_WINDOW_S", str(time_window)))
            if str(_getenv("CO_OCCURS_ENTITY_OVERLAP_ONLY", "")).strip():
                entity_overlap_only = str(_getenv("CO_OCCURS_ENTITY_OVERLAP_ONLY", str(entity_overlap_only))).lower() == "true"
            if str(_getenv("CO_OCCURS_MAX_PAIRS", "")).strip():
                max_pairs_per_clip = int(_getenv("CO_OCCURS_MAX_PAIRS", str(max_pairs_per_clip)))
        except Exception:
            pass

        import re
        tag_re = re.compile(r"<(face|voice)_\d+>", re.IGNORECASE)

        def _entities_from_text(md: Dict[str, Any]) -> set:
            ents = set()
            texts = md.get("contents") or []
            if isinstance(texts, list):
                for t in texts:
                    for m in tag_re.findall(str(t)):
                        ents.add(m)
            return ents

        for clip, groups in by_clip.items():
            epis = groups.get("episodic", []) or []
            if len(epis) >= 2:
                pairs_added = 0
                # 排序按时间戳，近邻更优
                def _ts(nid: int) -> float:
                    try:
                        return float((getattr(videograph, "nodes", {}).get(nid).metadata or {}).get("timestamp") or 0.0)
                    except Exception:
                        return 0.0
                epis_sorted = sorted(epis, key=_ts)
                for i in range(len(epis_sorted)):
                    for j in range(i + 1, len(epis_sorted)):
                        a = epis_sorted[i]
                        b = epis_sorted[j]
                        ta = _ts(a)
                        tb = _ts(b)
                        if time_window > 0 and abs(tb - ta) > time_window:
                            continue
                        if entity_overlap_only:
                            mda = dict(getattr(getattr(videograph, "nodes", {}), "get", lambda x: None)(a).metadata or {}) if hasattr(getattr(videograph, "nodes", {}), "get") else {}
                            mdb = dict(getattr(getattr(videograph, "nodes", {}), "get", lambda x: None)(b).metadata or {}) if hasattr(getattr(videograph, "nodes", {}), "get") else {}
                            ea = _entities_from_text(mda)
                            eb = _entities_from_text(mdb)
                            if not (ea & eb):
                                continue
                        edges.append(Edge(src_id=node_id_to_entry_id.get(a, f"tmp-{a}"), dst_id=node_id_to_entry_id.get(b, f"tmp-{b}"), rel_type="co_occurs", weight=1.0))
                        pairs_added += 1
                        if pairs_added >= max_pairs_per_clip:
                            break
                    if pairs_added >= max_pairs_per_clip:
                        break
                try:
                    if pairs_added:
                        inc("mema_cooccurs_edges_total", pairs_added)
                except Exception:
                    pass

        # Save last mapping state for optional equivalence extraction
        self._last_node_id_to_entry = dict(node_id_to_entry_id)
        self._last_location_entries = dict(location_to_entry_id)
        self._last_device_entries = dict(device_to_entry_id)
        self._last_entries = entries
        return entries, edges

    @staticmethod
    def merge_in_batch(entries: List[MemoryEntry], edges: List[Edge]) -> Tuple[List[MemoryEntry], List[Edge]]:
        """简易冲突合并（批内去重）：

        - Entry 去重：按 (kind, modality, norm_text, memory_domain, run_id, user_id set) 作为键，仅保留首次出现；
          norm_text 为 contents[0]（若存在）小写去空白；image/audio/structured 暂按 (kind, modality, contents tuple, metadata) 粗略键。
        - Edge 去重：按 (src_id, dst_id, rel_type) 去重。
        - ID 映射：重复项的 id 指向首个保留项 id；并将 Edges 重写为指向保留 id。

        注：仅对同一批次进行去重，不访问后端存量；更复杂的跨批合并在服务层/LLM 决策处理。
        """
        # 1) entry 去重
        def key_for(e: MemoryEntry) -> tuple:
            md = e.metadata or {}
            uids = md.get("user_id")
            if isinstance(uids, list):
                ukey = tuple(sorted([str(x) for x in uids]))
            else:
                ukey = (str(uids),) if uids is not None else tuple()
            dom = md.get("memory_domain")
            run = md.get("run_id")
            src = (md.get("source") or "").strip().lower()
            # Specialize episodic: do NOT use contents (often empty by design),
            # use temporal anchors to avoid collapsing all segments into one.
            if e.modality == "text" and e.kind == "episodic":
                clip = md.get("clip_id")
                ts = md.get("timestamp")
                # fallback to start/end if timestamp missing
                if ts is None:
                    ts = md.get("start") if md.get("start") is not None else md.get("end")
                try:
                    ts_norm = float(ts) if ts is not None else None
                except Exception:
                    ts_norm = None
                # include source to prevent cross-source merging (though episodic source usually 'episodic')
                return (e.kind, e.modality, (clip, ts_norm), dom, run, ukey, src)
            if e.modality == "text" and e.contents:
                norm = str(e.contents[0]).strip().lower()
                return (e.kind, e.modality, norm, dom, run, ukey, src)
            # 对非文本：以 contents 散列 + 三键 近似判重；也加入 source 以隔离不同来源
            return (e.kind, e.modality, tuple(e.contents or []), dom, run, ukey, src)

        keep: Dict[tuple, MemoryEntry] = {}
        id_map: Dict[str, str] = {}
        for e in entries:
            k = key_for(e)
            if k not in keep:
                keep[k] = e
                if not e.id:
                    e.id = f"tmp-{len(keep)-1}"
                id_map[e.id] = e.id
            else:
                kept = keep[k]
                # 将当前 e 的 id 映射到 kept.id
                if e.id and kept.id:
                    id_map[e.id] = kept.id

        merged_entries = list(keep.values())

        # 2) edge 去重 + id 重写
        edge_key_set = set()
        merged_edges: List[Edge] = []
        for ed in edges:
            src = id_map.get(ed.src_id, ed.src_id)
            dst = id_map.get(ed.dst_id, ed.dst_id)
            k = (src, dst, ed.rel_type)
            if k in edge_key_set:
                continue
            edge_key_set.add(k)
            merged_edges.append(Edge(src_id=src, dst_id=dst, rel_type=ed.rel_type, weight=ed.weight))

        return merged_entries, merged_edges

    @staticmethod
    def _dedup_key(e: MemoryEntry) -> tuple:
        md = e.metadata or {}
        uids = md.get("user_id")
        if isinstance(uids, list):
            ukey = tuple(sorted([str(x) for x in uids]))
        else:
            ukey = (str(uids),) if uids is not None else tuple()
        dom = md.get("memory_domain")
        run = md.get("run_id")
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

    @classmethod
    def merge_with_existing(
        cls,
        entries: List[MemoryEntry],
        edges: List[Edge],
        existing_index: Dict[tuple, str],
    ) -> Tuple[List[MemoryEntry], List[Edge], Dict[str, str]]:
        """跨批去重/合并（与历史对齐）：

        - existing_index: 由上游提供的“已存在条目”键→id 索引（键规则同 _dedup_key）。
        - 行为：若新条目键命中历史，则丢弃新条目并将其 id 折叠到历史 id；边指向历史 id。
        - 返回：(new_entries, new_edges, id_fold_map)
        """
        id_fold: Dict[str, str] = {}
        kept: List[MemoryEntry] = []
        for e in entries:
            k = cls._dedup_key(e)
            hist_id = existing_index.get(k)
            if hist_id:
                if e.id:
                    id_fold[e.id] = hist_id
                continue  # skip new entry
            kept.append(e)

        new_edges: List[Edge] = []
        for ed in edges:
            src = id_fold.get(ed.src_id, ed.src_id)
            dst = id_fold.get(ed.dst_id, ed.dst_id)
            new_edges.append(Edge(src_id=src, dst_id=dst, rel_type=ed.rel_type, weight=ed.weight))

        return kept, new_edges, id_fold

    @classmethod
    def merge_with_existing_collect_updates(
        cls,
        entries: List[MemoryEntry],
        edges: List[Edge],
        existing_index: Dict[tuple, str],
    ) -> Tuple[List[MemoryEntry], List[Edge], Dict[str, str], Dict[str, Dict[str, Any]]]:
        """跨批去重/合并（与历史对齐），并收集元数据补写建议：

        - existing_index: 历史键→id（键规则同 _dedup_key）。
        - 行为：若新条目键命中历史，则丢弃新条目并将其 id 折叠到历史 id；边指向历史 id。
        - 额外：从新条目提取安全元数据（白名单）生成补写补丁，形如 {target_id: {"metadata": {...}}}
        - 返回：(new_entries, new_edges, id_fold_map, metadata_patches)
        """
        id_fold: Dict[str, str] = {}
        kept: List[MemoryEntry] = []
        patches: Dict[str, Dict[str, Any]] = {}

        safe_keys = {
            "source",
            "score",
            "start",
            "end",
            "timestamp",
            "clip_id",
            "time_source",
            "character_id",
        }
        # 三键与内容不在补写范围内，避免破坏兼容

        for e in entries:
            k = cls._dedup_key(e)
            hist_id = existing_index.get(k)
            # Fallbacks for compatibility:
            # - If no match, try replacing source with empty string (older indexes or entries missing source)
            # - If still no match, try legacy key without source element (older key shape)
            if not hist_id:
                try:
                    k_list = list(k)
                    # replace last element (source) with empty
                    if k_list:
                        k_list[-1] = ""
                        hist_id = existing_index.get(tuple(k_list))
                except Exception:
                    pass
            if not hist_id:
                try:
                    # legacy without source element
                    k_legacy = tuple(list(k)[:-1]) if isinstance(k, tuple) and len(k) >= 1 else k
                    hist_id = existing_index.get(k_legacy)
                except Exception:
                    pass
            if hist_id:
                if e.id:
                    id_fold[e.id] = hist_id
                # 收集补写
                try:
                    md = dict(e.metadata or {})
                    patch_md: Dict[str, Any] = {}
                    for sk in safe_keys:
                        if md.get(sk) is not None:
                            patch_md[sk] = md.get(sk)
                    if patch_md:
                        patch_md["updated_by"] = "auto_metadata_backfill"
                        # 合并同一 target 的补丁（后者覆盖前者）
                        prev = patches.get(hist_id, {})
                        merged = dict(prev)
                        mprev = dict(prev.get("metadata", {})) if isinstance(prev.get("metadata"), dict) else {}
                        mprev.update(patch_md)
                        merged["metadata"] = mprev
                        patches[hist_id] = merged
                except Exception:
                    pass
                continue
            kept.append(e)

        new_edges: List[Edge] = []
        for ed in edges:
            src = id_fold.get(ed.src_id, ed.src_id)
            dst = id_fold.get(ed.dst_id, ed.dst_id)
            new_edges.append(Edge(src_id=src, dst_id=dst, rel_type=ed.rel_type, weight=ed.weight))

        return kept, new_edges, id_fold, patches

    def extract_equivalence_candidates(self, videograph: Any) -> List[Tuple[str, str]]:
        """从 VideoGraph.character_mappings 提取 equivalence 候选（不直接创建边）。

        返回列表 [(src_entry_id, character_entry_id)]：
        - src_entry_id：face/voice 对应节点映射后的 MemoryEntry.id（需在 map() 之后调用）
        - character_entry_id：为该角色创建的结构实体 id
        """
        pairs: List[Tuple[str, str]] = []
        node_map = getattr(self, "_last_node_id_to_entry", {}) or {}
        entries: List[MemoryEntry] = getattr(self, "_last_entries", []) or []
        char_to_entry: Dict[str, str] = {}
        # 构建/查找 character 实体
        char_map = getattr(videograph, "character_mappings", None)
        if not isinstance(char_map, dict) or not char_map:
            return pairs
        for ch, tags in (char_map or {}).items():
            # 找是否已有
            ce: Optional[MemoryEntry] = None
            for e in entries:
                if e.modality == "structured" and e.metadata.get("entity_type") == "character" and e.contents and e.contents[0] == ch:
                    ce = e
                    break
            if ce is None:
                ce = MemoryEntry(kind="semantic", modality="structured", contents=[ch], metadata={"entity_type": "character"})
                if not ce.id:
                    ce.id = f"char-{len(entries)}"
                entries.append(ce)
            char_to_entry[ch] = ce.id or ""
            for tag in (tags or []):
                nid = None
                tag_s = str(tag).lower().strip()
                if tag_s.startswith("face_") or tag_s.startswith("voice_"):
                    try:
                        nid = int(tag_s.split("_", 1)[1])
                    except Exception:
                        nid = None
                if nid is None:
                    continue
                src_eid = node_map.get(nid)
                dst_eid = char_to_entry.get(ch)
                if src_eid and dst_eid:
                    pairs.append((src_eid, dst_eid))
        # 更新 entries 回去（新增的 character 实体）
        self._last_entries = entries
        return pairs
