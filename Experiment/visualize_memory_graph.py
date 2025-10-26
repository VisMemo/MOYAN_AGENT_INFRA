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


def _try_draw_graphviz(nodes: List[Tuple[str, Dict[str, Any]]], edges: List[Tuple[str, str, str]], out_png: str, layout: str = "neato") -> Optional[str]:
    """Optimized graph rendering with Graphviz for better VG visualization.

    Layout options:
    - "neato": Force-directed (BEST for VG - natural clustering)
    - "fdp": Force-directed spring model (good for large graphs)
    - "dot": Hierarchical/layered (only for clear temporal sequences)
    - "circo": Circular layout (good for cyclic structures)
    - "twopi": Radial layout (good for tree-like structures)
    """
    try:
        import pygraphviz as pgv  # type: ignore
    except ImportError:
        return None

    try:
        G = pgv.AGraph(directed=True, strict=False)

        # Optimized graph attributes for cleaner appearance
        G.graph_attr.update(
            dpi="300",  # Higher DPI for better quality
            bgcolor="#fafafa",  # Light gray background
            splines="spline",  # Very smooth curved edges
            overlap="scale",  # Better overlap handling
            sep="+12",  # Tighter node separation
            nodesep="0.8",
            ranksep="1.2",
            fontname="Helvetica, Arial, sans-serif",
            fontsize="10",
            pad="1.0"  # Add padding around the graph
        )

        # Enhanced node attributes
        G.node_attr.update(
            shape="ellipse",
            style="filled,setlinewidth(1)",
            fontsize="9",
            fontname="Helvetica, Arial, sans-serif",
            height="0.6",
            width="1.0",
            margin="0.1"
        )

        # Enhanced edge attributes
        G.edge_attr.update(
            arrowsize="0.6",
            fontsize="7",
            fontname="Helvetica, Arial, sans-serif",
            penwidth="1.0"
        )

        # Modern color palette with better contrast
        node_colors = {
            "episodic": "#2E86AB",    # Blue - calm, primary
            "semantic": "#A23B72",    # Purple - knowledge
            "img": "#F18F01",         # Orange - faces/images
            "voice": "#C73E1D",       # Red - audio/voice
            "other": "#6C757D"        # Gray - neutral
        }

        # Font colors optimized for contrast
        node_font_colors = {
            "episodic": "white",
            "semantic": "white",
            "img": "black",
            "voice": "white",
            "other": "white"
        }

        edge_colors = {
            "appears_in": "#2E86AB",
            "temporal_next": "#95A99C",  # Muted green for time flow
            "said_by": "#C73E1D",
            "located_in": "#A23B72",
            "describes": "#5A8F7B",    # Teal for descriptions
            "co_occurs": "#F4A261",    # Light orange for co-occurrence
            "": "#CCCCCC"              # Light gray for unlabeled
        }

        # Node shapes by type for better visual distinction
        node_shapes = {
            "episodic": "ellipse",
            "semantic": "box",         # Rectangle for knowledge
            "img": "circle",           # Circle for faces
            "voice": "diamond",        # Diamond for audio
            "other": "ellipse"
        }

        # Add nodes with enhanced styling
        for nid, attrs in nodes:
            node_type = (attrs.get("type") or "other").lower()
            label = attrs.get("label", str(nid))

            # Truncate very long labels for better readability
            if len(label) > 20:
                label = label[:17] + "..."

            G.add_node(
                nid,
                label=label,
                fillcolor=node_colors.get(node_type, "#6C757D"),
                fontcolor=node_font_colors.get(node_type, "white"),
                shape=node_shapes.get(node_type, "ellipse"),
                penwidth="1.5"  # Add border for definition
            )

        # Add edges with enhanced styling
        for src, dst, rel in edges:
            edge_color = edge_colors.get(rel, "#CCCCCC")
            # Only show edge labels for important relationships
            show_label = rel and rel not in ["temporal_next", "appears_in"]

            G.add_edge(
                src, dst,
                label=rel if show_label else "",
                color=edge_color,
                fontcolor=edge_color,
                penwidth="1.5" if rel == "temporal_next" else "1.0"
            )

        # Apply layout and render with higher quality
        _ensure_dir(os.path.dirname(out_png))
        G.layout(prog=layout)
        G.draw(out_png, format='png')

        return out_png

    except Exception as e:
        # Silent fallback - will try matplotlib next
        return None


