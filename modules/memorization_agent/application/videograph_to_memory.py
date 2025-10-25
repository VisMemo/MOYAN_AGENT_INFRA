from __future__ import annotations

"""
VideoGraph → Memory mapping interface.

Responsibilities:
- Map VideoGraph nodes/edges to MemoryEntry/Edge
- Enrich with three-key scoping fields (user_id[], memory_domain, run_id)
- Apply governance overrides (ttl/importance) when writing
"""

from typing import Dict, Any, List, Tuple, Optional
import struct


from modules.memory import MemoryEntry, Edge
from modules.memorization_agent.application.runtime_config import get_cooccurs
from modules.memorization_agent.application.metrics import inc
from modules.memorization_agent.application.vg_access import iter_nodes, iter_edges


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

        for nid, node in iter_nodes(videograph):
            ntype = getattr(node, "type", None)
            md = dict(getattr(node, "metadata", {}) or {})
            contents = list(md.get("contents") or [])
            ts = md.get("timestamp")
            # do not fallback to timestamp here; missing clip_id should remain None
            clip_id = md.get("clip_id")
            mmd = {}
            if ts is not None:
                mmd["timestamp"] = ts
            if clip_id is not None:
                mmd["clip_id"] = clip_id
            node_id_to_clip[int(nid)] = clip_id

            if ntype in ("episodic", "semantic"):
                kind = ntype
                modality = "text"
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
            # Attach vectors from node.embeddings when available (image/voice)
            try:
                embs = getattr(node, "embeddings", None)
                if embs:
                    vec = _to_float_list(embs)
                    if not vec and isinstance(embs, (list, tuple)) and len(embs) > 0:
                        # take first item if nested
                        vec = _to_float_list(embs[0])
                    if vec:
                        if modality == "image":
                            me.vectors = {"image": vec}
                        elif modality == "audio":
                            me.vectors = {"audio": vec}
                        # 为文本模态生成向量以支持语义搜索
                        if modality == "text":
                            # 尝试获取现有的文本向量
                            existing_vec = embs.get("text") if embs else None
                            if existing_vec and len(existing_vec) > 0:
                                # 使用现有向量
                                vec = existing_vec[0] if isinstance(existing_vec, list) else existing_vec
                                me.vectors = {"text": vec}
                                print(f"    使用现有文本向量: {len(vec)}维")
                            else:
                                # 生成新的文本向量
                                try:
                                    # 这里应该调用embedding服务，但为避免复杂性，暂时使用占位符向量
                                    # TODO: 应该调用 text_embedder() 来生成真实的文本向量
                                    me.vectors = {"text": [0.1] * 1536}  # 占位符向量，标记需要后处理
                                    print(f"    生成占位符文本向量，需要后续处理")
                                except Exception as e:
                                    print(f"    文本向量生成失败: {e}")
                                    me.vectors = {"text": [0.1] * 1536}  # 占位符向量
                                    print(f"    生成占位符向量作为备选")
                        elif modality == "image":
                            me.vectors = {"image": vec}
                        elif modality == "audio":
                            me.vectors = {"audio": vec}
                        # text/structured: 现在为文本模态也生成向量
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

        # 3) temporal_next：依据 event_sequence_by_clip
        seqs = getattr(videograph, "event_sequence_by_clip", {}) or {}
        for clip_id, seq in seqs.items():
            # seq 是按时间排序的事件节点 id
            for i in range(len(seq) - 1):
                a = int(seq[i])
                b = int(seq[i + 1])
                if a in node_id_to_entry_id and b in node_id_to_entry_id:
                    edges.append(
                        Edge(
                            src_id=node_id_to_entry_id[a],
                            dst_id=node_id_to_entry_id[b],
                            rel_type="temporal_next",
                            weight=1.0,
                        )
                    )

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
            if e.modality == "text" and e.contents:
                norm = str(e.contents[0]).strip().lower()
                return (e.kind, e.modality, norm, dom, run, ukey)
            # 对非文本：以 contents 散列 + 三键 近似判重
            return (e.kind, e.modality, tuple(e.contents or []), dom, run, ukey)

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
        if e.modality == "text" and e.contents:
            norm = str(e.contents[0]).strip().lower()
            return (e.kind, e.modality, norm, dom, run, ukey)
        return (e.kind, e.modality, tuple(e.contents or []), dom, run, ukey)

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
