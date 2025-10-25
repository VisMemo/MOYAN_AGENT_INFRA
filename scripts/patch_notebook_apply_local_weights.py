"""
Patch notebook cells to use apply_local_weights(...) instead of set_rerank_weights(...) (API call).

Usage:
  python3 scripts/patch_notebook_apply_local_weights.py Experiment/03_Memory_Parameter_Optimization.ipynb

This script:
- Loads the notebook JSON
- Replaces occurrences of "set_rerank_weights(" with "apply_local_weights("
- Writes the modified notebook back (in-place)
- Prints a summary of modified cells
"""
import json
import sys
from pathlib import Path

def patch_notebook(nb_path: Path) -> int:
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cells = nb.get("cells", [])
    modified = 0
    for i, c in enumerate(cells):
        if c.get("cell_type") != "code":
            continue
        src_lines = c.get("source") or []
        src = "".join(src_lines)
        if "set_rerank_weights(" in src:
            new_src = src.replace("set_rerank_weights(", "apply_local_weights(")
            # if the cell defined helper functions for API-based set_rerank_weights, keep them as-is;
            # here we only replace call sites.
            cells[i]["source"] = [line for line in new_src.splitlines(keepends=True)]
            modified += 1
    nb["cells"] = cells
    nb_path.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    return modified

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/patch_notebook_apply_local_weights.py PATH_TO_NOTEBOOK.ipynb")
        sys.exit(2)
    nb_path = Path(sys.argv[1])
    if not nb_path.exists():
        print(f"Notebook not found: {nb_path}")
        sys.exit(1)
    modified = patch_notebook(nb_path)
    print(f"Modified {modified} cells in {nb_path}")

if __name__ == "__main__":
    main()
