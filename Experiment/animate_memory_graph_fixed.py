#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🧠 Memory Graph Growth Animator (稳定布局 + 视频帧 + YOLO 标签) — Simple v2

目标：
1) 解决“空白帧/抖动”问题：对完整图做一次布局，固定 pos 与画布尺寸，逐帧仅控制显隐；
2) 按时间顺序逐步加入「节点和边」，每帧高亮新加入节点；
3) 在每一帧底部拼接一帧「视频画面」：从 /Users/zhaoxiang/Downloads/living_room_01.mp4 取对应时间的画面；
4) 在视频帧上叠加 YOLO 物体检测标签（若模型可用）。

依赖（推荐安装）：
- graphviz (Python 包) + 系统 Graphviz 可执行文件
- pillow
- imageio
- opencv-python
- ultralytics  (可选，用于 YOLO；未安装时会自动降级跳过检测)

运行：
  python Experiment/animate_memory_graph_simple.py \
     Experiment/.artifacts/visual/memory_graph_full.json \
     --video /Users/zhaoxiang/Downloads/living_room_01.mp4 \
     --out Experiment/.artifacts/visual/anim_memory_simple1

注意：
- 本脚本不修改你的原始可视化逻辑，只是“先布局、后显隐”的动画管线。
"""

import os
import re
import cv2
import json
import math
import numpy as np
from io import BytesIO
from typing import Dict, List, Tuple, Any, Optional
from collections import defaultdict

# --- graphviz (必须) ---
try:
    import graphviz
    from graphviz import Source
except Exception as e:
    print("❌ 需要安装 graphviz（Python 包）且本机需安装 Graphviz 可执行文件")
    print("   pip install graphviz   并确保系统已安装 Graphviz: https://graphviz.org/download/")
    raise

# --- pillow / imageio (推荐) ---
try:
    from PIL import Image, ImageDraw, ImageFont
    Image.MAX_IMAGE_PIXELS = None
except Exception:
    Image = None
try:
    import imageio.v3 as iio
except Exception:
    iio = None

# --- YOLO (可选) ---
_YOLO_MODEL = None
def get_yolo_model():
    """按需加载 ultralytics YOLO，失败则返回 None。"""
    global _YOLO_MODEL
    if _YOLO_MODEL is not None:
        return _YOLO_MODEL
    try:
        from ultralytics import YOLO
        model_name = os.getenv("MEMA_YOLO_MODEL", "yolov8n.pt")
        print(f"🔧 加载 YOLO 模型: {model_name}")
        _YOLO_MODEL = YOLO(model_name)
        print("✅ YOLO 模型加载成功")
        return _YOLO_MODEL
    except Exception as e:
        print(f"⚠️ YOLO 模型不可用，将跳过检测：{e}")
        return None

def detect_objects(frame_bgr: np.ndarray, model, conf: float = 0.35) -> List[Dict[str, Any]]:
    """对单帧 BGR 图像执行 YOLO 检测，返回检测列表。"""
    if frame_bgr is None or model is None:
        return []
    try:
        results = model.predict(frame_bgr, conf=conf, verbose=False)
        if not results:
            return []
        res = results[0]
        names = getattr(model, "names", {})
        dets = []
        if hasattr(res, "boxes") and res.boxes is not None:
            boxes = res.boxes
            xyxy = boxes.xyxy.cpu().numpy() if hasattr(boxes, "xyxy") else []
            cls_ = boxes.cls.cpu().numpy() if hasattr(boxes, "cls") else []
            conf_ = boxes.conf.cpu().numpy() if hasattr(boxes, "conf") else []
            for (x1, y1, x2, y2), ci, cf in zip(xyxy, cls_, conf_):
                dets.append({
                    "bbox": [float(x1), float(y1), float(x2), float(y2)],
                    "class": names.get(int(ci), f"class_{int(ci)}"),
                    "confidence": float(cf)
                })
        return dets
    except Exception as e:
        print(f"⚠️ YOLO 检测失败：{e}")
        return []

# -------------------- 工具函数 --------------------

def _ensure_dir(p: str) -> str:
    os.makedirs(p, exist_ok=True)
    return p

def _clean_label(label: str) -> str:
    """保留中英数字与常见符号，截断长度，避免 Graphviz 字体异常。"""
    if not label:
        return "node"
    cleaned = re.sub(r'[^\w\s\-\u4e00-\u9fff:，。,.|/]', '', str(label))
    cleaned = cleaned.strip()
    if len(cleaned) > 24:
        cleaned = cleaned[:21] + "..."
    return cleaned or "node"

def _parse_time_value(x) -> Optional[float]:
    """解析 timestamp：支持 float/int，'mm:ss'，'hh:mm:ss'，'1200ms' 等。"""
    if x is None:
        return None
    try:
        if isinstance(x, (int, float)):
            return float(x)
        s = str(x).strip()
        # 1200ms / 1200 ms
        ms = re.fullmatch(r'(\d+(?:\.\d+)?)\s*ms', s, flags=re.IGNORECASE)
        if ms:
            return float(ms.group(1)) / 1000.0
        # hh:mm:ss / mm:ss
        if ":" in s:
            parts = s.split(":")
            parts = [float(p) for p in parts]
            if len(parts) == 3:
                h, m, sec = parts
                return h*3600 + m*60 + sec
            if len(parts) == 2:
                m, sec = parts
                return m*60 + sec
        # 常规数值字符串
        return float(s)
    except Exception:
        return None

# -------------------- 数据抽取 --------------------

def extract_from_json(json_path: str) -> Tuple[List[Dict], List[Dict]]:
    """
    从 JSON 提取节点与边，并尽可能获取时间戳：
    - 节点时间：metadata.timestamp 或 start/time/ts 等，回退为 id 中的数字序。
    - 边时间：edge.timestamp / start；否则取 max(u_ts, v_ts)。
    """
    if not os.path.exists(json_path):
        print(f"❌ 文件不存在: {json_path}")
        return [], []

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_nodes = data.get("nodes") or data.get("entries") or []
    raw_edges = data.get("edges") or []

    nodes: List[Dict] = []
    id2time: Dict[str, Optional[float]] = {}

    for n in raw_nodes:
        nid = str(n.get("id") or n.get("uuid") or n.get("entry_id"))
        raw_type = str(n.get("type") or n.get("kind") or "semantic")
        modality = str(n.get("modality") or "")

        # 类型映射
        if raw_type == "semantic" and modality in ("text", "structured"):
            ntype = "semantic"
        elif raw_type == "episodic":
            ntype = "episodic"
        elif modality == "image":
            ntype = "img"
        elif modality == "audio":
            ntype = "voice"
        else:
            ntype = "other"

        # 标签
        label = None
        contents = n.get("contents")
        md = n.get("metadata") or {}

        if ntype == "semantic" and contents:
            text = str(contents[0]).strip()
            label = " ".join(text.split()[:4])
        elif ntype == "episodic":
            t = _parse_time_value(md.get("timestamp") or md.get("start"))
            if t is not None:
                mm = int(t // 60); ss = int(t % 60)
                label = f"{mm:02d}:{ss:02d}"
            else:
                label = "episodic"
        elif ntype == "img":
            label = "face"
        elif ntype == "voice":
            label = "voice"
        else:
            label = ntype

        label = _clean_label(label)

        # 时间
        tsec = None
        # 先看 metadata
        for k in ("timestamp", "time", "start", "ts", "sec"):
            tsec = _parse_time_value(md.get(k))
            if tsec is not None:
                break
        # 再看顶层
        if tsec is None:
            for k in ("timestamp", "time", "start"):
                tsec = _parse_time_value(n.get(k))
                if tsec is not None:
                    break
        # 最后回退：id 中的数字
        if tsec is None:
            m = re.search(r'(\d+)', nid)
            tsec = float(m.group(1)) if m else None

        id2time[nid] = tsec
        nodes.append(dict(id=nid, type=ntype, label=label, ts=tsec))

    # 边
    edges: List[Dict] = []
    for e in raw_edges:
        u = str(e.get("source") or e.get("src_id") or e.get("u"))
        v = str(e.get("target") or e.get("dst_id") or e.get("v"))
        if not u or not v:
            continue
        rel = str(e.get("rel_type") or e.get("rel") or "")
        # 边的时间
        et = None
        for k in ("timestamp", "time", "start"):
            et = _parse_time_value(e.get(k))
            if et is not None:
                break
        if et is None:
            # 用两端节点时间的最大值作为边出现时间
            ut = id2time.get(u); vt = id2time.get(v)
            if ut is not None or vt is not None:
                et = max(ut or 0.0, vt or 0.0)
        edges.append(dict(u=u, v=v, rel=rel, ts=et))

    print(f"✅ 提取: {len(nodes)} 节点, {len(edges)} 条边")
    nodes, edges = normalize_timestamps(nodes, edges)
    # 调试：统计时间范围
    _nts = [n["ts"] for n in nodes]
    print(f"⏱️ 节点时间范围: min={min(_nts):.1f}, max={max(_nts):.1f}, 无时间节点已顺序补齐")
    return nodes, edges

# ==================== 新增：分别解析 memory graph 与 vg graph，并做融合 ====================

def extract_memory_json(json_path: str) -> Tuple[List[Dict], List[Dict]]:
    """更贴合 memory_graph_full.json 的解析：
    - label 优先取 metadata.contents_snippet[0]（如 person/couch/tv/livingroom 等）；
    - 时间优先取 metadata.timestamp / frame_id（按秒），其次取顶层 timestamp；
    - type 维持为原始的 'semantic' / 'img' 等。
    """
    if not os.path.exists(json_path):
        print(f"❌ 文件不存在: {json_path}")
        return [], []
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_nodes = data.get("nodes") or data.get("entries") or []
    raw_edges = data.get("edges") or []

    nodes: List[Dict] = []
    id2time: Dict[str, Optional[float]] = {}

    for n in raw_nodes:
        nid = str(n.get("id") if n.get("id") is not None else n.get("uuid") or n.get("entry_id"))
        ntype = str(n.get("type") or n.get("kind") or "semantic")
        md = n.get("metadata") or {}
        # 语义 label：优先 contents_snippet
        label = None
        cs = md.get("contents_snippet")
        if isinstance(cs, list) and cs:
            label = str(cs[0]).strip()
        elif n.get("contents"):
            c = n.get("contents")
            if isinstance(c, list) and c:
                label = str(c[0]).strip()
        if not label:
            label = ntype
        label = _clean_label(label)
        # 时间：metadata.timestamp 或 frame_id（当作秒）
        tsec = None
        for k in ("timestamp", "time", "start", "ts"):  # metadata 优先
            tsec = _parse_time_value(md.get(k))
            if tsec is not None:
                break
        if tsec is None and md.get("frame_id") is not None:
            try:
                tsec = float(md.get("frame_id"))
            except Exception:
                tsec = None
        if tsec is None:
            for k in ("timestamp", "time", "start"):
                tsec = _parse_time_value(n.get(k))
                if tsec is not None:
                    break
        id2time[nid] = tsec
        nodes.append(dict(id=nid, type=ntype, label=label, ts=tsec))

    edges: List[Dict] = []
    for e in raw_edges:
        u = str(e.get("source") or e.get("src_id") or e.get("u"))
        v = str(e.get("target") or e.get("dst_id") or e.get("v"))
        if not u or not v:
            continue
        et = None
        for k in ("timestamp", "time", "start"):
            et = _parse_time_value(e.get(k))
            if et is not None:
                break
        if et is None:
            ut = id2time.get(u); vt = id2time.get(v)
            if ut is not None or vt is not None:
                et = max(ut or 0.0, vt or 0.0)
        rel = str(e.get("rel_type") or e.get("rel") or "")
        edges.append(dict(u=u, v=v, rel=rel, ts=et))

    nodes, edges = normalize_timestamps(nodes, edges)
    return nodes, edges


def extract_vg_json(json_path: str) -> Tuple[List[Dict], List[Dict]]:
    """解析 vg_graph_full.json：
    - 生成类型为 'episodic' 的节点（时间/空间锚点），label 为 mm:ss 或 frame 名；
    - 临近节点间补一条 temporal_next 边，确保拓扑连通，利于稳定布局。
    """
    if not os.path.exists(json_path):
        print(f"⚠️ 找不到 vg graph: {json_path}")
        return [], []
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_nodes = data.get("nodes") or data.get("entries") or []
    raw_edges = data.get("edges") or []

    nodes: List[Dict] = []
    id2ts: Dict[str, Optional[float]] = {}

    for n in raw_nodes:
        nid = str(n.get("id") if n.get("id") is not None else n.get("uuid") or n.get("entry_id"))
        md = n.get("metadata") or {}
        # 时间字段
        tsec = None
        for k in ("timestamp", "time", "start", "ts"):
            tsec = _parse_time_value(md.get(k))
            if tsec is not None:
                break
        if tsec is None:
            for k in ("timestamp", "time", "start", "ts"):
                tsec = _parse_time_value(n.get(k))
                if tsec is not None:
                    break
        # label：可读时间
        if tsec is not None:
            mm = int(tsec // 60); ss = int(tsec % 60)
            label = f"{mm:02d}:{ss:02d}"
        else:
            label = _clean_label((md.get("place") or n.get("label") or "scene"))
        nodes.append(dict(id=f"vg_{nid}", type="episodic", label=label, ts=tsec))
        id2ts[f"vg_{nid}"] = tsec

    # 原始边（如果存在）
    edges: List[Dict] = []
    for e in raw_edges:
        u = str(e.get("source") or e.get("src_id") or e.get("u"))
        v = str(e.get("target") or e.get("dst_id") or e.get("v"))
        if not u or not v:
            continue
        u = f"vg_{u}"; v = f"vg_{v}"
        ut = id2ts.get(u); vt = id2ts.get(v)
        et = _parse_time_value(e.get("timestamp") or e.get("time") or e.get("start"))
        if et is None:
            et = max(ut or 0.0, vt or 0.0)
        edges.append(dict(u=u, v=v, rel=str(e.get("rel_type") or e.get("rel") or ""), ts=et))

    # 按时间对 vg 节点排序并补 temporal_next 边
    ordered = sorted([n for n in nodes if isinstance(n.get("ts"), (int, float))], key=lambda x: x["ts"])
    for a, b in zip(ordered, ordered[1:]):
        et = max(a.get("ts") or 0.0, b.get("ts") or 0.0)
        edges.append(dict(u=a["id"], v=b["id"], rel="temporal_next", ts=et))

    nodes, edges = normalize_timestamps(nodes, edges)
    return nodes, edges


def combine_graphs(memory_nodes: List[Dict], memory_edges: List[Dict], vg_nodes: List[Dict], vg_edges: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """将 memory graph 和 vg graph 融合为一个大图：
    - 保留原有边；
    - 为每个 memory 节点连接一条 appears_in → 最近时间的 vg 节点；
    - vg 节点之间已有 temporal_next 边，保证连通与稳定布局；
    - 重新归一化时间戳，保证边 ts ≥ 两端节点 ts。
    """
    nodes = list(memory_nodes) + list(vg_nodes)
    edges = list(memory_edges) + list(vg_edges)

    # 构建按时间排序的 vg 列表，便于寻找最近锚点
    vg_sorted = sorted([vn for vn in vg_nodes if isinstance(vn.get("ts"), (int, float))], key=lambda x: x["ts"])
    vg_times = [vn["ts"] for vn in vg_sorted]

    def nearest_vg_id(t: Optional[float]) -> Optional[str]:
        if not vg_sorted:
            return None
        if t is None:
            # 无时间：用最早的 vg 节点
            return vg_sorted[0]["id"]
        # 二分找最近
        import bisect
        idx = bisect.bisect_left(vg_times, t)
        if idx <= 0:
            return vg_sorted[0]["id"]
        if idx >= len(vg_times):
            return vg_sorted[-1]["id"]
        # 比较前后哪个更近
        before = vg_sorted[idx-1]
        after = vg_sorted[idx]
        if abs((before["ts"] or 0) - t) <= abs((after["ts"] or 0) - t):
            return before["id"]
        else:
            return after["id"]

    # 为每个 memory 节点挂接到最近的 vg 时间锚
    for mn in memory_nodes:
        vg_id = nearest_vg_id(mn.get("ts"))
        if vg_id is None:
            continue
        et = max(float(mn.get("ts") or 0.0), float([v for v in vg_nodes if v["id"] == vg_id][0].get("ts") or 0.0))
        edges.append(dict(u=str(mn["id"]), v=str(vg_id), rel="appears_in", ts=et))

    # 统一时间戳
    nodes, edges = normalize_timestamps(nodes, edges)
    return nodes, edges

# -------------------- 时间戳归一化辅助 --------------------
def _bfs_order(nodes: List[Dict], edges: List[Dict]) -> List[str]:
    """Return a BFS order starting from highest-degree node; covers all components."""
    adj = {n["id"]: [] for n in nodes}
    for e in edges:
        u, v = e["u"], e["v"]
        if u in adj and v in adj:
            adj[u].append(v); adj[v].append(u)
    # pick start as highest degree
    starts = sorted(adj.keys(), key=lambda k: (-len(adj[k]), k))
    order, seen = [], set()
    from collections import deque
    for s in starts:
        if s in seen: 
            continue
        q = deque([s]); seen.add(s)
        while q:
            u = q.popleft()
            order.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v); q.append(v)
    return order

def normalize_timestamps(nodes: List[Dict], edges: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """
    Ensure every node has a monotonically non-decreasing 'ts'.
    - Nodes with missing ts are assigned increasing times after existing max ts (or starting at 0 if none),
      using a BFS order for stability.
    - Edge ts are set to >= max(ts[u], ts[v]).
    """
    # collect node times
    have_ts = [n for n in nodes if isinstance(n.get("ts"), (int, float))]
    max_ts = max([n["ts"] for n in have_ts], default=None)
    # step: distribute missing nodes with +1 increments
    if max_ts is None:
        next_ts = 0.0
    else:
        next_ts = float(max_ts) + 1.0

    id2node = {n["id"]: n for n in nodes}
    missing = [n for n in nodes if not isinstance(n.get("ts"), (int, float))]
    if missing:
        order = _bfs_order(nodes, edges)
        # keep only those in missing, preserve BFS order
        order = [nid for nid in order if nid in {m["id"] for m in missing}]
        for nid in order:
            id2node[nid]["ts"] = next_ts
            next_ts += 1.0
        # any leftover (shouldn't happen), append too
        for n in missing:
            if not isinstance(n.get("ts"), (int, float)):
                id2node[n["id"]]["ts"] = next_ts
                next_ts += 1.0

    # edges: ts >= max(u_ts, v_ts)
    id2ts = {n["id"]: float(n.get("ts") or 0.0) for n in nodes}
    for e in edges:
        ut = id2ts.get(e["u"]); vt = id2ts.get(e["v"])
        base = max(ut if ut is not None else 0.0, vt if vt is not None else 0.0)
        if not isinstance(e.get("ts"), (int, float)) or float(e["ts"]) < base:
            e["ts"] = base
    return nodes, edges

# -------------------- 布局（一次性） --------------------

def compute_positions_and_canvas(nodes: List[Dict], edges: List[Dict], engine: str = "neato"):
    """
    用完整图做一次布局，解析 plain 输出：
      - pos: {node_id: (x, y)}（单位：英寸）
      - size: (W, H)（单位：英寸）
    """
    Dig = graphviz.Graph  # 无向（绝大多数记忆图为无向）
    g = Dig("G", engine=engine)
    g.attr(overlap="false", splines="spline", outputorder="edgesfirst", fontname="Helvetica")

    for n in nodes:
        g.node(n["id"], label=n.get("label", n["id"]))
    for e in edges:
        g.edge(e["u"], e["v"])

    plain = Source(g.source, engine=engine).pipe(format="plain").decode("utf-8", "ignore")

    pos, width, height = {}, None, None
    for line in plain.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "graph":
            # graph scale width height
            nums = [float(x) for x in parts[1:] if re.fullmatch(r'\d+(?:\.\d+)?', x)]
            if len(nums) >= 2:
                width, height = nums[-2], nums[-1]
        elif parts[0] == "node" and len(parts) >= 4:
            name, x, y = parts[1], float(parts[2]), float(parts[3])
            pos[name] = (x, y)
    if width is None or height is None:
        if pos:
            xs, ys = zip(*pos.values())
            width, height = max(xs) - min(xs) + 1.0, max(ys) - min(ys) + 1.0
        else:
            width, height = 16.0, 9.0
    return pos, (width, height)

# -------------------- 渲染单帧（固定布局） --------------------

PALETTE = {
    "episodic": dict(shape="ellipse", fill="#2E86AB", font="white"),
    "semantic": dict(shape="box",     fill="#A23B72", font="white"),
    "img":      dict(shape="circle",  fill="#F18F01", font="black"),
    "voice":    dict(shape="diamond", fill="#C73E1D", font="white"),
    "other":    dict(shape="ellipse", fill="#6C757D", font="white"),
}

EDGE_COLORS = {
    "appears_in": "#2E86AB",
    "temporal_next": "#95A99C",
    "said_by": "#C73E1D",
    "located_in": "#A23B72",
    "describes": "#5A8F7B",
    "co_occurs": "#F4A261",
    "": "#B0B0B0"
}

# ---- 新增: 布局缩放辅助函数 ----
def _scaled_positions(
    fixed_pos: Dict[str, Tuple[float, float]],
    target_w_in: float,
    target_h_in: float,
    pad_in: float = 0.3
) -> Dict[str, Tuple[float, float]]:
    """
    把原始布局坐标线性缩放/平移到目标画布尺寸（英寸）内，保留相对结构，避免被裁剪或生成超大图。
    """
    if not fixed_pos:
        return {}

    xs = [p[0] for p in fixed_pos.values()]
    ys = [p[1] for p in fixed_pos.values()]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    w = max(1e-6, maxx - minx)
    h = max(1e-6, maxy - miny)

    # 可用绘制区域（去掉内边距）
    avail_w = max(1e-6, target_w_in - 2 * pad_in)
    avail_h = max(1e-6, target_h_in - 2 * pad_in)
    s = min(avail_w / w, avail_h / h)

    scaled = {}
    for nid, (x, y) in fixed_pos.items():
        nx = (x - minx) * s + pad_in
        ny = (y - miny) * s + pad_in
        scaled[nid] = (nx, ny)
    return scaled

def render_graph_frame_image(
    nodes: List[Dict],
    edges: List[Dict],
    fixed_pos: Dict[str, Tuple[float, float]],
    canvas_size_in: Tuple[float, float],
    visible_nodes: set,
    visible_edges_idx: set,
    new_nodes: set,
    engine: str = "neato",
    dpi: int = 180
):
    """
    使用**固定布局**渲染一帧，并直接返回 PIL.Image（不落盘）。
    关键点：
      - 只在这里“显隐”节点与边，不再让 Graphviz 重新布局；
      - 使用 compute_positions_and_canvas 计算出的 fixed_pos 和画布尺寸，
        通过线性缩放 `_scaled_positions` 映射到目标画布；
      - 每个节点设置 `pos="x,y!"` + `pin="true"`，彻底锁死坐标；
      - 画布 `size` 使用目标尺寸，而不是常量 10.667x6.0，避免第二帧开始的“整体被压缩”。
    """
    # 依据原始布局比例确定目标画布尺寸（英寸）
    W0, H0 = canvas_size_in
    if W0 <= 0 or H0 <= 0:
        W0, H0 = 12.0, 7.0
    ratio = max(0.1, min(10.0, W0 / H0))
    max_w, max_h = 13.0, 8.0
    base_w = 12.0
    base_h = base_w / ratio
    if base_h > max_h:
        base_h = max_h
        base_w = base_h * ratio
    target_w_in, target_h_in = base_w, base_h

    # 缩放 pos 到目标画布范围（单位：英寸）
    pos_scaled = _scaled_positions(fixed_pos, target_w_in, target_h_in, pad_in=0.3)

    # 动态节点尺寸（可见越多越小）
    vis_n = max(1, len(visible_nodes))
    if vis_n <= 30:
        node_w, node_h = 0.90, 0.72
    elif vis_n <= 100:
        node_w, node_h = 0.70, 0.56
    elif vis_n <= 200:
        node_w, node_h = 0.52, 0.42
    else:
        node_w, node_h = 0.40, 0.32

    Dig = graphviz.Graph
    g = Dig("G", engine=engine, format="png")
    g.attr(
        dpi=str(dpi),
        size=f"{target_w_in:.2f},{target_h_in:.2f}!",   # **固定画布，帧间不跳动**
        margin="0.02",
        bgcolor="#ffffff",
        overlap="scale",
        sep="+8",
        nodesep="0.35",
        ranksep="0.5",
        splines="spline",
        outputorder="edgesfirst",
        fontname="Helvetica",
        label=""
    )
    g.node_attr.update(
        style="filled,setlinewidth(1)",
        fontsize="9",
        fontname="Helvetica, Arial, sans-serif",
        margin="0.07"
    )
    g.edge_attr.update(
        arrowsize="0.6",
        fontsize="8",
        fontname="Helvetica, Arial, sans-serif",
        penwidth="1.2",
        color="#8a8a8a"
    )

    ninfo = {n["id"]: n for n in nodes}

    # 节点（仅绘制可见节点，**固定坐标**）
    for nid in visible_nodes:
        if nid not in pos_scaled:
            continue
        x, y = pos_scaled[nid]
        n = ninfo.get(nid, {"type": "other", "label": nid})
        p = PALETTE.get(n.get("type", "other"), PALETTE["other"])
        g.node(
            nid,
            label=n.get("label", nid),
            pos=f"{x:.3f},{y:.3f}!",
            pin="true",
            shape=p["shape"],
            fillcolor=p["fill"],
            fontcolor=p["font"],
            width=str(node_w),
            height=str(node_h),
            color="#333333",
            penwidth=("2.4" if nid in new_nodes else "1.4"),
        )

    # 边（仅绘制当前可见的边）
    for idx in sorted(visible_edges_idx):
        e = edges[idx]
        u, v = e["u"], e["v"]
        if u not in visible_nodes or v not in visible_nodes:
            continue
        rel = e.get("rel", "")
        color = EDGE_COLORS.get(rel, EDGE_COLORS[""])
        pw = "1.6" if rel == "temporal_next" else "1.2"
        # 边不需要 pos；由节点位置决定
        g.edge(u, v, color=color, penwidth=pw)

    # 输出为内存 PNG，并读为 PIL.Image
    png_bytes = g.pipe(format="png")
    img = Image.open(BytesIO(png_bytes)).convert("RGB")
    return img


def render_graph_frame_png(
    nodes: List[Dict],
    edges: List[Dict],
    fixed_pos: Dict[str, Tuple[float, float]],
    canvas_size_in: Tuple[float, float],
    visible_nodes: set,
    visible_edges_idx: set,
    new_nodes: set,
    out_png: str,
    engine: str = "neato",
    dpi: int = 180
) -> str:
    """
    生成单帧图（仅图谱部分），**固定像素上限**并对原始布局做线性缩放，避免超大 PNG。
    - 目标画布：根据原始长宽比限制在 ~12x7 英寸（或最大 13x8 英寸），DPI=180 → 约 2K 宽。
    - 节点按当前可见数量动态缩放；新出场节点加粗。
    """
    # 依据原始布局比例确定目标画布尺寸（英寸）
    W0, H0 = canvas_size_in
    if W0 <= 0 or H0 <= 0:
        W0, H0 = 12.0, 7.0
    ratio = max(0.1, min(10.0, W0 / H0))
    max_w, max_h = 13.0, 8.0
    base_w = 12.0
    base_h = base_w / ratio
    if base_h > max_h:
        base_h = max_h
        base_w = base_h * ratio
    target_w_in, target_h_in = base_w, base_h

    # 把原始 pos 按目标画布线性缩放
    pos_scaled = _scaled_positions(fixed_pos, target_w_in, target_h_in, pad_in=0.3)

    # 动态节点尺寸
    vis_n = max(1, len(visible_nodes))
    if vis_n <= 30:
        node_w, node_h = 0.90, 0.72
    elif vis_n <= 100:
        node_w, node_h = 0.70, 0.56
    elif vis_n <= 200:
        node_w, node_h = 0.52, 0.42
    else:
        node_w, node_h = 0.40, 0.32

    Dig = graphviz.Graph
    g = Dig("G", engine=engine, format="png")
    g.attr(
        dpi=str(dpi),
        size=f"{target_w_in:.2f},{target_h_in:.2f}!",   # 固定画布，防止生成超大PNG
        margin="0.02",
        bgcolor="#ffffff",
        overlap="scale",
        sep="+8",
        nodesep="0.35",
        ranksep="0.5",
        splines="spline",
        outputorder="edgesfirst",
        fontname="Helvetica",
        label="",
    )
    g.node_attr.update(
        style="filled,setlinewidth(1)",
        fontsize="9",
        fontname="Helvetica, Arial, sans-serif",
        margin="0.07"
    )
    g.edge_attr.update(
        arrowsize="0.6",
        fontsize="8",
        fontname="Helvetica, Arial, sans-serif",
        penwidth="1.2",
        color="#8a8a8a"
    )

    ninfo = {n["id"]: n for n in nodes}

    # 节点（仅绘制可见节点，未出现的节点不加入 DOT）
    for nid in visible_nodes:
        if nid not in pos_scaled:
            continue
        x, y = pos_scaled[nid]
        n = ninfo.get(nid, {"type": "other", "label": nid})
        p = PALETTE.get(n.get("type", "other"), PALETTE["other"])
        g.node(
            nid,
            label=n.get("label", nid),
            pos=f"{x:.3f},{y:.3f}!",
            pin="true",
            shape=p["shape"],
            fillcolor=p["fill"],
            fontcolor=p["font"],
            width=str(node_w),
            height=str(node_h),
            color="#333333",
            penwidth=("2.4" if nid in new_nodes else "1.4"),
        )

    # 边（仅绘制当前可见的边）
    for idx in sorted(visible_edges_idx):
        e = edges[idx]
        u, v = e["u"], e["v"]
        if u not in visible_nodes or v not in visible_nodes:
            continue
        rel = e.get("rel", "")
        color = EDGE_COLORS.get(rel, EDGE_COLORS[""])
        pw = "1.6" if rel == "temporal_next" else "1.2"
        g.edge(u, v, color=color, penwidth=pw)

    # 输出 PNG
    tmp = out_png[:-4]
    g.render(tmp, cleanup=True)
    return out_png

# -------------------- 视频帧读取与拼接 --------------------

def open_video(video_path: str):
    if not video_path or not os.path.exists(video_path):
        print(f"⚠️ 找不到视频：{video_path}")
        return None, 0.0, 0, 0
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"⚠️ 无法打开视频：{video_path}")
        return None, 0.0, 0, 0
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = frames / fps if fps > 0 else 0.0
    return cap, duration, frames, fps

def get_frame_at(cap, t: float, fps: float):
    if cap is None or fps <= 0:
        return None
    frame_idx = max(0, int(round(t * fps)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ok, frame = cap.read()
    if not ok:
        # 二次尝试：用毫秒定位
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t * 1000.0))
        ok, frame = cap.read()
    if not ok:
        # 兜底：最后一帧
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) - 1)))
        ok, frame = cap.read()
    return frame if ok else None

def draw_yolo_on_frame(frame_bgr: np.ndarray, yolo_model) -> Tuple[np.ndarray, List[str]]:
    labels = []
    if frame_bgr is None:
        return None, labels
    dets = detect_objects(frame_bgr, yolo_model, conf=0.35) if yolo_model else []
    h, w = frame_bgr.shape[:2]
    for d in dets[:8]:
        x1, y1, x2, y2 = [int(v) for v in d["bbox"]]
        x1 = max(0, min(w-1, x1)); y1 = max(0, min(h-1, y1))
        x2 = max(0, min(w-1, x2)); y2 = max(0, min(h-1, y2))
        cv2.rectangle(frame_bgr, (x1, y1), (x2, y2), (0, 255, 0), 2)
        text = f'{d["class"]} {d["confidence"]:.2f}'
        cv2.rectangle(frame_bgr, (x1, max(0, y1-22)), (x1+len(text)*10, y1), (0, 255, 0), -1)
        cv2.putText(frame_bgr, text, (x1+3, y1-5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,0,0), 1, cv2.LINE_AA)
        labels.append(d["class"])
    return frame_bgr, labels


def compose_graph_and_video(graph_png: str, video_bgr: Optional[np.ndarray], video_time: float, dst_png: str, target_width: int = 1920, video_height_ratio: float = 0.12) -> str:
    """
    拼接：上部知识图（主画面）+ 下部窄条视频（默认高度≈图高的12%），白底 letterbox。
    """
    if Image is None:
        return graph_png

    # Load & normalize graph image
    graph_img = Image.open(graph_png).convert("RGB")
    gw, gh = graph_img.size
    if target_width and gw != target_width:
        scale = target_width / gw
        graph_img = graph_img.resize((target_width, int(gh * scale)), Image.Resampling.LANCZOS)
        gw, gh = graph_img.size

    # Prepare video strip (white letterbox)
    strip_h = int(max(48, gh * float(video_height_ratio)))
    strip = Image.new("RGB", (gw, strip_h), "#ffffff")
    # 顶部分隔线，避免肉眼看不出视频条
    from PIL import ImageDraw
    ImageDraw.Draw(strip).line([(0, 0), (gw, 0)], fill="#333333", width=2)
    if video_bgr is not None:
        video_rgb = cv2.cvtColor(video_bgr, cv2.COLOR_BGR2RGB)
        vh, vw = video_rgb.shape[:2]
        scale = min(gw / vw, strip_h / vh)
        new_w, new_h = max(1, int(vw * scale)), max(1, int(vh * scale))
        vid_img = Image.fromarray(cv2.resize(video_rgb, (new_w, new_h), interpolation=cv2.INTER_AREA))
        off_x = (gw - new_w) // 2
        off_y = (strip_h - new_h) // 2
        strip.paste(vid_img, (off_x, off_y))
        from PIL import ImageDraw
        draw = ImageDraw.Draw(strip)
        draw.rectangle([(0, strip_h-22), (gw, strip_h)], fill="#0b63ce")
        draw.text((10, strip_h-18), f"Video @ {video_time:.1f}s", fill="#ffffff")
    else:
        # 没取到视频帧，也输出提示文字
        from PIL import ImageDraw
        draw = ImageDraw.Draw(strip)
        draw.text((10, 6), "Video frame missing", fill="#333333")

    # Compose
    canvas = Image.new("RGB", (gw, gh + strip_h), "#ffffff")
    canvas.paste(graph_img, (0, 0))
    canvas.paste(strip, (0, gh))
    canvas.save(dst_png, quality=95)
    return dst_png

def compose_graph_and_video_image(graph_img: Image.Image, video_bgr: Optional[np.ndarray], video_time: float, target_width: int = 1600) -> Image.Image:
    """
    左侧视频帧 + 右侧图谱的横向布局
    """
    if graph_img.mode != "RGB":
        graph_img = graph_img.convert("RGB")

    # 统一图谱高度，计算合适的尺寸
    gw, gh = graph_img.size
    target_height = 800  # 固定高度
    if gh != target_height:
        scale = target_height / gh
        new_gw = int(gw * scale)
        graph_img = graph_img.resize((new_gw, target_height), Image.Resampling.LANCZOS)
        gw, gh = new_gw, target_height

    # 左侧视频区域（占1/3宽度）
    video_width = target_width // 3
    video_area = Image.new("RGB", (video_width, target_height), "#f8f9fa")

    # 添加视频区域标题
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(video_area)
    draw.rectangle([(0, 0), (video_width, target_height)], outline="#dee2e6", width=2)
    draw.text((10, 10), "Video Stream", fill="#495057")

    if video_bgr is not None:
        video_rgb = cv2.cvtColor(video_bgr, cv2.COLOR_BGR2RGB)
        vh, vw = video_rgb.shape[:2]

        # 计算视频适配尺寸（保留宽高比）
        available_h = target_height - 80  # 留出标题和时间显示空间
        available_w = video_width - 40   # 留出边距
        scale = min(available_w / vw, available_h / vh)

        new_vw = max(1, int(vw * scale))
        new_vh = max(1, int(vh * scale))

        vid_img = Image.fromarray(cv2.resize(video_rgb, (new_vw, new_vh), interpolation=cv2.INTER_AREA))

        # 居中粘贴视频
        vid_x = (video_width - new_vw) // 2
        vid_y = (target_height - new_vh) // 2 + 20  # 稍微下移给标题留空间
        video_area.paste(vid_img, (vid_x, vid_y))

        # 添加时间显示
        time_bg_y = target_height - 40
        draw.rectangle([(10, time_bg_y), (video_width - 10, time_bg_y + 30)], fill="#0b63ce")
        draw.text((20, time_bg_y + 5), f"@ {video_time:.1f}s", fill="#ffffff")
    else:
        draw.text((20, target_height // 2), "Video frame missing", fill="#6c757d")

    # 右侧图谱区域（占2/3宽度）
    graph_width = target_width - video_width
    if gw != graph_width:
        scale = graph_width / gw
        new_gh = int(gh * scale)
        graph_img = graph_img.resize((graph_width, new_gh), Image.Resampling.LANCZOS)
        gw, gh = graph_width, new_gh

    # 创建合成画布
    canvas = Image.new("RGB", (target_width, target_height), "#ffffff")

    # 粘贴视频区域（左侧）
    canvas.paste(video_area, (0, 0))

    # 粘贴图谱区域（右侧），垂直居中
    graph_y = (target_height - gh) // 2
    canvas.paste(graph_img, (video_width, graph_y))

    # 添加分隔线
    draw = ImageDraw.Draw(canvas)
    draw.line([(video_width, 0), (video_width, target_height)], fill="#dee2e6", width=2)

    return canvas

# -------------------- 主流程 --------------------

def build_time_slices(nodes: List[Dict], edges: List[Dict], max_frames: int = 120) -> List[float]:
    """根据节点/边的时间戳生成帧时间切片；若时间缺失则按序号均分。"""
    times = [n["ts"] for n in nodes if isinstance(n.get("ts"), (int, float))]
    times += [e["ts"] for e in edges if isinstance(e.get("ts"), (int, float))]
    times = sorted(set(t for t in times if t is not None))
    if not times:
        # 回退为 0..N-1
        times = list(range(len(nodes)))
    # 控制帧数
    if len(times) > max_frames:
        step = max(1, int(math.ceil(len(times) / max_frames)))
        times = times[::step]
        if times[-1] != max(times):
            times.append(max(times))
    return times

def generate_animation(
    json_path: str,
    out_dir: str = "Experiment/.artifacts/visual/anim_memory_simple",
    video_path: str = "/Users/zhaoxiang/Downloads/living_room_01.mp4",
    engine: str = "neato",
    max_frames: int = 120,
    fps_gif: int = 12,
    vg_json_path: Optional[str] = None,
):
    print("="*90)
    print("🎬 动画生成（稳定布局 + 视频帧 + YOLO 标签）")
    print("="*90)

    _ensure_dir(out_dir)

    # 1) 读数据（支持 memory+vg 融合）
    if vg_json_path and os.path.exists(vg_json_path):
        print("🧩 使用 memory_graph + vg_graph 融合布局与时序")
        mem_nodes, mem_edges = extract_memory_json(json_path)
        vg_nodes, vg_edges = extract_vg_json(vg_json_path)
        nodes, edges = combine_graphs(mem_nodes, mem_edges, vg_nodes, vg_edges)
    else:
        nodes, edges = extract_from_json(json_path)
    if not nodes:
        print("❌ 无节点数据")
        return None, 0

    # 2) 一次性布局并记录画布大小（避免抖动与裁剪）
    fixed_pos, canvas_size = compute_positions_and_canvas(nodes, edges, engine=engine)
    print(f"📐 固定画布尺寸（英寸）: {canvas_size[0]:.2f} x {canvas_size[1]:.2f}")
    if not fixed_pos:
        raise RuntimeError("布局失败：未得到节点坐标（pos）。请检查 Graphviz 安装。")

    # 3) 帧时间切片（按照时间逐步加入节点与边）
    time_slices = build_time_slices(nodes, edges, max_frames=max_frames)
    print(f"⏱️ 生成时间切片: {len(time_slices)} 帧")

    # 4) 准备视频与 YOLO
    cap, v_dur, v_frames, v_fps = open_video(video_path)
    if cap is not None:
        print(f"🎥 视频: {video_path} | {v_dur:.1f}s @ {v_fps:.1f}fps")
    yolo_model = get_yolo_model()

    # 5) 逐帧渲染
    ninfo = {n["id"]: n for n in nodes}
    id2ts = {n["id"]: (n.get("ts") if isinstance(n.get("ts"), (int, float)) else None) for n in nodes}

    frame_paths: List[str] = []
    prev_visible_nodes: set = set()
    all_edges_idx = list(range(len(edges)))

    # 辅助：根据阈值选出“可见节点/边”
    def visible_at(th: float):
        vn = {n["id"] for n in nodes if float(n["ts"]) <= float(th)}
        ve = set()
        for idx, e in enumerate(edges):
            if float(e.get("ts", 0.0)) <= float(th) and (e["u"] in vn and e["v"] in vn):
                ve.add(idx)
        return vn, ve

    # 用于映射图时间到视频时间（若节点时间空，则均匀插值）
    if time_slices:
        t_min, t_max = min(time_slices), max(time_slices)
    else:
        t_min, t_max = 0.0, 1.0
    def map_to_video_time(t):
        if cap is None or v_dur <= 0:
            return 0.0
        if t_max == t_min:
            return min(v_dur, t_min)
        ratio = (t - t_min) / (t_max - t_min)
        return max(0.0, min(v_dur - 1.0/v_fps if v_fps else v_dur, ratio * v_dur))

    for i, th in enumerate(time_slices, start=1):
        vn, ve = visible_at(th)
        # 兜底：若此帧无可见节点，至少展示最早的几个节点
        if not vn:
            earliest_sorted = sorted(nodes, key=lambda n: float(n.get("ts") or 0.0))
            seed = {n["id"] for n in earliest_sorted[:3]}
            vn |= seed
            for idx_e, e in enumerate(edges):
                if e["u"] in vn and e["v"] in vn:
                    ve.add(idx_e)
        new_nodes = vn - prev_visible_nodes if prev_visible_nodes else set(list(vn)[:10])  # 第一帧高亮前 10 个

        # 5.1 渲染图谱到内存（PIL）
        graph_img = render_graph_frame_image(
            nodes, edges, fixed_pos, canvas_size,
            visible_nodes=vn,
            visible_edges_idx=ve,
            new_nodes=new_nodes,
            engine=engine,
            dpi=180
        )

        # 5.2 获取对应时间的视频帧，并叠加 YOLO
        t_vid = map_to_video_time(th)
        video_bgr = get_frame_at(cap, t_vid, v_fps) if cap is not None else None
        if video_bgr is not None:
            video_bgr, _ = draw_yolo_on_frame(video_bgr, yolo_model)
        elif cap is not None and (i == 1 or i % 20 == 0):
            print(f"   ⚠️ 第 {i} 帧：未能获取视频帧（t={t_vid:.2f}s）")

        # 5.3 合成为单一画面（PIL），仅输出这一张
        frame_img = compose_graph_and_video_image(graph_img, video_bgr, t_vid, target_width=1600)
        frame_png = os.path.join(out_dir, f"frame_{i:04d}.png")
        os.makedirs(out_dir, exist_ok=True)
        frame_img.save(frame_png, format="PNG", quality=95)
        frame_paths.append(frame_png)

        prev_visible_nodes = vn
        if (i == 1) or (i % 10 == 0) or (i == len(time_slices)):
            print(f"   ✅ 帧 {i}/{len(time_slices)} | 可见节点 {len(vn)} | 可见边 {len(ve)}")

    # 6) 合成 GIF
    gif_path = os.path.join(out_dir, "memory_growth.gif")
    if iio and frame_paths:
        try:
            imgs = [iio.imread(p) for p in frame_paths]
            iio.imwrite(gif_path, imgs, duration=1.0 / max(1, fps_gif), loop=0)
            print(f"✅ GIF: {gif_path}")
        except Exception as e:
            print(f"⚠️ GIF 合成失败：{e}")
            gif_path = frame_paths[0]

    # 额外：合成 MP4（同一批帧）
    mp4_path = os.path.join(out_dir, "memory_growth.mp4")
    try:
        import cv2
        if frame_paths:
            if iio:
                first = iio.imread(frame_paths[0])
            else:
                first = np.array(Image.open(frame_paths[0]).convert("RGB"))
            h, w = first.shape[0], first.shape[1]
            fourcc = cv2.VideoWriter_fourcc(*'mp4v')
            vw = cv2.VideoWriter(mp4_path, fourcc, fps_gif, (w, h))
            for p in frame_paths:
                if iio:
                    img = iio.imread(p)
                else:
                    img = np.array(Image.open(p).convert("RGB"))
                bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
                vw.write(bgr)
            vw.release()
            print(f"✅ MP4: {mp4_path}")
    except Exception as e:
        print(f"⚠️ MP4 合成失败：{e}")

    print(f"\n🎉 完成，共生成 {len(frame_paths)} 帧；输出目录：{out_dir}")
    return gif_path if os.path.exists(gif_path) else (frame_paths[0] if frame_paths else None), len(frame_paths)

# -------------------- CLI --------------------

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Animate memory graph growth with fixed layout and video+YOLO strip.")
    parser.add_argument("json_path", nargs="?", default="Experiment/.artifacts/visual/memory_graph_full.json", help="Path to memory graph JSON.")
    parser.add_argument("--video", default="/Users/zhaoxiang/Downloads/living_room_01.mp4", help="Absolute path to the source video.")
    parser.add_argument("--vg", dest="vg_json", default=None, help="Path to vg_graph_full.json (episodic/time graph).")
    parser.add_argument("--out", default="Experiment/.artifacts/visual/anim_memory_simple", help="Output directory.")
    parser.add_argument("--max_frames", type=int, default=120, help="Max frames for the animation.")
    parser.add_argument("--engine", default="neato", choices=["neato", "sfdp", "fdp"], help="Graphviz layout engine.")
    parser.add_argument("--fps", type=int, default=12, help="GIF FPS.")
    args = parser.parse_args()

    _ensure_dir(args.out)
    gif_path, count = generate_animation(
        args.json_path,
        out_dir=args.out,
        video_path=args.video,
        engine=args.engine,
        max_frames=args.max_frames,
        fps_gif=args.fps,
        vg_json_path=args.vg_json,
    )

    if gif_path:
        print(f"\n🎉 成功！共 {count} 帧")
        print(f"📁 输出目录: {args.out}")
        print(f"🖼️ 预览文件: {gif_path}")