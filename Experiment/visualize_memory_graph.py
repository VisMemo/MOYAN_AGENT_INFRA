from __future__ import annotations

"""
Graph visualization helpers for Memorization runs inside the Notebook.

Usage in a new cell (after step_fusion or step_build_graph):

    from Experiment.visualize_memory_graph import visualize_vg_graph, visualize_memory_graph, save_top_face_thumbs

    # 1) VG 层（原始 VideoGraph）可视化：包含 episodic/img 节点、appears_in 边；
    vg_png, vg_stats = visualize_vg_graph(ctx, out_dir=".artifacts/visual")
    print(vg_stats)
    display(Image(filename=vg_png))

    # 2) Memory 映射后的关系图（带 rel_type）：
    mem_png, mem_stats = visualize_memory_graph(ctx, out_dir=".artifacts/visual")
    print(mem_stats)
    display(Image(filename=mem_png))

    # 3) 导出前 3 张人脸缩略图
    thumbs = save_top_face_thumbs(ctx, out_dir=".artifacts/visual/faces", max_faces=3)
    thumbs

This module is robust to missing visualization dependencies. If networkx/matplotlib
are not available, it will fallback to saving JSON summaries and return None for image.
"""

import os
import json
import base64
from typing import Any, Dict, List, Tuple, Optional


def _ensure_dir(p: str) -> None:
    os.makedirs(p, exist_ok=True)


def _decode_image_b64(b64_or_dataurl: str) -> Optional[bytes]:
    try:
        s = str(b64_or_dataurl).strip()
        if "," in s and s.lower().startswith("data:image"):
            s = s.split(",", 1)[1]
        return base64.b64decode(s, validate=False)
    except Exception:
        return None


def _collect_vg(ctx: Dict[str, Any]) -> Tuple[Any, Dict[int, Dict[str, Any]], List[Tuple[int, int, str]]]:
    """Collect VG nodes and edges augmented with temporal_next derived from event_sequence_by_clip.

    Returns: (vg, nodes_info, edges_info)
    nodes_info: {nid: {"type": str, "contents": list[str], "timestamp": float|None}}
    edges_info: list of (src, dst, rel)
    """
    vg = ctx.get("vg")
    if vg is None:
        return None, {}, []
    nodes_info: Dict[int, Dict[str, Any]] = {}
    try:
        for nid, node in (getattr(vg, "nodes", {}) or {}).items():
            md = dict(getattr(node, "metadata", {}) or {})
            nodes_info[int(nid)] = {
                "type": getattr(node, "type", None) or "",
                "contents": list(md.get("contents") or []),
                "timestamp": md.get("timestamp"),
            }
    except Exception:
        pass
    edges_info: List[Tuple[int, int, str]] = []
    try:
        for (a, b), _w in (getattr(vg, "edges", {}) or {}).items():
            edges_info.append((int(a), int(b), "appears_in?"))
    except Exception:
        pass
    # add temporal_next from event_sequence_by_clip
    try:
        seqs = getattr(vg, "event_sequence_by_clip", {}) or {}
        for _clip, seq in seqs.items():
            for i in range(len(seq) - 1):
                a = int(seq[i])
                b = int(seq[i + 1])
                edges_info.append((a, b, "temporal_next"))
    except Exception:
        pass
    return vg, nodes_info, edges_info


def _collect_memory(ctx: Dict[str, Any]) -> Tuple[List[Any], List[Any]]:
    """Run a fresh mapping from VG → (entries, edges) for visualization.

    We avoid relying on step_write_memory side effects and map on-demand here.
    """
    vg = ctx.get("vg")
    if vg is None:
        return [], []
    from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
    rctx = ctx.get("routing_ctx", {}) or {}
    defaults = {
        k: rctx.get(k)
        for k in ("user_id", "memory_domain", "run_id")
        if rctx.get(k) is not None
    }
    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults=defaults)
    # include semantic memories already produced in ctx（与 step_write_memory 对齐）
    try:
        if ctx.get("semantic_memories"):
            from modules.memory import MemoryEntry

            extra = []
            for txt in ctx.get("semantic_memories") or []:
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
            if extra:
                entries.extend(extra)
                entries, edges = VideoGraphMapper.merge_in_batch(entries, edges)
    except Exception:
        pass
    return entries, edges


