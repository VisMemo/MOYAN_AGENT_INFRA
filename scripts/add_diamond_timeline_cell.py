#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path


CELL_MARK = "# === DIAMOND_TIMELINE_CELL ==="


CELL_CODE = """
{CELL_MARK}
# Publication-style diamond frames + true time axis + CJK-friendly labels (self-contained)

import os, io, base64, math
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.transforms import Affine2D
from matplotlib import font_manager, rcParams
from IPython.display import Image as _IPyImage, display as _ipydisplay

# 1) 字体：尽量选择支持中文的字体，避免方框/乱码
_candidates = [
    "PingFang SC", "Arial Unicode MS", "Noto Sans CJK SC", "Source Han Sans SC",
    "Microsoft YaHei", "WenQuanYi Zen Hei", "Heiti SC", "SimHei", "DejaVu Sans",
]
_available = {f.name for f in font_manager.fontManager.ttflist}
for _nm in _candidates:
    if _nm in _available:
        rcParams["font.sans-serif"] = [_nm]
        break
rcParams["axes.unicode_minus"] = False

def _decode_b64(b64: str):
    s = str(b64)
    if "," in s and s.lower().startswith("data:image"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    import PIL.Image as _PIL
    im = _PIL.open(io.BytesIO(raw)).convert("RGB")
    return np.asarray(im)

def _clean_text(x: str) -> str:
    if x is None:
        return ""
    s = str(x).replace('\uFFFD', '').replace('\x00', '').strip()
    return s[:40]

def _sample_indices(total: int, k: int) -> list:
    if total <= k:
        return list(range(total))
    step = total / k
    return [min(int(i*step), total-1) for i in range(k)]

def _clip_id_at_time(segments, t: float):
    for seg in segments:
        if float(seg.get('start', 0)) <= t <= float(seg.get('end', 0)):
            return int(seg.get('index', 0))
    return None

def _render_diamond_timeline(ctx, *, max_frames=30, out_path=".artifacts/visual/timeline_diamond.png"):
    sl = ctx.get('slice', {}) or {}
    frames = list(sl.get('frames') or [])
    segments = list(sl.get('segments') or [])
    if not frames:
        print('❌ no frames in ctx.slice.frames')
        return None
    duration = float(sl.get('total_duration') or 0.0)
    fps = float(sl.get('sample_fps') or 0.0) or 1.0

    # === 抽样 & 解码 ===
    idxs = _sample_indices(len(frames), int(max_frames))
    decoded = []
    for i in idxs:
        try:
            decoded.append((i, _decode_b64(frames[i])))
        except Exception:
            pass
    if not decoded:
        print('❌ failed to decode any frame')
        return None

    # === 画布 ===
    fig = plt.figure(figsize=(16, 7), dpi=220)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.1, 1], hspace=0.15)
    ax_f = fig.add_subplot(gs[0])       # 帧轴（x=秒）
    ax_t = fig.add_subplot(gs[1])       # 时间轴

    # === 时间轴 ===
    ax_t.set_xlim(0, max(duration, 1e-6))
    ax_t.set_ylim(-0.6, 0.6)
    ax_t.set_xlabel('Time (seconds)', fontsize=13, fontweight='bold')
    ax_t.set_yticks([])
    ax_t.grid(True, alpha=0.25, linestyle='--')
    for sp in ['top','right','left']:
        ax_t.spines[sp].set_visible(False)
    ax_t.spines['bottom'].set_linewidth(1.8)
    ax_t.spines['bottom'].set_color('#2E4053')
    ax_t.axhline(0, color='#E74C3C', lw=2.5, alpha=0.85)
    # 刻度
    if duration > 0:
        n_ticks = min(14, max(4, int(duration/150)))
        xs = np.linspace(0, duration, n_ticks)
        ax_t.set_xticks(xs)
        ax_t.set_xticklabels([str(int(x)) for x in xs])

    # === 帧轴（以“秒”为横轴单位） ===
    ax_f.set_xlim(0, max(duration, 1e-6))
    y0 = 0.0
    h = 1.0
    ax_f.set_ylim(-h*1.6, h*1.6)
    ax_f.axis('off')

    n = len(decoded)
    spacing = duration/(n-1) if n>1 and duration>0 else duration or 1.0
    w = spacing * 0.70  # 每个菱形在秒轴上的宽度（占 70% 的间距）

    # 语义索引
    vision = ctx.get('vision') or {}
    semantic_nodes = list(vision.get('semantic_nodes') or [])
    vg = ctx.get('vg')
    nodes = getattr(vg, 'nodes', {}) if vg is not None else {}
    id2faces = vision.get('id2faces') or {}

    colors = plt.cm.tab20(np.linspace(0,1,n))
    for k, (frame_idx, img) in enumerate(decoded):
        # 中心时间（秒） & 范围
        t = frame_idx / fps
        if duration <= 0:
            t = (k/(n-1))*1.0 if n>1 else 0.5
        x0, x1 = (t - w/2.0), (t + w/2.0)

        # 正方形裁剪
        hh, ww = img.shape[:2]
        m = min(hh, ww)
        img = img[(hh-m)//2:(hh-m)//2+m, (ww-m)//2:(ww-m)//2+m]

        # 旋转：以 (t, y0) 为中心
        tr = Affine2D().rotate_deg_around(t, y0, 45) + ax_f.transData
        ax_f.imshow(img, extent=(x0, x1, y0-h/2.0, y0+h/2.0), transform=tr,
                    interpolation='bilinear', zorder=2)
        ax_f.add_patch(patches.Rectangle((x0, y0-h/2.0), w, h, transform=tr,
                                         fill=False, lw=1.2, ec=colors[k], zorder=3))

        # 时间标记
        ax_t.plot(t, 0, 'o', color='#E74C3C', ms=6, mec='white', mew=1.2, zorder=5)

        # 注释（faces + 语义 ≤2）
        ann = []
        # faces（允许±5帧容差）
        cnt = 0
        for faces in (id2faces.values() or []):
            for f in (faces or []):
                if isinstance(f, dict) and abs(int(f.get('frame_id', -10)) - frame_idx) <= 5:
                    cnt += 1
        if cnt:
            ann.append(f"👤×{cnt}")
        # 语义：按时间映射到 clip_id 再查节点
        cid = _clip_id_at_time(segments, t)
        if cid is not None:
            taken = 0
            for sem in semantic_nodes:
                if int(sem.get('clip_id', -1)) != int(cid):
                    continue
                nobj = nodes.get(sem.get('node_id')) if nodes else None
                if not nobj:
                    continue
                cont = (getattr(nobj, 'metadata', {}) or {}).get('contents') or []
                for c in cont:
                    lab = _clean_text(c)
                    if lab:
                        ann.append(lab)
                        taken += 1
                        break
                if taken >= 2:
                    break
        if ann:
            ax_f.text(t, y0 + h*0.9, "\n".join(ann), ha='center', va='bottom', fontsize=8,
                      bbox=dict(boxstyle='round,pad=0.25', fc='#E8F4FD', ec='#3498DB', alpha=0.9), zorder=4)

    fig.suptitle('Video Timeline with Memory Features (Diamond Frames)', fontsize=16, y=0.98)
    # 统计信息
    fig.text(0.5, 0.02, f"Frames: {len(frames)} → {len(decoded)} | Duration: {duration:.1f}s | Semantic: {len(semantic_nodes)}",
             ha='center', fontsize=9, color='#7F8C8D')

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    fig.tight_layout(rect=[0, 0.04, 1, 0.95])
    fig.savefig(out_path, dpi=220, facecolor='white')
    plt.close(fig)
    _ipydisplay(_IPyImage(filename=out_path))
    print(f"[viz] Saved: {out_path}")
    return out_path

# 执行渲染（要求 ctx 已存在）
_render_diamond_timeline(ctx, max_frames=30, out_path=".artifacts/visual/timeline_diamond.png")
""".strip()


