from __future__ import annotations

from typing import Iterable, Optional, Tuple


def _clamp_bbox(bbox: Iterable[float], width: int, height: int) -> Optional[Tuple[int, int, int, int]]:
    try:
        x1, y1, x2, y2 = [int(round(float(v))) for v in bbox]
    except Exception:
        return None
    if width <= 0 or height <= 0:
        return None
    x1 = max(0, min(width - 1, x1))
    y1 = max(0, min(height - 1, y1))
    x2 = max(1, min(width, x2))
    y2 = max(1, min(height, y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _infer_color_name(rgb: Tuple[float, float, float]) -> str:
    r, g, b = rgb
    maxc = max(r, g, b)
    minc = min(r, g, b)
    if maxc < 40:
        return "black"
    if minc > 220:
        return "white"
    if (maxc - minc) < 25:
        return "gray"
    if r >= g and r >= b:
        return "red"
    if g >= r and g >= b:
        return "green"
    return "blue"


def infer_color_from_bbox(img: object, bbox: Iterable[float]) -> Optional[str]:
    """Return coarse color name for a bbox crop (red/green/blue/black/white/gray)."""
    try:
        from PIL import ImageStat  # type: ignore
    except Exception:
        return None
    try:
        width, height = img.size
    except Exception:
        return None
    box = _clamp_bbox(bbox, width, height)
    if not box:
        return None
    try:
        crop = img.crop(box)
        stat = ImageStat.Stat(crop)
        if not stat.mean or len(stat.mean) < 3:
            return None
        rgb = (float(stat.mean[0]), float(stat.mean[1]), float(stat.mean[2]))
        return _infer_color_name(rgb)
    except Exception:
        return None