def visualize_vg_graph(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual", renderer: str = "graphviz", layout: str = "neato") -> Tuple[Optional[str], Dict[str, Any]]:
    """Render VG（VideoGraph）层图。返回 (png_path|None, stats)。

    Args:
        ctx: 上下文字典（包含 vg）
        out_dir: 输出目录
        renderer: 渲染引擎 ("graphviz"|"matplotlib"|"pil")
        layout: 布局算法 ("neato"|"fdp"|"dot"|"circo"|"twopi") - 仅 graphviz 支持
                neato 是 VG 的最佳选择，提供自然的聚类布局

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

    # 智能采样：优先保留重要节点
    chosen_nodes = _smart_node_sampling(nodes_info, edges_info, max_nodes=60)  # 减少到60个节点
    nid_set = set([nid for nid, _ in chosen_nodes])
    chosen_edges = [(a, b, rel) for (a, b, rel) in edges_info if a in nid_set and b in nid_set]

    # 优化的节点标签生成 - 使用新的有意义标签
    nodes_for_draw = []
    for nid, info in chosen_nodes:
        ntype = (info.get('type') or '').lower()
        contents = info.get('contents') or []
        ts = info.get('timestamp')

        label = _generate_meaningful_label(ntype, nid, contents, ts)
        nodes_for_draw.append((str(nid), {"label": label, "type": ntype}))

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


def _smart_node_sampling(nodes_info: Dict[int, Dict[str, Any]], edges_info: List[Tuple[int, int, str]], max_nodes: int = 60) -> List[Tuple[int, Dict[str, Any]]]:
    """智能节点采样，优先保留重要和连通的节点"""
    if len(nodes_info) <= max_nodes:
        return list(nodes_info.items())

    # 按节点类型分组
    by_type = {
        'img': [],      # 人脸节点 - 高优先级
        'semantic': [], # 语义节点 - 高优先级
        'episodic': [], # 事件节点 - 中优先级
        'voice': [],    # 语音节点 - 低优先级
        'other': []     # 其他节点 - 最低优先级
    }

    for nid, info in nodes_info.items():
        ntype = (info.get('type') or 'other').lower()
        if ntype not in by_type:
            ntype = 'other'
        by_type[ntype].append((nid, info))

    # 计算每个节点的连通度
    connectivity = {nid: 0 for nid, _ in nodes_info.items()}
    for a, b, _ in edges_info:
        connectivity[a] = connectivity.get(a, 0) + 1
        connectivity[b] = connectivity.get(b, 0) + 1

    # 在每个类型内按连通度排序
    for ntype in by_type:
        by_type[ntype].sort(key=lambda x: connectivity.get(x[0], 0), reverse=True)

    # 分配节点数量
    total_nodes = len(nodes_info)
    caps = {
        'img': min(len(by_type['img']), max(6, max_nodes // 10)),      # 最多6个人脸
        'semantic': min(len(by_type['semantic']), max(8, max_nodes // 8)), # 最多8个语义
        'episodic': min(len(by_type['episodic']), max_nodes // 2),     # 一半给事件
        'voice': min(len(by_type['voice']), max(3, max_nodes // 20)),   # 少量语音
        'other': 0  # 不包含其他节点
    }

    # 采样节点
    chosen = []
    remaining = max_nodes - sum(caps.values())

    for ntype in ['img', 'semantic', 'episodic', 'voice']:
        if ntype in by_type:
            to_take = min(caps[ntype], len(by_type[ntype]))
            chosen.extend(by_type[ntype][:to_take])

    # 如果还有剩余，从episodic中补充
    if remaining > 0 and len(by_type['episodic']) > caps['episodic']:
        extra = min(remaining, len(by_type['episodic']) - caps['episodic'])
        chosen.extend(by_type['episodic'][caps['episodic']:caps['episodic']+extra])

    return chosen


def _generate_clean_label(ntype: str, nid: int, contents: List, timestamp: Optional[float]) -> str:
    """生成清晰简洁的节点标签"""
    if ntype == 'semantic':
        if contents:
            # 取第一个词，截断到合理长度
            text = str(contents[0]).strip()
            words = text.split()[:3]  # 最多3个词
            label = ' '.join(words)
            return f"{label[:15]}" if len(label) > 15 else label
        return "semantic"

    elif ntype == 'episodic':
        try:
            if timestamp is not None:
                tstr = f"{float(timestamp):.1f}s"
                return f"E{tstr}"
            else:
                return f"E{nid}"
        except Exception:
            return f"E{nid}"

    elif ntype == 'img':
        return f"Face{nid}"

    elif ntype == 'voice':
        return f"Voice{nid}"

    else:
        return f"{ntype}{nid}"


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


# ========================== VG Timeline Visualizations ==========================

def _generate_meaningful_label(ntype: str, nid: int, contents: List, timestamp: Optional[float]) -> str:
    """生成有意义的节点标签，强调时间信息和语义内容"""
    if ntype == 'episodic':
        # 显示易读的时间格式，而不是冷冰冰的数字
        if timestamp is not None:
            try:
                minutes = int(float(timestamp) // 60)
                seconds = int(float(timestamp) % 60)
                return f"{minutes:02d}:{seconds:02d}"
            except (ValueError, TypeError):
                pass
        return f"Event{nid}"

    elif ntype == 'semantic':
        # 提取关键词，而不是简单截断
        if contents:
            text = str(contents[0]).strip()
            # 简单的关键词提取
            words = text.split()
            # 过滤停用词并取重要词汇
            important_words = [w for w in words if len(w) > 2 and w.lower() not in ['the', 'and', 'for', 'are', 'with', 'this', 'that', 'have']]
            if important_words:
                keywords = important_words[:2]  # 最多2个关键词
                return " | ".join(keywords).upper()  # 大写以示区分
        return "SEMANTIC"

    elif ntype == 'img':
        return f"👤{nid}"  # 用emoji让人脸更直观

    elif ntype == 'voice':
        return f"🎵{nid}"  # 用emoji区分语音

    else:
        return f"{ntype[:3]}{nid}"  # 缩写类型名


def visualize_vg_timeline(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual", *,
                          max_duration: float = 300.0) -> Tuple[Optional[str], Dict[str, Any]]:
    """专门的VG时间轴可视化：按时间展示多模态事件

    Args:
        ctx: 包含vg的上下文
        out_dir: 输出目录
        max_duration: 最大显示时长（秒），超过会被压缩

    Returns:
        (png_path, stats): 图片路径和统计信息
    """
    _ensure_dir(out_dir)
    vg, nodes_info, edges_info = _collect_vg(ctx)

    if vg is None or not nodes_info:
        return None, {"error": "No VG data found"}

    # 按时间排序所有有时间戳的节点
    time_nodes = []
    for nid, info in nodes_info.items():
        ts = info.get('timestamp')
        if ts is not None:
            try:
                time_nodes.append((int(nid), info, float(ts)))
            except (ValueError, TypeError):
                continue

    if not time_nodes:
        return None, {"error": "No timestamped nodes found"}

    # 按时间排序
    time_nodes.sort(key=lambda x: x[2])

    stats = {
        "total_nodes": len(nodes_info),
        "time_nodes": len(time_nodes),
        "time_range": [time_nodes[0][2], time_nodes[-1][2]] if time_nodes else [0, 0],
        "by_type": {},
        "visualization_type": "timeline"
    }

    # 统计各类型节点
    for _, info, _ in time_nodes:
        ntype = (info.get('type') or 'other').lower()
        stats["by_type"][ntype] = stats["by_type"].get(ntype, 0) + 1

    try:
        import matplotlib.pyplot as plt
        import matplotlib.patches as patches
        from datetime import timedelta

        fig, ax = plt.subplots(figsize=(16, 8))

        # 定义颜色和Y轴分层
        type_configs = {
            'episodic': {'color': '#2E86AB', 'y': 3.0, 'label': 'Events', 'marker': 'o'},
            'semantic': {'color': '#A23B72', 'y': 2.0, 'label': 'Semantic', 'marker': 's'},
            'img': {'color': '#F18F01', 'y': 1.0, 'label': 'Faces', 'marker': 'D'},
            'voice': {'color': '#C73E1D', 'y': 0.0, 'label': 'Voice', 'marker': '^'}
        }

        # 绘制时间轴基线
        ax.axhline(y=-0.5, color='#CCCCCC', linewidth=2, alpha=0.7)

        # 按类型分组绘制节点
        for ntype, config in type_configs.items():
            # 筛选该类型的节点
            type_nodes = [(nid, info, ts) for nid, info, ts in time_nodes
                         if (info.get('type') or '').lower() == ntype]

            if not type_nodes:
                continue

            times = [ts for _, _, ts in type_nodes]
            y_positions = [config['y']] * len(times)

            # 绘制节点
            ax.scatter(times, y_positions,
                      color=config['color'],
                      marker=config['marker'],
                      s=120, alpha=0.8,
                      label=config['label'],
                      edgecolors='white', linewidth=1,
                      zorder=3)

            # 为重要节点添加标签
            for nid, info, ts in type_nodes:
                # 只为前几个重要节点添加标签，避免拥挤
                if len(type_nodes) <= 10 or type_nodes.index((nid, info, ts)) < 5:
                    label = _generate_meaningful_label(ntype, nid, info.get('contents', []), ts)
                    ax.annotate(label, (ts, config['y']),
                              xytext=(5, 10), textcoords='offset points',
                              fontsize=8, alpha=0.8,
                              bbox=dict(boxstyle='round,pad=0.3',
                                       facecolor='white', alpha=0.7))

        # 绘制时间关系连线
        temporal_edges = [(a, b, rel) for a, b, rel in edges_info if rel == 'temporal_next']
        for src, dst, _ in temporal_edges:
            src_info = nodes_info.get(src)
            dst_info = nodes_info.get(dst)
            if src_info and dst_info:
                src_ts = src_info.get('timestamp')
                dst_ts = dst_info.get('timestamp')
                if src_ts is not None and dst_ts is not None:
                    try:
                        ax.arrow(float(src_ts), 1.5,
                               float(dst_ts) - float(src_ts), 0,
                               head_width=0.2, head_length=0.5,
                               fc='gray', ec='gray', alpha=0.5, zorder=1)
                    except (ValueError, TypeError):
                        continue

        # 设置坐标轴
        ax.set_xlabel('Time (seconds)', fontsize=12, fontweight='bold')
        ax.set_ylabel('Modalities', fontsize=12, fontweight='bold')
        ax.set_title('VideoGraph Timeline: Multi-modal Events Over Time',
                    fontsize=14, fontweight='bold', pad=20)

        # 设置Y轴标签
        ax.set_yticks([config['y'] for config in type_configs.values()])
        ax.set_yticklabels([config['label'] for config in type_configs.values()])

        # 设置X轴范围
        if time_nodes:
            min_time, max_time = time_nodes[0][2], time_nodes[-1][2]
            duration = max_time - min_time
            margin = max(duration * 0.05, 5.0)
            ax.set_xlim(max(0, min_time - margin), min_time + duration + margin)

        # 添加网格
        ax.grid(True, alpha=0.3, axis='x')
        ax.set_axisbelow(True)

        # 添加图例
        ax.legend(loc='upper right', framealpha=0.9)

        # 设置背景
        ax.set_facecolor('#FAFAFA')
        fig.patch.set_facecolor('white')

        plt.tight_layout()

        # 保存图片
        out_png = os.path.join(out_dir, "vg_timeline.png")
        plt.savefig(out_png, dpi=200, bbox_inches='tight', facecolor='white')
        plt.close()

        return out_png, stats

    except ImportError:
        # matplotlib不可用时的fallback
        out_png = os.path.join(out_dir, "vg_timeline_fallback.txt")
        with open(out_png, "w", encoding="utf-8") as f:
            f.write("VG Timeline Visualization\n")
            f.write("=" * 40 + "\n")
            for nid, info, ts in time_nodes:
                ntype = info.get('type', 'unknown')
                label = _generate_meaningful_label(ntype, nid, info.get('contents', []), ts)
                f.write(f"{ts:6.1f}s [{ntype:8}] {label}\n")
        return out_png, stats


def visualize_vg_modality_matrix(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual") -> Tuple[Optional[str], Dict[str, Any]]:
    """VG多模态关联矩阵：显示不同模态节点之间的关联强度

    这种可视化回答：哪些模态经常同时出现？关联强度如何？
    """
    _ensure_dir(out_dir)
    vg, nodes_info, edges_info = _collect_vg(ctx)

    if vg is None:
        return None, {"error": "No VG data found"}

    # 定义模态类型
    modalities = ['episodic', 'semantic', 'img', 'voice']

    # 统计模态间关联
    connection_matrix = {}
    for src_type in modalities:
        connection_matrix[src_type] = {}
        for dst_type in modalities:
            connection_matrix[src_type][dst_type] = 0

    # 统计连接
    for src, dst, rel in edges_info:
        src_info = nodes_info.get(src)
        dst_info = nodes_info.get(dst)

        if src_info and dst_info:
            src_type = (src_info.get('type') or 'other').lower()
            dst_type = (dst_info.get('type') or 'other').lower()

            if src_type in modalities and dst_type in modalities:
                connection_matrix[src_type][dst_type] += 1

    stats = {
        "connection_matrix": connection_matrix,
        "total_connections": len(edges_info),
        "visualization_type": "modality_matrix"
    }

    try:
        import matplotlib.pyplot as plt
        import numpy as np

        # 创建矩阵数据
        matrix_data = np.array([[connection_matrix[src][dst] for dst in modalities]
                               for src in modalities])

        fig, ax = plt.subplots(figsize=(10, 8))

        # 热力图
        im = ax.imshow(matrix_data, cmap='YlOrRd', aspect='auto')

        # 设置坐标轴
        ax.set_xticks(range(len(modalities)))
        ax.set_yticks(range(len(modalities)))
        ax.set_xticklabels(modalities, rotation=45, ha='right')
        ax.set_yticklabels(modalities)

        # 添加数值标签
        for i in range(len(modalities)):
            for j in range(len(modalities)):
                text = ax.text(j, i, matrix_data[i, j],
                             ha="center", va="center", color="black",
                             fontweight='bold' if matrix_data[i, j] > 0 else 'normal')

        ax.set_title('VG Modality Connection Matrix\n(Which modalities appear together?)',
                    fontsize=14, fontweight='bold', pad=20)

        # 添加颜色条
        cbar = plt.colorbar(im, ax=ax)
        cbar.set_label('Number of Connections', rotation=270, labelpad=20)

        plt.tight_layout()

        # 保存图片
        out_png = os.path.join(out_dir, "vg_modality_matrix.png")
        plt.savefig(out_png, dpi=150, bbox_inches='tight')
        plt.close()

        return out_png, stats

    except ImportError:
        # matplotlib不可用时的fallback
        out_png = os.path.join(out_dir, "vg_modality_matrix.txt")
        with open(out_png, "w", encoding="utf-8") as f:
            f.write("VG Modality Connection Matrix\n")
            f.write("=" * 30 + "\n")
            f.write("         " + "  ".join(f"{m:>8}" for m in modalities) + "\n")
            for src_type in modalities:
                f.write(f"{src_type:>8}: " + "  ".join(f"{connection_matrix[src_type][dst]:>8}"
                                                        for dst in modalities) + "\n")
        return out_png, stats


def analyze_vg_quality(ctx: Dict[str, Any], out_dir: str = ".artifacts/visual") -> Dict[str, Any]:
    """分析VG构建质量，提供可解释的质量指标

    这个函数回答：我们的记忆系统构建得好吗？有什么问题？

    Returns:
        quality_report: 包含各种质量指标的字典
    """
    _ensure_dir(out_dir)
    vg, nodes_info, edges_info = _collect_vg(ctx)

    if vg is None:
        return {"error": "No VG data found"}

    # 1. 时间覆盖率分析
    time_nodes = [(nid, info) for nid, info in nodes_info.items()
                 if info.get('timestamp') is not None]

    temporal_coverage = {"total_nodes": len(nodes_info), "time_nodes": len(time_nodes)}

    if time_nodes:
        timestamps = [float(info['timestamp']) for _, info in time_nodes]
        min_time, max_time = min(timestamps), max(timestamps)
        duration = max_time - min_time

        temporal_coverage.update({
            "time_range": [min_time, max_time],
            "duration": duration,
            "time_density": len(time_nodes) / max(duration, 1.0),  # 节点/秒
            "temporal_gaps": _find_temporal_gaps(timestamps)
        })

    # 2. 多模态平衡分析
    modality_stats = {}
    for nid, info in nodes_info.items():
        ntype = info.get('type', 'other').lower()
        modality_stats[ntype] = modality_stats.get(ntype, 0) + 1

    # 计算模态平衡度（越接近1越平衡）
    if len(modality_stats) > 1:
        modal_counts = list(modality_stats.values())
        expected_per_modality = len(nodes_info) / len(modality_stats)
        balance_score = min(modal_counts) / max(expected_per_modality, 1)
    else:
        balance_score = 0.0

    # 3. 连接密度分析
    total_possible_edges = len(nodes_info) * (len(nodes_info) - 1) / 2
    connection_density = len(edges_info) / max(total_possible_edges, 1)

    # 按关系类型分析连接
    edge_type_stats = {}
    for _, _, rel in edges_info:
        edge_type_stats[rel] = edge_type_stats.get(rel, 0) + 1

    # 4. 语义丰富度分析
    semantic_nodes = [(nid, info) for nid, info in nodes_info.items()
                      if info.get('type') == 'semantic']

    semantic_richness = {
        "semantic_nodes": len(semantic_nodes),
        "avg_content_length": 0,
        "keyword_diversity": set()
    }

    if semantic_nodes:
        total_length = 0
        for _, info in semantic_nodes:
            contents = info.get('contents') or []
            if contents:
                text = str(contents[0])
                total_length += len(text)
                # 简单的关键词提取
                words = set(w.lower() for w in text.split() if len(w) > 3)
                semantic_richness["keyword_diversity"].update(words)

        semantic_richness["avg_content_length"] = total_length / len(semantic_nodes)
        semantic_richness["keyword_diversity"] = len(semantic_richness["keyword_diversity"])

    # 5. 整体质量评分
    quality_scores = {
        "temporal_coverage": min(temporal_coverage.get("time_density", 0) / 2.0, 1.0),  # 假设理想密度是2节点/秒
        "modality_balance": balance_score,
        "connection_quality": min(connection_density * 10, 1.0),  # 假设理想密度是0.1
        "semantic_richness": min(semantic_richness["keyword_diversity"] / 50, 1.0)
    }

    overall_quality = sum(quality_scores.values()) / len(quality_scores)

    # 质量等级评估
    if overall_quality >= 0.8:
        quality_grade = "Excellent"
    elif overall_quality >= 0.6:
        quality_grade = "Good"
    elif overall_quality >= 0.4:
        quality_grade = "Fair"
    else:
        quality_grade = "Poor"

    quality_report = {
        "overall_quality": overall_quality,
        "quality_grade": quality_grade,
        "quality_scores": quality_scores,
        "temporal_coverage": temporal_coverage,
        "modality_balance": {
            "stats": modality_stats,
            "balance_score": balance_score
        },
        "connection_analysis": {
            "density": connection_density,
            "total_edges": len(edges_info),
            "edge_types": edge_type_stats
        },
        "semantic_analysis": semantic_richness,
        "recommendations": _generate_quality_recommendations(quality_report)
    }

    # 保存质量报告
    report_path = os.path.join(out_dir, "vg_quality_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(quality_report, f, ensure_ascii=False, indent=2)

    return quality_report


def _find_temporal_gaps(timestamps: List[float], gap_threshold: float = 5.0) -> List[Dict[str, float]]:
    """发现时间轴上的空白间隙"""
    if len(timestamps) < 2:
        return []

    sorted_ts = sorted(timestamps)
    gaps = []

    for i in range(len(sorted_ts) - 1):
        gap = sorted_ts[i + 1] - sorted_ts[i]
        if gap > gap_threshold:
            gaps.append({
                "start": sorted_ts[i],
                "end": sorted_ts[i + 1],
                "duration": gap
            })

    return gaps


def _generate_quality_recommendations(quality_report: Dict[str, Any]) -> List[str]:
    """基于质量分析生成改进建议"""
    recommendations = []

    # 时间覆盖率建议
    time_density = quality_report["quality_scores"]["temporal_coverage"]
    if time_density < 0.5:
        recommendations.append("⏰ 时间密度过低：考虑增加更多时间戳节点或调整采样频率")

    # 模态平衡建议
    balance_score = quality_report["modality_balance"]["balance_score"]
    if balance_score < 0.3:
        recommendations.append("⚖️ 模态不平衡：某些模态（如人脸、语音）可能被过度或不足采样")

    # 连接质量建议
    connection_density = quality_report["connection_analysis"]["density"]
    if connection_density < 0.05:
        recommendations.append("🔗 连接稀疏：考虑增强节点间的关系检测")
    elif connection_density > 0.2:
        recommendations.append("🕸️ 连接过密：可能存在噪声连接，考虑提高连接阈值")

    # 语义丰富度建议
    keyword_diversity = quality_report["semantic_analysis"]["keyword_diversity"]
    if keyword_diversity < 10:
        recommendations.append("📝 语义多样性不足：考虑改进语义提取算法")

    if not recommendations:
        recommendations.append("✅ VG质量良好：各项指标都在合理范围内")

    return recommendations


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
