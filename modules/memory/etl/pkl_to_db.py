from __future__ import annotations

"""Convert m3 VideoGraph pkl into unified MemoryEntry/Edge and write via MemoryPort.

根据样例 bedroom_12.pkl 的结构：
- 顶层类型：VideoGraph（对象），含属性：nodes(dict[int->Node])、edges(dict[tuple(int,int)->float]) ...
- Node：含属性 id:int, type:str in {episodic, semantic, voice, img}, embeddings:list, metadata:dict（含 contents/list, 可选 timestamp）
- edges：键为 (src_id, dst_id)，值为 float 权重；通常 voice↔episodic、img↔episodic、voice↔semantic、img↔semantic 成对出现（双向一对）。

映射策略：
- 节点 → MemoryEntry：
  - kind: episodic→"episodic"，其余（semantic/voice/img）→"semantic"
  - modality: episodic/semantic→"text"；voice→"audio"；img→"image"
  - contents: 从 node.metadata.contents（list[str]）取一条（或全部）
  - metadata: {source:"m3", timestamp?, vg_node_id:id}
- 关系 → Edge：
  - voice→episodic/semantic：rel_type="said_by"
  - img→episodic/semantic：rel_type="appears_in"
  - 去重：边通常双向成对，统一用 canonical 方向（voice/img 作为 src 指向 text 节点）并累加权重

写入：
- 默认使用配置的 Qdrant/Neo4j（从 memory.config.yaml + .env 读取）；
- 提供 --dry-run 与 --inmem（仅 InMem 写入用于本地快速验证）。
"""

import argparse
import uuid
from typing import Any, Dict, List, Tuple

from modules.memory.contracts.memory_models import MemoryEntry, Edge
from modules.memory.application.service import MemoryService
from modules.memory.application.config import load_memory_config
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.audit_store import AuditStore
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
try:
    # Prefer unified mapper from Memorization Agent to ensure online/offline consistency
    from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper  # type: ignore
except Exception:
    VideoGraphMapper = None  # type: ignore


class Placeholder(object):
    def __init__(self, *args, **kwargs):
        pass

    def __setstate__(self, state):
        self.__dict__.update(state)


class SafeUnpickler:
    @staticmethod
    def load(path: str) -> Any:
        import pickle

        class _U(pickle.Unpickler):
            def find_class(self, module, name):
                if module.startswith("builtins"):
                    return super().find_class(module, name)
                return type(name, (Placeholder,), {})

        with open(path, "rb") as f:
            return _U(f).load()


def _first_vector(arr: Any) -> List[float] | None:
    try:
        import numpy as np  # type: ignore
    except Exception:
        np = None  # type: ignore
    try:
        if isinstance(arr, list) and arr:
            v = arr[0]
            if np is not None and hasattr(np, 'ndarray') and isinstance(v, np.ndarray):  # type: ignore[attr-defined]
                return [float(x) for x in v.tolist()]
            if isinstance(v, (list, tuple)):
                return [float(x) for x in v]
    except Exception:
        return None
    return None


def map_node_to_entry(node: Any) -> MemoryEntry:
    ntype = getattr(node, "type", "semantic")
    nid = getattr(node, "id", None)
    meta = getattr(node, "metadata", {}) or {}
    contents = meta.get("contents") or []
    if not isinstance(contents, list):
        contents = [str(contents)] if contents else []
    ts = meta.get("timestamp")

    kind = "episodic" if ntype == "episodic" else "semantic"
    if ntype == "voice":
        modality = "audio"
    elif ntype == "img":
        modality = "image"
    else:
        modality = "text"

    md = {"source": "m3", "vg_node_id": nid}
    if ts is not None:
        md["timestamp"] = ts
        # 若 clip_id 未显式提供，先将 timestamp 视作 clip_id（m3 将 clip_id 存入 timestamp 字段）
        md.setdefault("clip_id", ts)
    # 预留 room/device 字段（若 metadata 中存在则拷贝，否则忽略）
    if isinstance(meta, dict):
        for k in ("room", "device"):
            if meta.get(k) is not None:
                md[k] = meta.get(k)

    vectors: Dict[str, List[float]] | None = None
    emb = getattr(node, "embeddings", None)
    fv = _first_vector(emb)
    if fv is not None:
        if modality == "text":
            vectors = {"text": fv}
        elif modality == "image":
            vectors = {"image": fv}
        elif modality == "audio":
            vectors = {"audio": fv}

    return MemoryEntry(
        id=str(uuid.uuid4()),
        kind=kind,
        modality=modality,
        contents=[str(c) for c in contents if str(c).strip()][:1],
        vectors=vectors,
        metadata=md,
    )


