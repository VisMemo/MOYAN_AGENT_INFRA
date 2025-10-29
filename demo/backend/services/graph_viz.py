from __future__ import annotations

from pathlib import Path
from typing import Any, Dict


def generate_visual_outputs(ctx: Dict[str, Any], job_id: str) -> Dict[str, Any]:
    """
    调用 Experiment 中的 visualize_memory_graph / save_top_face_thumbs，
    生成知识图谱 PNG 与统计数据，返回相对路径及摘要。
    """
    try:
        from Experiment.visualize_memory_graph import (
            visualize_memory_graph,
            save_top_face_thumbs,
        )
    except ImportError as exc:  # pragma: no cover - 若缺失模块直接跳过
        raise RuntimeError("visualize_memory_graph 模块不可用") from exc

    out_dir = Path(".artifacts/visual") / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    mem_png, mem_stats = visualize_memory_graph(
        ctx,
        out_dir=str(out_dir),
        renderer="graphviz",
        layout="neato",
    )
    try:
        from PIL import Image  # type: ignore

        img = Image.open(mem_png).convert("RGBA")
        bg = Image.new("RGBA", img.size, "WHITE")
        alpha = img.split()[-1]
        bg.paste(img, mask=alpha)
        bg = bg.convert("RGB")
        bg.save(mem_png)
    except Exception:
        pass
    face_images = save_top_face_thumbs(ctx, out_dir=str(out_dir))

    return {
        "image_path": str(mem_png),
        "stats": mem_stats,
        "face_thumbs": [str(Path(p)) for p in face_images],
    }