def main(nb_path: str) -> None:
    p = Path(nb_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    cells = data.get("cells", [])

    # Build code cell
    new_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"tags": ["viz", "diamond_timeline"]},
        "outputs": [],
        "source": CELL_CODE.splitlines(True),
    }

    # Try to update existing marker cell; else append to the end
    updated = False
    for c in cells:
        if c.get("cell_type") == "code" and any(
            isinstance(line, str) and CELL_MARK in line for line in c.get("source", [])
        ):
            c["source"] = CELL_CODE.splitlines(True)
            updated = True
            break

    if not updated:
        cells.append(new_cell)
    data["cells"] = cells
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Patched notebook: {p}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_diamond_timeline_cell.py <notebook.ipynb>")
        sys.exit(1)
    main(sys.argv[1])
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path

CELL_MARK = "# === DIAMOND_TIMELINE_CELL ==="

CELL_CODE = """
# === DIAMOND_TIMELINE_CELL ===
# Publication-style diamond frames + true time axis (self-contained, ASCII-only).

import os, io, base64, math
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.transforms import Affine2D
from IPython.display import Image as _IPyImage, display as _ipydisplay

def _decode_b64(b64):
    s = str(b64)
    if "," in s and s.lower().startswith("data:image"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    import PIL.Image as PIM
    im = PIM.open(io.BytesIO(raw)).convert("RGB")
    return np.asarray(im)

def _clean_text(x):
    if x is None:
        return ""
    s = str(x).replace("\uFFFD", "").replace("\x00", "").strip()
    return s[:40]

def _sample_indices(total, k):
    if total <= k:
        return list(range(total))
    step = float(total)/float(k)
    return [min(int(i*step), total-1) for i in range(k)]

def _clip_id_at_time(segments, t):
    for seg in segments:
        if float(seg.get('start', 0)) <= t <= float(seg.get('end', 0)):
            return int(seg.get('index', 0))
    return None

def _render(ctx, max_frames=30, out_path='.artifacts/visual/timeline_diamond.png'):
    sl = ctx.get('slice', {}) or {}
    frames = list(sl.get('frames') or [])
    segments = list(sl.get('segments') or [])
    if not frames:
        print('no frames in ctx.slice.frames')
        return None
    duration = float(sl.get('total_duration') or 0.0)
    fps = float(sl.get('sample_fps') or 0.0) or 1.0

    idxs = _sample_indices(len(frames), int(max_frames))
    decoded = []
    for i in idxs:
        try:
            decoded.append((i, _decode_b64(frames[i])))
        except Exception:
            pass
    if not decoded:
        print('failed to decode any frame')
        return None

    fig = plt.figure(figsize=(16,7), dpi=220)
    gs = fig.add_gridspec(2,1, height_ratios=[1.1,1], hspace=0.15)
    ax_f = fig.add_subplot(gs[0])
    ax_t = fig.add_subplot(gs[1])

    ax_t.set_xlim(0, max(duration, 1e-6))
    ax_t.set_ylim(-0.6, 0.6)
    ax_t.set_xlabel('Time (seconds)')
    ax_t.set_yticks([])
    ax_t.grid(True, alpha=0.25, linestyle='--')
    for sp in ['top','right','left']:
        ax_t.spines[sp].set_visible(False)
    ax_t.axhline(0, color='#E74C3C', lw=2.0, alpha=0.85)
    if duration > 0:
        n_ticks = min(14, max(4, int(duration/150)))
        xs = np.linspace(0, duration, n_ticks)
        ax_t.set_xticks(xs)
        ax_t.set_xticklabels([str(int(x)) for x in xs])

    ax_f.set_xlim(0, max(duration, 1e-6))
    y0, h = 0.0, 1.0
    ax_f.set_ylim(-h*1.6, h*1.6)
    ax_f.axis('off')

    n = len(decoded)
    spacing = duration/(n-1) if n>1 and duration>0 else (duration or 1.0)
    w = spacing * 0.70

    vision = ctx.get('vision') or {}
    semantic_nodes = list(vision.get('semantic_nodes') or [])
    vg = ctx.get('vg')
    nodes = getattr(vg, 'nodes', {}) if vg is not None else {}
    id2faces = vision.get('id2faces') or {}

    colors = plt.cm.tab20(np.linspace(0,1,n))
    for k,(frame_idx, img) in enumerate(decoded):
        t = frame_idx / fps if fps>0 else (k/(n-1))*1.0 if n>1 else 0.5
        x0, x1 = (t - w/2.0), (t + w/2.0)
        hh, ww = img.shape[:2]
        m = min(hh, ww)
        img = img[(hh-m)//2:(hh-m)//2+m, (ww-m)//2:(ww-m)//2+m]
        tr = Affine2D().rotate_deg_around(t, y0, 45) + ax_f.transData
        ax_f.imshow(img, extent=(x0, x1, y0-h/2.0, y0+h/2.0), transform=tr,
                    interpolation='bilinear', zorder=2)
        ax_f.add_patch(patches.Rectangle((x0, y0-h/2.0), w, h, transform=tr,
                                         fill=False, lw=1.0, ec=colors[k], zorder=3))
        ax_t.plot(t, 0, 'o', color='#E74C3C', ms=5, mec='white', mew=1.0, zorder=5)

        ann = []
        fc = 0
        for faces in (id2faces.values() or []):
            for f in (faces or []):
                if isinstance(f, dict) and abs(int(f.get('frame_id', -10)) - frame_idx) <= 5:
                    fc += 1
        if fc:
            ann.append('faces:%d' % fc)
        cid = _clip_id_at_time(segments, t)
        if cid is not None:
            taken = 0
            for sem in semantic_nodes:
                if int(sem.get('clip_id', -1)) != int(cid):
                    continue
                nobj = nodes.get(sem.get('node_id')) if nodes else None
                if not nobj:
                    continue
                cont = (getattr(nobj, 'metadata', {}) or {}).get('contents') or []
                for c in cont:
                    lab = _clean_text(c)
                    if lab:
                        ann.append(lab)
                        taken += 1
                        break
                if taken >= 2:
                    break
        if ann:
            ax_f.text(t, y0 + h*0.9, "\n".join(ann), ha='center', va='bottom', fontsize=8,
                      bbox=dict(boxstyle='round,pad=0.25', fc='#eef6ff', ec='#2b7cd3', alpha=0.95), zorder=4)

    fig.suptitle('Video Timeline with Memory Features (Diamond Frames)', fontsize=15, y=0.98)
    fig.text(0.5, 0.02, 'Frames: %d -> %d | Duration: %.1fs | Semantic nodes: %d' % (len(frames), len(decoded), duration, len(semantic_nodes)),
             ha='center', fontsize=9, color='#7F8C8D')
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    fig.tight_layout(rect=[0, 0.04, 1, 0.95])
    fig.savefig(out_path, dpi=220, facecolor='white')
    plt.close(fig)
    _ipydisplay(_IPyImage(filename=out_path))
    print('saved:', out_path)
    return out_path

_render(ctx, max_frames=30, out_path='.artifacts/visual/timeline_diamond.png')
""".strip()


def main(nb_path: str) -> None:
    p = Path(nb_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    cells = data.get("cells", [])

    new_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"tags": ["viz", "diamond_timeline"]},
        "outputs": [],
        "source": CELL_CODE.splitlines(True),
    }

    updated = False
    for c in cells:
        if c.get("cell_type") == "code" and any(
            isinstance(line, str) and CELL_MARK in line for line in c.get("source", [])
        ):
            c["source"] = CELL_CODE.splitlines(True)
            updated = True
            break

    if not updated:
        cells.append(new_cell)
    data["cells"] = cells
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Patched notebook: {p}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_diamond_timeline_cell.py <notebook.ipynb>")
        sys.exit(1)
    main(sys.argv[1])