def map_edges_to_relations(edges: Dict[Tuple[int, int], float], id_map: Dict[int, str], type_map: Dict[int, str]) -> List[Edge]:
    out: Dict[Tuple[str, str, str], float] = {}
    for (s, d), w in edges.items():
        st = type_map.get(s)
        dt = type_map.get(d)
        if not st or not dt:
            continue
        rel = None
        src_id = None
        dst_id = None
        # canonicalize: voice/img as src pointing to text nodes
        if st == "voice" and dt in {"episodic", "semantic"}:
            rel = "said_by"
            src_id = id_map.get(s)
            dst_id = id_map.get(d)
        elif st == "img" and dt in {"episodic", "semantic"}:
            rel = "appears_in"
            src_id = id_map.get(s)
            dst_id = id_map.get(d)
        # skip other directions (episodic/img -> voice etc.) to avoid duplicates
        if rel and src_id and dst_id:
            key = (src_id, dst_id, rel)
            out[key] = float(out.get(key, 0.0)) + float(w or 0.0)
    return [Edge(src_id=k[0], dst_id=k[1], rel_type=k[2], weight=v) for k, v in out.items()]


def infer_semantic_episodic_links_by_clip(
    clip_map: Dict[int, Any], id_map: Dict[int, str], type_map: Dict[int, str]
) -> List[Edge]:
    """为同一 clip 内的 semantic 与 episodic 文本节点建立 "describes" 关系。

    规则：对每个 clip，将 semantic 节点作为 src，episodic 节点作为 dst，权重=1.0。
    """
    # 反向：clip_id -> [node_ids]
    from collections import defaultdict

    by_clip: Dict[Any, Dict[str, List[int]]] = defaultdict(lambda: {"semantic": [], "episodic": []})
    for nid, clip in clip_map.items():
        tp = type_map.get(nid)
        if tp in ("semantic", "episodic"):
            by_clip[clip][tp].append(nid)
    rels: List[Edge] = []
    for clip, groups in by_clip.items():
        for s in groups.get("semantic", []):
            for e in groups.get("episodic", []):
                sid = id_map.get(s)
                did = id_map.get(e)
                if sid and did:
                    rels.append(Edge(src_id=sid, dst_id=did, rel_type="describes", weight=1.0))
    return rels


def infer_equivalence_to_character(
    character_mappings: Dict[str, List[str]],
    id_map: Dict[int, str],
    type_map: Dict[int, str],
) -> Tuple[List[MemoryEntry], List[Edge]]:
    """根据 character_mappings 生成 `character` 结构节点，以及 `equivalence` 边：
    face_{id}/voice_{id} -> character_k
    返回 (character_entries, eq_edges)
    """
    char_entries: List[MemoryEntry] = []
    edges: List[Edge] = []
    char_id_map: Dict[str, str] = {}
    for ch, tags in (character_mappings or {}).items():
        ce = MemoryEntry(
            id=str(uuid.uuid4()),
            kind="semantic",
            modality="structured",
            contents=[ch],
            metadata={"source": "m3", "entity_type": "character"},
        )
        char_entries.append(ce)
        char_id_map[ch] = ce.id
        for tag in tags or []:
            if tag.startswith("face_"):
                try:
                    nid = int(tag.split("_", 1)[1])
                except Exception:
                    continue
                if type_map.get(nid) == "img" and id_map.get(nid):
                    edges.append(Edge(src_id=id_map[nid], dst_id=ce.id, rel_type="equivalence", weight=1.0))
            elif tag.startswith("voice_"):
                try:
                    nid = int(tag.split("_", 1)[1])
                except Exception:
                    continue
                if type_map.get(nid) == "voice" and id_map.get(nid):
                    edges.append(Edge(src_id=id_map[nid], dst_id=ce.id, rel_type="equivalence", weight=1.0))
    return char_entries, edges


