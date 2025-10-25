#!/usr/bin/env python3
import json
import sys
from pathlib import Path


TARGET_LINE = "from Experiment.visualize_memory_graph import"

REPLACEMENT = (
    "try:\n"
    "    from visualize_memory_graph import visualize_vg_graph, visualize_memory_graph, save_top_face_thumbs\n"
    "except Exception:\n"
    "    import sys, os\n"
    "    sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), '..')))\n"
    "    from Experiment.visualize_memory_graph import visualize_vg_graph, visualize_memory_graph, save_top_face_thumbs\n"
)


def patch(nb_path: str) -> None:
    p = Path(nb_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    changed = False
    for c in data.get("cells", []):
        if c.get("cell_type") != "code":
            continue
        src = c.get("source") or []
        joined = "".join(src)
        if TARGET_LINE in joined:
            c["source"] = [REPLACEMENT]
            changed = True
    if changed:
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Patched imports in {p}")
    else:
        print("No matching imports found.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/patch_notebook_imports.py <notebook.ipynb>")
        sys.exit(1)
    patch(sys.argv[1])