def _try_draw_graph(nodes: List[Tuple[str, Dict[str, Any]]], edges: List[Tuple[str, str, str]], out_png: str, renderer: str = "graphviz", layout: str = "dot") -> Optional[str]:
    """Draw a graph with multiple rendering backends.

    nodes: [(id, {label, type})]
    edges: [(src, dst, rel)]
    renderer: "graphviz" (best quality) | "matplotlib" (fallback) | "pil" (minimal)
    layout: "dot" (hierarchical) | "neato" (force) | "fdp" (force, large) | "circo" (circular)
    """
    # Try Graphviz first (professional quality, Linus-approved)
    if renderer == "graphviz":
        result = _try_draw_graphviz(nodes, edges, out_png, layout)
        if result:
            return result
        # Fallback to matplotlib if graphviz fails
        renderer = "matplotlib"
    
    # Fallback: matplotlib + networkx
    if renderer == "matplotlib":
        try:
            import networkx as nx  # type: ignore
            import matplotlib.pyplot as plt  # type: ignore

            G = nx.DiGraph()
            for nid, attrs in nodes:
                G.add_node(nid, **attrs)
            for a, b, rel in edges:
                G.add_edge(a, b, rel=rel)

            # Layout
            pos = nx.spring_layout(G, seed=42, k=0.8)
            # Color by type
            color_map = {
                "episodic": "#4e79a7",
                "semantic": "#59a14f",
                "img": "#e15759",
                "voice": "#f28e2b",
                "other": "#9c755f",
            }
            node_colors = []
            for n in G.nodes(data=True):
                t = (n[1].get("type") or "other").lower()
                node_colors.append(color_map.get(t, "#9c755f"))

            plt.figure(figsize=(10, 7))
            nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=400, alpha=0.9)
            nx.draw_networkx_labels(G, pos, labels={n: G.nodes[n].get("label", n) for n in G.nodes()})
            nx.draw_networkx_edges(G, pos, arrows=True, width=1.5, alpha=0.6)
            # Edge labels (rel)
            edge_labels = {(a, b): d.get("rel", "") for a, b, d in G.edges(data=True)}
            nx.draw_networkx_edge_labels(G, pos, edge_labels=edge_labels, font_size=8)

            _ensure_dir(os.path.dirname(out_png))
            plt.axis("off")
            plt.tight_layout()
            plt.savefig(out_png, dpi=150)
            plt.close()
            return out_png
        except Exception:
            pass
    
    # Final fallback: PIL (minimal, no dependencies)
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
        import math
        W, H = 1200, 900
        img = Image.new("RGB", (W, H), (250, 250, 250))
        dr = ImageDraw.Draw(img)
        # place nodes on concentric circles by type
        by_type = {"episodic": [], "img": [], "voice": [], "semantic": [], "other": []}
        for i, (nid, attrs) in enumerate(nodes):
            t = (attrs.get("type") or "other").lower()
            if t not in by_type:
                t = "other"
            by_type[t].append((nid, attrs))
        rings = ["episodic", "img", "voice", "semantic", "other"]
        ring_r = [120, 220, 320, 420, 520]
        center = (W//2, H//2)
        pos = {}
        for t, r in zip(rings, ring_r):
            arr = by_type[t]
            n = max(1, len(arr))
            for k, (nid, attrs) in enumerate(arr):
                ang = 2*math.pi*k/n
                x = center[0] + int(r*math.cos(ang))
                y = center[1] + int(r*math.sin(ang))
                pos[nid] = (x, y, attrs)
        # draw edges
        for a, b, rel in edges:
            if a in pos and b in pos:
                xa, ya, _ = pos[a]
                xb, yb, _ = pos[b]
                dr.line((xa, ya, xb, yb), fill=(120, 120, 120), width=2)
        # draw nodes
        color_map = {
            "episodic": (78, 121, 167),
            "semantic": (89, 161, 79),
            "img": (225, 87, 89),
            "voice": (242, 142, 43),
            "other": (156, 117, 95),
        }
        for nid, (x, y, attrs) in pos.items():
            t = (attrs.get("type") or "other").lower()
            col = color_map.get(t, (156,117,95))
            r = 12
            dr.ellipse((x-r, y-r, x+r, y+r), fill=col, outline=(40,40,40))
            label = attrs.get("label") or str(nid)
            try:
                font = ImageFont.load_default()
            except Exception:
                font = None
            dr.text((x+8, y-8), label, fill=(20,20,20), font=font)
        _ensure_dir(os.path.dirname(out_png))
        img.save(out_png, format="PNG")
        return out_png
    except Exception:
        return None


def _try_draw_graphviz(nodes: List[Tuple[str, Dict[str, Any]]], edges: List[Tuple[str, str, str]], out_png: str, layout: str = "dot") -> Optional[str]:
    """Professional graph rendering with Graphviz (Linus-approved).
    
    Layout options:
    - "dot": Hierarchical/layered (best for temporal sequences)
    - "neato": Force-directed (good for general graphs)
    - "fdp": Force-directed spring model (better for large graphs)
    - "circo": Circular layout (good for cyclic structures)
    - "twopi": Radial layout (good for tree-like structures)
    """
    try:
        import pygraphviz as pgv  # type: ignore
    except ImportError:
        return None
    
    try:
        G = pgv.AGraph(directed=True, strict=False)
        
        # Graph attributes for professional appearance
        G.graph_attr.update(
            dpi="200",
            bgcolor="white",
            rankdir="TB",  # Top to Bottom for dot layout
            splines="curved",  # Smooth edges
            overlap="false",
            sep="+20",  # Node separation
            fontname="Arial",
            fontsize="11"
        )
        
        G.node_attr.update(
            shape="ellipse",
            style="filled",
            fontsize="10",
            fontname="Arial",
            height="0.5",
            width="1.2"
        )
        
        G.edge_attr.update(
            arrowsize="0.7",
            fontsize="8",
            fontname="Arial"
        )
        
        # Color mapping (Tableau colors for clarity)
        node_colors = {
            "episodic": "#4e79a7",
            "semantic": "#59a14f",
            "img": "#e15759",
            "voice": "#f28e2b",
            "other": "#9c755f"
        }
        
        edge_colors = {
            "appears_in": "#4e79a7",
            "temporal_next": "#7f7f7f",
            "said_by": "#f28e2b",
            "located_in": "#59a14f",
            "describes": "#b07aa1",
            "co_occurs": "#76b7b2",
            "": "#999999"
        }
        
        # Add nodes with type-specific styling
        for nid, attrs in nodes:
            node_type = (attrs.get("type") or "other").lower()
            label = attrs.get("label", nid)
            
            G.add_node(
                nid,
                label=label,
                fillcolor=node_colors.get(node_type, "#9c755f"),
                fontcolor="white",
                penwidth="0"  # No border for cleaner look
            )
        
        # Add edges with relationship-specific styling
        for src, dst, rel in edges:
            edge_color = edge_colors.get(rel, "#999999")
            G.add_edge(
                src, dst,
                label=rel if rel else "",
                color=edge_color,
                fontcolor=edge_color
            )
        
        # Apply layout and render
        _ensure_dir(os.path.dirname(out_png))
        G.layout(prog=layout)
        G.draw(out_png)
        
        return out_png
        
    except Exception as e:
        # Silent fallback - will try matplotlib next
        return None


def visualize_vg_graph(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual", renderer: str = "graphviz", layout: str = "dot") -> Tuple[Optional[str], Dict[str, Any]]:
    """Render VG（VideoGraph）层图。返回 (png_path|None, stats)。
    
    Args:
        ctx: 上下文字典（包含 vg）
        out_dir: 输出目录
        renderer: 渲染引擎 ("graphviz"|"matplotlib"|"pil")
        layout: 布局算法 ("dot"|"neato"|"fdp"|"circo"|"twopi") - 仅 graphviz 支持
    
    VG 层不包含关系类型,边类型仅用于可视化标签（appears_in?/temporal_next）。
    """
    _ensure_dir(out_dir)
    vg, nodes_info, edges_info = _collect_vg(ctx)
    stats = {
        "node_count": len(nodes_info),
        "edge_count": len(edges_info),
        "by_type": {},
        "edge_samples": edges_info[:12],
        "renderer": renderer,
        "layout": layout
    }
    for _nid, info in nodes_info.items():
        t = (info.get("type") or "other").lower()
        stats["by_type"][t] = 1 + int(stats["by_type"].get(t, 0))

    # Build compact graph for drawing（最多取前 N 节点以保证布局稳定）
    N = min(120, len(nodes_info))
    chosen_nodes = list(nodes_info.items())[:N]
    nid_set = set([nid for nid, _ in chosen_nodes])
    chosen_edges = [(a, b, rel) for (a, b, rel) in edges_info if a in nid_set and b in nid_set]

    nodes_for_draw = []
    for nid, info in chosen_nodes:
        ntype = (info.get('type') or '').lower()
        contents = info.get('contents') or []
        ts = info.get('timestamp')
        if ntype == 'semantic' and isinstance(contents, list) and contents:
            lbl = str(contents[0])[:24]
            label = f"semantic\n{lbl}"
        elif ntype == 'episodic':
            try:
                tstr = f"{float(ts):.1f}s" if ts is not None else str(nid)
            except Exception:
                tstr = str(nid)
            label = f"episodic\n{tstr}"
        elif ntype == 'img':
            label = f"face\n{nid}"
        elif ntype == 'voice':
            label = f"voice\n{nid}"
        else:
            label = f"{info.get('type','other')}\n{nid}"
        nodes_for_draw.append((str(nid), {"label": label, "type": info.get("type", "other")}))
    edges_for_draw = [(str(a), str(b), rel) for (a, b, rel) in chosen_edges]

    out_png = os.path.join(out_dir, "vg_graph.png")
    png = _try_draw_graph(nodes_for_draw, edges_for_draw, out_png, renderer=renderer, layout=layout)
    # Always write stats JSON
    with open(os.path.join(out_dir, "vg_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    # Default export of full VG graph JSON (without heavy media)
    try:
        export_vg_graph_json(ctx, os.path.join(out_dir, "vg_graph_full.json"), include_media=False)
    except Exception:
        pass
    return png, stats


def visualize_memory_graph(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual", renderer: str = "graphviz", layout: str = "dot") -> Tuple[Optional[str], Dict[str, Any]]:
    """Render Memory 映射后的关系图（带 rel_type）。返回 (png_path|None, stats)。
    
    Args:
        ctx: 上下文字典（包含 vg）
        out_dir: 输出目录
        renderer: 渲染引擎 ("graphviz"|"matplotlib"|"pil")
        layout: 布局算法 ("dot"|"neato"|"fdp"|"circo"|"twopi") - 仅 graphviz 支持
    
    此函数不会写入后端，只对当前 ctx.vg 做一次映射并可视化。
    """
    _ensure_dir(out_dir)
    entries, edges = _collect_memory(ctx)
    stats = {
        "entries": len(entries),
        "edges": len(edges),
        "by_kind_modality": {},
        "rel_types": {},
        "renderer": renderer,
        "layout": layout
    }
    for e in entries:
        k = f"{e.kind}:{e.modality}"
        stats["by_kind_modality"][k] = 1 + int(stats["by_kind_modality"].get(k, 0))
    for ed in edges:
        r = getattr(ed, "rel_type", "") or ""
        stats["rel_types"][r] = 1 + int(stats["rel_types"].get(r, 0))

    # Build nodes/edges for drawing（分类型采样，最多 140 个节点）
    nodes_for_draw: List[Tuple[str, Dict[str, Any]]] = []
    # Stratify entries by type
    episodic = [e for e in entries if e.kind == 'episodic']
    semantic_text = [e for e in entries if e.kind == 'semantic' and e.modality in ('text','structured')]
    imgs = [e for e in entries if e.modality == 'image']
    voices = [e for e in entries if e.modality == 'audio']
    # caps
    cap_epi, cap_sem, cap_img, cap_voice = 80, 40, 10, 10
    def _node_label(e):
        if e.kind == 'semantic' and e.modality in ('text','structured') and e.contents:
            return f"semantic\n{str(e.contents[0])[:24]}"
        if e.kind == 'episodic':
            try:
                ts = (e.metadata or {}).get('timestamp')
                tstr = f"{float(ts):.1f}s" if ts is not None else ''
            except Exception:
                tstr = ''
            return f"episodic\n{tstr}"
        if e.modality == 'image':
            return "face"
        if e.modality == 'audio':
            return "voice"
        return f"{e.kind}/{e.modality}"
    def _node_type(e):
        return 'semantic' if e.kind=='semantic' and e.modality in ('text','structured') else ('episodic' if e.kind=='episodic' else ('img' if e.modality=='image' else ('voice' if e.modality=='audio' else 'other')))
    picked = episodic[:cap_epi] + semantic_text[:cap_sem] + imgs[:cap_img] + voices[:cap_voice]
    for i, e in enumerate(picked):
        nid = getattr(e, 'id', f'tmp-{i}')
        nodes_for_draw.append((nid, {"label": _node_label(e), "type": _node_type(e)}))
    edges_for_draw: List[Tuple[str, str, str]] = []
    for ed in edges:
        a = getattr(ed, "src_id", None)
        b = getattr(ed, "dst_id", None)
        if not a or not b:
            continue
        edges_for_draw.append((str(a), str(b), getattr(ed, "rel_type", "") or ""))

    out_png = os.path.join(out_dir, "memory_graph.png")
    png = _try_draw_graph(nodes_for_draw, edges_for_draw, out_png, renderer=renderer, layout=layout)
    with open(os.path.join(out_dir, "memory_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    # Default export of full Memory graph JSON (without vectors)
    try:
        export_memory_graph_json(ctx, os.path.join(out_dir, "memory_graph_full.json"), include_vectors=False)
    except Exception:
        pass
    return png, stats


# ------------------------------ JSON Exports ------------------------------

def export_vg_graph_json(
    ctx: Dict[str, Any],
    out_path: str = ".artifacts/visual/vg_graph_full.json",
    *,
    include_media: bool = False,
) -> Optional[str]:
    """Export full VG graph (nodes + edges + temporal_next) to JSON.

    include_media: whether to include full metadata.contents (may contain base64 images). Defaults False.
    """
    vg = ctx.get("vg")
    if vg is None:
        return None
    data: Dict[str, Any] = {"nodes": [], "edges": [], "temporal_next": []}
    # nodes
    try:
        for nid, node in (getattr(vg, "nodes", {}) or {}).items():
            md = dict(getattr(node, "metadata", {}) or {})
            if not include_media and "contents" in md:
                # keep a small snippet + length to avoid huge jsons
                try:
                    cont = md.get("contents") or []
                    md["contents_snippet"] = [str(cont[0])[:64]] if cont else []
                    md["contents_len"] = len(cont)
                    del md["contents"]
                except Exception:
                    pass
            data["nodes"].append({
                "id": int(nid),
                "type": getattr(node, "type", None),
                "embeddings_count": len(getattr(node, "embeddings", []) or []),
                "metadata": md,
            })
    except Exception:
        pass
    # edges (VG-level, no rel types)
    try:
        for (a, b), w in (getattr(vg, "edges", {}) or {}).items():
            data["edges"].append({"src": int(a), "dst": int(b), "weight": float(w or 1.0)})
    except Exception:
        pass
    # temporal_next
    try:
        seqs = getattr(vg, "event_sequence_by_clip", {}) or {}
        for _clip, seq in seqs.items():
            for i in range(len(seq) - 1):
                a = int(seq[i]); b = int(seq[i + 1])
                data["temporal_next"].append({"src": a, "dst": b})
    except Exception:
        pass
    # write file
    try:
        _ensure_dir(os.path.dirname(out_path) or ".")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return out_path
    except Exception:
        return None


def export_memory_graph_json(
    ctx: Dict[str, Any],
    out_path: str = ".artifacts/visual/memory_graph_full.json",
    *,
    include_vectors: bool = False,
) -> Optional[str]:
    """Export mapped Memory graph to JSON (entries + edges).

    include_vectors: whether to include vectors field in entries (can be large). Defaults False.
    """
    entries, edges = _collect_memory(ctx)
    data: Dict[str, Any] = {"entries": [], "edges": []}
    try:
        # Pydantic v2 models with model_dump
        for e in entries:
            try:
                d = e.model_dump()  # type: ignore[attr-defined]
            except Exception:
                # best-effort fallback
                d = {
                    "id": getattr(e, "id", None),
                    "kind": getattr(e, "kind", None),
                    "modality": getattr(e, "modality", None),
                    "contents": getattr(e, "contents", None),
                    "metadata": getattr(e, "metadata", None),
                    "vectors": getattr(e, "vectors", None),
                }
            if not include_vectors and isinstance(d, dict) and "vectors" in d:
                d["vectors_present"] = bool(d.get("vectors"))
                d.pop("vectors", None)
            data["entries"].append(d)
        for ed in edges:
            try:
                d = ed.model_dump()  # type: ignore[attr-defined]
            except Exception:
                d = {
                    "src_id": getattr(ed, "src_id", None),
                    "dst_id": getattr(ed, "dst_id", None),
                    "rel_type": getattr(ed, "rel_type", None),
                    "weight": getattr(ed, "weight", None),
                }
            data["edges"].append(d)
        _ensure_dir(os.path.dirname(out_path) or ".")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return out_path
    except Exception:
        return None


# ------------------------------ Timeline View ------------------------------

def _build_memory_timeline(ctx: Dict[str, Any], *, top_k_objects: int = 3) -> List[Dict[str, Any]]:
    """Build per-segment timeline rows from Memory mapping.

    Returns list of rows sorted by timestamp:
      { 'ts': float, 'episodic_id': str, 'scene': str|None, 'objects': [str], 'faces': int, 'voices': int }
    """
    entries, edges = _collect_memory(ctx)
    id_to_entry = {getattr(e, 'id', None): e for e in entries}
    # collect episodic entries with timestamps
    episodic_rows: List[Tuple[float, str]] = []
    for e in entries:
        if getattr(e, 'kind', None) == 'episodic':
            ts = None
            try:
                ts = (getattr(e, 'metadata', {}) or {}).get('timestamp')
                ts = float(ts) if ts is not None else None
            except Exception:
                ts = None
            episodic_rows.append((ts if ts is not None else 0.0, getattr(e, 'id', '')))
    episodic_rows.sort(key=lambda x: x[0])
    # Pre-index edges by src episodic
    edges_by_src: Dict[str, List[Any]] = {}
    edges_by_dst: Dict[str, List[Any]] = {}
    for ed in edges:
        a = getattr(ed, 'src_id', None)
        b = getattr(ed, 'dst_id', None)
        if a:
            edges_by_src.setdefault(a, []).append(ed)
        if b:
            edges_by_dst.setdefault(b, []).append(ed)
    rows: List[Dict[str, Any]] = []
    for ts, eid in episodic_rows:
        scene = None
        # locate scene via located_in edges: episodic -> structured ('scene' or 'room')
        for ed in edges_by_src.get(eid, []) or []:
            if getattr(ed, 'rel_type', '') == 'located_in':
                dst = id_to_entry.get(getattr(ed, 'dst_id', None))
                if dst and getattr(dst, 'modality', '') == 'structured':
                    md = getattr(dst, 'metadata', {}) or {}
                    if md.get('entity_type') in ('scene', 'room'):
                        try:
                            cont = (getattr(dst, 'contents', []) or [])
                            if cont:
                                scene = str(cont[0])
                                break
                        except Exception:
                            continue
        # collect objects via describes edges: semantic(text) -> episodic
        obj_labels: Dict[str, int] = {}
        for ed in edges_by_dst.get(eid, []) or []:
            if getattr(ed, 'rel_type', '') == 'describes':
                src = id_to_entry.get(getattr(ed, 'src_id', None))
                if src and getattr(src, 'kind', '') == 'semantic' and getattr(src, 'modality', '') in ('text','structured'):
                    try:
                        cont = (getattr(src, 'contents', []) or [])
                        if cont:
                            lbl = str(cont[0])
                            obj_labels[lbl] = obj_labels.get(lbl, 0) + 1
                    except Exception:
                        continue
        # top-k objects by count
        objects = [k for k,_ in sorted(obj_labels.items(), key=lambda kv: (-kv[1], kv[0]))[:max(0, int(top_k_objects))]]
        # faces count via appears_in: episodic -> image
        faces = 0
        for ed in edges_by_src.get(eid, []) or []:
            if getattr(ed, 'rel_type', '') == 'appears_in':
                dst = id_to_entry.get(getattr(ed, 'dst_id', None))
                if dst and getattr(dst, 'modality', '') == 'image':
                    faces += 1
        # voices count via said_by: episodic -> audio
        voices = 0
        for ed in edges_by_src.get(eid, []) or []:
            if getattr(ed, 'rel_type', '') == 'said_by':
                dst = id_to_entry.get(getattr(ed, 'dst_id', None))
                if dst and getattr(dst, 'modality', '') == 'audio':
                    voices += 1
        rows.append({'ts': ts, 'episodic_id': eid, 'scene': scene, 'objects': objects, 'faces': faces, 'voices': voices})
    return rows


def export_memory_timeline_json(ctx: Dict[str, Any], out_path: str = ".artifacts/visual/memory_timeline.json", *, top_k_objects: int = 3) -> Optional[str]:
    try:
        data = _build_memory_timeline(ctx, top_k_objects=top_k_objects)
        _ensure_dir(os.path.dirname(out_path) or ".")
        import json as _json
        with open(out_path, 'w', encoding='utf-8') as f:
            _json.dump({'timeline': data}, f, ensure_ascii=False, indent=2)
        return out_path
    except Exception:
        return None


def visualize_memory_timeline(ctx: Dict[str, Any], out_png: str = ".artifacts/visual/memory_timeline.png", *, top_k_objects: int = 3, max_segments: int = 200) -> Optional[str]:
    """Render a compact timeline: X=timestamp, bands for scene/objects/faces/voices per segment.

    Produces a PNG suitable for quick inspection; also writes timeline JSON via export_memory_timeline_json.
    """
    rows = _build_memory_timeline(ctx, top_k_objects=top_k_objects)
    if not rows:
        return None
    # sort by ts and cap segments for readability
    rows.sort(key=lambda r: r['ts'])
    rows = rows[:max_segments]
    try:
        import matplotlib.pyplot as plt  # type: ignore
        import matplotlib.patches as patches  # type: ignore
        # color palette for scenes via hashing
        def _color_for(label: str) -> Tuple[float,float,float]:
            import hashlib, random
            h = hashlib.sha1(label.encode('utf-8')).hexdigest()
            rnd = random.Random(int(h[:8], 16))
            return (0.3 + 0.7*rnd.random(), 0.3 + 0.7*rnd.random(), 0.3 + 0.7*rnd.random())
        fig, ax = plt.subplots(figsize=(14, 4))
        y0 = 0.4  # scene band y
        height = 0.35
        # draw scene bands and objects annotations
        for i, r in enumerate(rows):
            x = r['ts'] if r['ts'] is not None else i
            # scene band
            if r['scene']:
                col = _color_for(r['scene'])
                ax.add_patch(patches.Rectangle((x, y0), 5.0, height, color=col, alpha=0.5))
                ax.text(x+0.1, y0+height/2, r['scene'][:16], fontsize=8, va='center', ha='left')
            # objects (top-k)
            if r['objects']:
                txt = ', '.join([o[:12] for o in r['objects']])
                ax.text(x+0.1, y0-0.1, txt, fontsize=7, va='top', ha='left', color='#333333')
            # faces/voices markers
            if r['faces']>0:
                ax.scatter([x+0.1],[y0+height+0.05], s=20, c='#e15759')
                ax.text(x+0.2, y0+height+0.05, f"faces:{r['faces']}", fontsize=7, va='center')
            if r['voices']>0:
                ax.scatter([x+0.1],[y0+height+0.18], s=20, c='#f28e2b')
                ax.text(x+0.2, y0+height+0.18, f"voice:{r['voices']}", fontsize=7, va='center')
        ax.set_xlabel('time (s)')
        ax.set_yticks([])
        # heuristic xlim
        xs=[r['ts'] if r['ts'] is not None else i for i,r in enumerate(rows)]
        if xs:
            xmin=min(xs); xmax=max(xs)+6.0
            ax.set_xlim(xmin, xmax)
        ax.set_title('Memory Timeline: scene (band), objects (labels), faces/voices (markers)')
        plt.tight_layout()
        _ensure_dir(os.path.dirname(out_png) or ".")
        plt.savefig(out_png, dpi=160)
        plt.close()
        # also export JSON
        try:
            export_memory_timeline_json(ctx, out_path=os.path.join(os.path.dirname(out_png), 'memory_timeline.json'), top_k_objects=top_k_objects)
        except Exception:
            pass
        return out_png
    except Exception:
        return None


def render_diamond_frames_timeline(
    ctx: Dict[str, Any],
    *,
    max_frames: int = 30,
    rotate_deg: float = 45.0,
    overlap: float = 0.2,
    image_size: int = 90,
    annotate: bool = True,
    figsize: Tuple[float, float] = (14, 6),
    dpi: int = 200,
    out_path: Optional[str] = None,
) -> Optional[str]:
    """Render a publication-style timeline with rotated (diamond) frames and semantic/face annotations.

    - Bottom: time axis (seconds)
    - Top: up to `max_frames` sampled frames as rotated squares (diamonds) with slight overlap
    - Annotations per sampled frame: scene label (if any), top object tags, face count

    Returns out_path if saved; otherwise shows inline (notebook) and returns None.
    """
    import io, base64
    from PIL import Image
    import numpy as np
    import matplotlib.pyplot as plt

    sl = (ctx.get("slice") or {})
    frames: List[str] = list(sl.get("frames") or [])
    if not frames:
        print("[viz] no frames in ctx.slice.frames; skip")
        return None
    try:
        sample_fps = float(sl.get("sample_fps") or 0.0) or 1.0
    except Exception:
        sample_fps = 1.0
    duration = float(sl.get("total_duration") or (len(frames) / sample_fps))
    n = min(int(max_frames), len(frames))
    idxs = sorted(set(np.linspace(0, len(frames) - 1, num=n, dtype=int).tolist()))

    # Build clip lookup for each frame index
    segments: List[Dict[str, Any]] = list(sl.get("segments") or [])

    def _clip_for_frame(frame_id: int) -> Optional[int]:
        for seg in segments:
            fs = int(seg.get("frame_start", 0)); fe = int(seg.get("frame_end", fs))
            if fs <= frame_id <= fe:
                return int(seg.get("index", 0))
        return None

    # Collect per-clip scene/object labels from vision.semantic_nodes
    vision = ctx.get("vision") or {}
    vg = ctx.get("vg")
    nodes = getattr(vg, "nodes", {}) if vg is not None else {}
    semantics_by_clip: Dict[int, Dict[str, List[str]]] = {}
    for sn in (vision.get("semantic_nodes") or []):
        try:
            cid = sn.get("clip_id"); nid = sn.get("node_id")
            if cid is None or nid is None:
                continue
            node = nodes.get(nid)
            if not node:
                continue
            md = getattr(node, "metadata", {}) or {}
            src = md.get("source") or "objects"
            label = (md.get("contents") or [None])[0]
            if not isinstance(label, str) or not label:
                continue
            entry = semantics_by_clip.setdefault(int(cid), {"scene": [], "objects": []})
            if src == "scene":
                if label not in entry["scene"]:
                    entry["scene"].append(label)
            else:
                if label not in entry["objects"]:
                    entry["objects"].append(label)
        except Exception:
            continue

    # Faces per clip: count VG image nodes with clip_id
    faces_per_clip: Dict[int, int] = {}
    try:
        for nid, n in (nodes or {}).items():
            if getattr(n, "type", None) != "img":
                continue
            md = getattr(n, "metadata", {}) or {}
            cid = md.get("clip_id")
            if cid is None:
                continue
            faces_per_clip[int(cid)] = 1 + int(faces_per_clip.get(int(cid), 0))
    except Exception:
        faces_per_clip = {}

    # Prepare figure
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    ax.set_xlim(0, max(duration, 1e-6))
    ax.set_ylim(0, 1)
    ax.set_yticks([])
    ax.set_xlabel("Time (s)")
    # bottom timeline
    ax.axhline(y=0.06, xmin=0.0, xmax=1.0, color="#999", lw=1)

    # Compute layout width for images in time units (with overlap)
    # spacing factor: 1-overlap fraction of the slot width
    slot = duration / max(1, len(idxs))
    width_t = max(1e-6, slot * (1.0 - float(overlap)))
    height_y = 0.55  # vertical display height for rotated image
    y_center = 0.55

    # Helper: decode, resize, rotate
    def _decode_img(b64: str) -> Image.Image:
        raw = base64.b64decode(b64)
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im = im.resize((image_size, image_size))
        im = im.rotate(rotate_deg, expand=True, resample=Image.BICUBIC)
        return im

    # Draw frames
    for i in idxs:
        try:
            t = i / sample_fps
        except Exception:
            t = (i / max(1, len(frames))) * duration
        x0, x1 = (t - width_t / 2.0), (t + width_t / 2.0)
        # leave margins
        x0 = max(0.0, x0); x1 = min(duration, x1)
        img = _decode_img(frames[i])
        ax.imshow(img, extent=(x0, x1, y_center - height_y / 2.0, y_center + height_y / 2.0), zorder=2)

        if annotate:
            cid = _clip_for_frame(i)
            parts: List[str] = []
            if cid is not None:
                info = semantics_by_clip.get(int(cid), {})
                scene = (info.get("scene") or [None])[0]
                objs = (info.get("objects") or [])[:2]
                if scene:
                    parts.append(f"scene: {scene}")
                if objs:
                    parts.append(f"objects: {', '.join(objs)}")
                faces = faces_per_clip.get(int(cid))
                if faces:
                    parts.append(f"faces: {faces}")
            txt = "\n".join(parts) if parts else ""
            if txt:
                ax.text(
                    t,
                    y_center + height_y * 0.62,
                    txt,
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#333",
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="white", alpha=0.7, lw=0),
                    zorder=3,
                )

    # Nice ticks for time
    try:
        major = max(1, int(duration / 8))
        ticks = [int(x) for x in np.arange(0, duration + 0.5 * major, major)]
        ax.set_xticks(ticks)
    except Exception:
        pass

    ax.set_title("Memory Timeline (Diamond Frames with Semantic/Face Annotations)")
    fig.tight_layout()

    if out_path is None:
        plt.show()
        return None
    _ensure_dir(os.path.dirname(out_path) or ".")
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return out_path


def save_top_face_thumbs(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual/faces", max_faces: int = 3) -> List[str]:
    """导出最多 max_faces 张人脸缩略图到 out_dir，返回文件路径列表。"""
    _ensure_dir(out_dir)
    vg = ctx.get("vg")
    if vg is None:
        return []
    paths: List[str] = []
    # 收集所有 img 节点，取每个节点的第一张 contents（base64 图像）
    try:
        items = []
        for nid, node in (getattr(vg, "nodes", {}) or {}).items():
            if getattr(node, "type", None) != "img":
                continue
            md = dict(getattr(node, "metadata", {}) or {})
            imgs = list(md.get("contents") or [])
            if not imgs:
                continue
            items.append((int(nid), imgs[0]))
        # 仅取前 max_faces 个
        for nid, b64 in items[:max_faces]:
            raw = _decode_image_b64(b64)
            if not raw:
                continue
            try:
                from PIL import Image  # type: ignore
                from io import BytesIO
                im = Image.open(BytesIO(raw)).convert("RGB")
                fp = os.path.join(out_dir, f"face_{nid}.jpg")
                im.save(fp, format="JPEG", quality=90)
                paths.append(fp)
            except Exception:
                # fallback: dump raw bytes
                fp = os.path.join(out_dir, f"face_{nid}.bin")
                with open(fp, "wb") as f:
                    f.write(raw)
                paths.append(fp)
    except Exception:
        return paths
    return paths


# ------------------------- Interactive (PyVis / HTML) -------------------------

def _try_pyvis_render(nodes: List[Tuple[str, Dict[str, Any]]], edges: List[Tuple[str, str, str]], out_html: str) -> Optional[str]:
    """Render interactive graph with PyVis (vis.js). Returns html path or None."""
    try:
        from pyvis.network import Network  # type: ignore
    except Exception:
        return _write_vis_html(nodes, edges, out_html)
    net = Network(height="650px", width="100%", directed=True, notebook=False, bgcolor="#ffffff")
    # tuning for readability (valid JSON string)
    try:
        net.set_options(
            """
            {
              "physics": {
                "enabled": true,
                "solver": "barnesHut",
                "barnesHut": { "springLength": 140, "avoidOverlap": 0.2 },
                "stabilization": { "iterations": 50 }
              },
              "edges": { "smooth": { "type": "dynamic" }, "arrows": { "to": {"enabled": true, "scaleFactor": 0.7} } },
              "nodes": { "shape": "dot", "scaling": { "min": 8, "max": 28 } }
            }
            """
        )
    except Exception:
        # if options parsing fails, continue with defaults
        pass
    # color map and shapes
    colors = {
        "episodic": "#4e79a7",
        "semantic": "#59a14f",
        "img": "#e15759",
        "voice": "#f28e2b",
        "other": "#9c755f",
    }
    for nid, attrs in nodes:
        t = (attrs.get("type") or "other").lower()
        label = attrs.get("label") or str(nid)
        title = attrs.get("title") or label
        shape = "dot"
        image = attrs.get("image")
        if image:
            shape = "image"
        net.add_node(nid, label=label, title=title, color=colors.get(t, "#9c755f"), shape=shape, image=image)
    edge_colors = {
        "appears_in": "#4e79a7",
        "said_by": "#f28e2b",
        "temporal_next": "#7f7f7f",
        "located_in": "#59a14f",
        "describes": "#b07aa1",
        "co_occurs": "#76b7b2",
        "": "#9c9c9c",
    }
    for a, b, rel in edges:
        net.add_edge(a, b, color=edge_colors.get(rel, "#9c9c9c"), title=rel or "")
    _ensure_dir(os.path.dirname(out_html))
    try:
        net.show(out_html)
        return out_html
    except Exception:
        # PyVis runtime failed (likely jinja2 not installed). Fallback to plain vis-network HTML.
        return _write_vis_html(nodes, edges, out_html)


def _write_vis_html(nodes: List[Tuple[str, Dict[str, Any]]], edges: List[Tuple[str, str, str]], out_html: str) -> Optional[str]:
    """Minimal standalone vis-network HTML writer (no jinja2 needed).

    Requires network access to CDN when viewing the HTML. If offline, the HTML still opens
    but graph won't render. In that case, use the static PNG cell.
    """
    try:
        _ensure_dir(os.path.dirname(out_html))
        import json as _json
        def _node(nid: str, attrs: Dict[str, Any]) -> Dict[str, Any]:
            t = (attrs.get("type") or "other").lower()
            label = attrs.get("label") or nid
            image = attrs.get("image")
            color_map = {
                "episodic": "#4e79a7",
                "semantic": "#59a14f",
                "img": "#e15759",
                "voice": "#f28e2b",
                "other": "#9c755f",
            }
            d = {"id": nid, "label": label, "color": color_map.get(t, "#9c755f")}
            if image:
                d.update({"shape": "image", "image": image})
            else:
                d.update({"shape": "dot"})
            return d
        def _edge(a: str, b: str, rel: str) -> Dict[str, Any]:
            edge_colors = {
                "appears_in": "#4e79a7",
                "said_by": "#f28e2b",
                "temporal_next": "#7f7f7f",
                "located_in": "#59a14f",
                "describes": "#b07aa1",
                "co_occurs": "#76b7b2",
                "": "#9c9c9c",
            }
            return {"from": a, "to": b, "label": rel or "", "arrows": "to", "color": edge_colors.get(rel, "#9c9c9c")}

        node_list = [_node(nid, attrs) for nid, attrs in nodes]
        edge_list = [_edge(a, b, rel) for a, b, rel in edges]
        html = f"""
<!DOCTYPE html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\"/>
  <title>Graph</title>
  <script type=\"text/javascript\" src=\"https://unpkg.com/vis-network/standalone/umd/vis-network.min.js\"></script>
  <style> html, body, #mynetwork {{ height: 100%; margin: 0; padding: 0; }} </style>
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <link rel=\"preconnect\" href=\"https://unpkg.com\" />
  <link rel=\"dns-prefetch\" href=\"https://unpkg.com\" />
  <meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'self' 'unsafe-inline' data: https://unpkg.com https://cdnjs.cloudflare.com;\" />
  <meta http-equiv=\"Referrer-Policy\" content=\"no-referrer\" />
  <meta http-equiv=\"Permissions-Policy\" content=\"interest-cohort=()\" />
  <meta http-equiv=\"X-Content-Type-Options\" content=\"nosniff\" />
  <meta http-equiv=\"X-Frame-Options\" content=\"SAMEORIGIN\" />
  <meta http-equiv=\"X-XSS-Protection\" content=\"1; mode=block\" />
</head>
<body>
  <div id=\"mynetwork\"></div>
  <script>
    const nodes = new vis.DataSet({ _json_nodes });
    const edges = new vis.DataSet({ _json_edges });
    const container = document.getElementById('mynetwork');
    const data = {{ nodes: nodes, edges: edges }};
    const options = {{
      physics: {{ enabled: true, solver: 'barnesHut', barnesHut: {{ springLength: 140, avoidOverlap: 0.2 }}, stabilization: {{ iterations: 50 }} }},
      edges: {{ smooth: {{ type: 'dynamic' }}, arrows: {{ to: {{enabled: true, scaleFactor: 0.7}} }} }},
      nodes: {{ shape: 'dot', scaling: {{ min: 8, max: 28 }} }},
      interaction: {{ hover: true, zoomView: true, dragView: true }}
    }};
    new vis.Network(container, data, options);
  </script>
</body>
</html>
"""
        html = html.replace("{ _json_nodes }", _json.dumps(node_list))
        html = html.replace("{ _json_edges }", _json.dumps(edge_list))
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html)
        return out_html
    except Exception:
        return None


def visualize_vg_graph_interactive(ctx: Dict[str, Any], out_html: str = ".artifacts/visual/vg_graph.html", *, focus: str = "faces", max_nodes: int = 200) -> Optional[str]:
    """Interactive VG graph (PyVis). focus='faces' shows img节点及其邻接episodic子图。"""
    vg, nodes_info, edges_info = _collect_vg(ctx)
    if vg is None:
        return None
    # subgraph focus
    chosen_nodes: Dict[int, Dict[str, Any]] = {}
    if focus == "faces":
        face_ids = [nid for nid, info in nodes_info.items() if (info.get("type") == "img")]
        face_ids = face_ids[: max(1, min(6, len(face_ids)))]
        # 邻接点：与这些人脸直接相连的节点
        adj = set(face_ids)
        for (a, b, _rel) in edges_info:
            if a in face_ids or b in face_ids:
                adj.add(a); adj.add(b)
        for nid in adj:
            chosen_nodes[nid] = nodes_info[nid]
    else:
        # take first N
        for nid, info in list(nodes_info.items())[:max_nodes]:
            chosen_nodes[nid] = info
    # edges within chosen
    chosen_edges = [(a, b, rel) for (a, b, rel) in edges_info if a in chosen_nodes and b in chosen_nodes]
    # prepare pyvis nodes
    nodes_for_draw: List[Tuple[str, Dict[str, Any]]] = []
    for nid, info in chosen_nodes.items():
        label = f"{info.get('type','')}\n{nid}"
        nattrs = {"label": label, "type": info.get("type", "other")}
        # embed image for face nodes if available
        if info.get("type") == "img":
            # try to find first content from VG metadata
            try:
                node = getattr(vg, "nodes", {}).get(nid)
                imgs = list((getattr(node, "metadata", {}) or {}).get("contents") or [])
                if imgs:
                    nattrs["image"] = imgs[0] if imgs[0].startswith("data:image") else f"data:image/jpeg;base64,{imgs[0]}"
            except Exception:
                pass
        nodes_for_draw.append((str(nid), nattrs))
    edges_for_draw = [(str(a), str(b), rel) for (a, b, rel) in chosen_edges]
    return _try_pyvis_render(nodes_for_draw, edges_for_draw, out_html)


def visualize_memory_graph_interactive(ctx: Dict[str, Any], out_html: str = ".artifacts/visual/memory_graph.html", *, max_nodes: int = 200) -> Optional[str]:
    entries, edges = _collect_memory(ctx)
    if not entries:
        return None
    nodes_for_draw: List[Tuple[str, Dict[str, Any]]] = []
    # First pass: take up to max_nodes entries as nodes
    for i, e in enumerate(entries[:max_nodes]):
        nid = getattr(e, "id", f"tmp-{i}")
        ntype = "semantic" if e.kind == "semantic" and e.modality in ("text", "structured") else (
            "episodic" if e.kind == "episodic" else (
                "img" if e.modality == "image" else (
                    "voice" if e.modality == "audio" else "other"
                )
            )
        )
        label = f"{ntype}\n{i}"
        nodes_for_draw.append((nid, {"label": label, "type": ntype}))
    # Build a set of included node ids, then filter edges to avoid pyvis assertion
    id_set = set(n for n, _ in nodes_for_draw)
    edges_for_draw: List[Tuple[str, str, str]] = []
    for ed in edges:
        a = getattr(ed, "src_id", None)
        b = getattr(ed, "dst_id", None)
        if not a or not b:
            continue
        a = str(a); b = str(b)
        if a in id_set and b in id_set:
            edges_for_draw.append((a, b, getattr(ed, "rel_type", "") or ""))
    return _try_pyvis_render(nodes_for_draw, edges_for_draw, out_html)