def build_service(use_inmem: bool) -> MemoryService:
    if use_inmem:
        return MemoryService(InMemVectorStore(), InMemGraphStore(), AuditStore())
    cfg = load_memory_config()
    vcfg = cfg.get("memory", {}).get("vector_store", {})
    gcfg = cfg.get("memory", {}).get("graph_store", {})
    qdr = QdrantStore({
        "host": vcfg.get("host", "127.0.0.1"),
        "port": int(vcfg.get("port", 6333)),
        "api_key": vcfg.get("api_key", ""),
        "collections": vcfg.get("collections", {"text": "memory_text", "image": "memory_image", "audio": "memory_audio"}),
        "embedding": vcfg.get("embedding", {}),
    })
    neo = Neo4jStore({
        "uri": gcfg.get("uri", "bolt://127.0.0.1:7687"),
        "user": gcfg.get("user", "neo4j"),
        "password": gcfg.get("password", "password"),
    })
    return MemoryService(qdr, neo, AuditStore())


def run(
    input_pkl: str,
    *,
    dry_run: bool = False,
    limit: int | None = None,
    batch_size: int = 1000,
    use_inmem: bool = False,
    user_id: str | None = None,
    memory_domain: str | None = None,
    run_id: str | None = None,
) -> Dict[str, int]:
    vg = SafeUnpickler.load(input_pkl)
    # Try unified mapper first
    entries: List[MemoryEntry] = []
    rels: List[Edge] = []
    if VideoGraphMapper is not None:
        defaults: Dict[str, Any] = {}
        if user_id:
            defaults["user_id"] = [user_id]
        if memory_domain:
            defaults["memory_domain"] = memory_domain
        if run_id:
            defaults["run_id"] = run_id
        mapper = VideoGraphMapper()
        try:
            entries, rels = mapper.map(vg, defaults=defaults)
            if limit is not None:
                entries = entries[:limit]
        except Exception:
            # fallback to legacy path below
            entries = []
            rels = []
    if not entries and not rels:
        # legacy mapping (kept for compatibility)
        nodes = getattr(vg, "nodes", {}) or {}
        edges = getattr(vg, "edges", {}) or {}

        id_map: Dict[int, str] = {}
        type_map: Dict[int, str] = {}
        room_nodes: Dict[str, MemoryEntry] = {}
        device_nodes: Dict[str, MemoryEntry] = {}
        clip_map: Dict[int, Any] = {}

        for nid, node in nodes.items():
            me = map_node_to_entry(node)
            entries.append(me)
            id_map[int(nid)] = me.id  # type: ignore[arg-type]
            type_map[int(nid)] = getattr(node, "type", "semantic")
            clip_map[int(nid)] = getattr(getattr(node, "metadata", {}), "get", lambda *_: None)("timestamp")
            md = getattr(node, "metadata", {}) or {}
            room = md.get("room")
            if room and room not in room_nodes:
                rentry = MemoryEntry(
                    id=str(uuid.uuid4()),
                    kind="semantic",
                    modality="structured",
                    contents=[str(room)],
                    metadata={"source": "m3", "entity_type": "room"},
                )
                room_nodes[str(room)] = rentry
                entries.append(rentry)
            device = md.get("device")
            if device and device not in device_nodes:
                dentry = MemoryEntry(
                    id=str(uuid.uuid4()),
                    kind="semantic",
                    modality="structured",
                    contents=[str(device)],
                    metadata={"source": "m3", "entity_type": "device"},
                )
                device_nodes[str(device)] = dentry
                entries.append(dentry)
            if limit is not None and len(entries) >= limit:
                break

        rels = map_edges_to_relations(edges, id_map, type_map)
        try:
            rels.extend(infer_semantic_episodic_links_by_clip(clip_map, id_map, type_map))
        except Exception:
            pass
        try:
            for nid, node in nodes.items():
                md = getattr(node, "metadata", {}) or {}
                room = md.get("room")
                if room and str(room) in room_nodes and type_map.get(int(nid)) == "episodic":
                    rels.append(
                        Edge(src_id=id_map[int(nid)], dst_id=room_nodes[str(room)].id, rel_type="located_in", weight=1.0)
                    )
                device = md.get("device")
                if device and str(device) in device_nodes and type_map.get(int(nid)) == "episodic":
                    pass
        except Exception:
            pass
        try:
            char_map = getattr(vg, "character_mappings", None)
            if isinstance(char_map, dict) and char_map:
                chars, eq_edges = infer_equivalence_to_character(char_map, id_map, type_map)
                entries.extend(chars)
                rels.extend(eq_edges)
        except Exception:
            pass

    if dry_run:
        print(f"[DRY-RUN] entries={len(entries)} relations={len(rels)}")
        return {"entries": len(entries), "relations": len(rels)}

    svc = build_service(use_inmem)
    # simple batching for large imports
    written = 0
    for i in range(0, len(entries), batch_size):
        batch_entries = entries[i : i + batch_size]
        # 仅在第一批携带全部关系，避免重复（简化处理）
        batch_links = rels if i == 0 else None
        ver = None
        try:
            import asyncio

            async def _one():
                return await svc.write(batch_entries, batch_links, upsert=True)

            ver = asyncio.run(_one())
        except RuntimeError:
            # in case of nested loop
            import asyncio as _a

            ver = _a.get_event_loop().run_until_complete(svc.write(batch_entries, batch_links, upsert=True))
        written += len(batch_entries)
    print(f"Imported entries={written} relations={len(rels)}")
    # 若 mapper 可用，尝试建立 equivalence 候选（仅在明确确认时执行）
    try:
        if VideoGraphMapper is not None and (user_id or memory_domain or run_id):
            defaults = {}
            if user_id:
                defaults["user_id"] = [user_id]
            if memory_domain:
                defaults["memory_domain"] = memory_domain
            if run_id:
                defaults["run_id"] = run_id
            mapper = VideoGraphMapper()
            # 再次调用以生成候选对（这一步无需写入，只为提取 eq）
            mapper.map(vg, defaults=defaults)
            eq_pairs = mapper.extract_equivalence_candidates(vg)
            if eq_pairs:
                print(f"[INFO] Found {len(eq_pairs)} equivalence candidates (face/voice->character). Use API /link with confirm True to establish when appropriate.")
    except Exception:
        pass
    return {"entries": written, "relations": len(rels)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Path to VideoGraph pkl")
    parser.add_argument("--dry-run", action="store_true", help="Only parse and report counts")
    parser.add_argument("--limit", type=int, help="Limit number of nodes to import")
    parser.add_argument("--batch-size", type=int, default=1000, help="Batch size for write()")
    parser.add_argument("--inmem", action="store_true", help="Use InMem stores for quick validation")
    parser.add_argument("--user-id", help="Default user_id for three-key injection")
    parser.add_argument("--memory-domain", help="Default memory_domain for three-key injection")
    parser.add_argument("--run-id", help="Default run_id for three-key injection")
    args = parser.parse_args()
    run(
        args.input,
        dry_run=args.dry_run,
        limit=args.limit,
        batch_size=args.batch_size,
        use_inmem=args.inmem,
        user_id=args.user_id,
        memory_domain=args.memory_domain,
        run_id=args.run_id,
    )
