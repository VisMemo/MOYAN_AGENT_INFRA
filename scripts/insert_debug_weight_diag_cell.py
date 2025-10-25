"""
Insert a debug cell into the specified Jupyter notebook.

This helper will inject (or update) a code cell that prints current rerank
weights and provides `debug_search()` for quick inspection of per-item
score breakdown (v/b/g/rec) so that users can quickly validate whether
weight overrides take effect and which components contribute.

Usage:
  python scripts/insert_debug_weight_diag_cell.py Experiment/03_Memory_Parameter_Optimization.ipynb

The script will:
1. Load the notebook JSON.
2. Check whether a cell containing a unique tag "# DEBUG: weight_diagnostics" already exists.
   - If found, it will overwrite that cell's source to the latest version.
   - Otherwise it inserts the new debug cell **right after** the first cell
     that defines `set_rerank_weights` helper (so that memory_service is
     already available when users run the debug cell).
3. Save the notebook in-place and print a summary.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from typing import List, Dict, Any

DEBUG_TAG = "# DEBUG: weight_diagnostics"

DEBUG_CELL_SOURCE = f'''{DEBUG_TAG}
"""
Debug cell to inspect rerank weights and detailed score components.
Run `debug_search("你的查询")` to see breakdown.
"""
from modules.memory.application import runtime_config as rtconf
from pprint import pprint

print("Current local rerank weight override (None means default):")
pprint(rtconf.get_rerank_weights_override())

try:
    memory_service  # type: ignore[name-defined]
except NameError:
    from modules.memory.api.server import create_service
    memory_service = create_service()

from modules.memory.contracts.memory_models import SearchFilters
import asyncio, nest_asyncio
nest_asyncio.apply()


def _run_async(coro):
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        return loop.run_until_complete(coro)


def debug_search(
    query: str = "开灯 客厅",
    *,
    topk: int = 5,
    expand_graph: bool = True,
    filters: Dict[str, Any] | None = None,
):
    """Run a memory search and print score decomposition."""
    sf = SearchFilters.model_validate(filters or {{}}) if filters else None
    res = _run_async(
        memory_service.search(
            query, topk=topk, expand_graph=expand_graph, filters=sf
        )
    )
    print("\nTrace weights (effective in this run):")
    pprint(res.trace.get("weights"))
    print("\nHit breakdown:")
    for h in res.hits:
        try:
            print(
                f"id={{h.id[:8]}} score={{h.score:.4f}} | "
                f"v={{getattr(h,'v',0):.4f}} "
                f"b={{getattr(h,'b',0):.4f}} "
                f"g={{getattr(h,'g',0):.4f}} "
                f"rec={{getattr(h,'rec',0):.4f}} | "
                f"text={{h.entry.contents[0] if getattr(h.entry,'contents',None) else ''}}"
            )
        except Exception as e:
            print("[WARN] failed to print hit:", e, h)
    return res


print("✅ Debug helpers ready. Call debug_search() to run.")
'''

def insert_or_update_debug_cell(nb_path: Path) -> int:
    nb_json = json.loads(nb_path.read_text(encoding="utf-8"))
    cells: List[Dict[str, Any]] = nb_json.get("cells", [])
    # Does the debug cell already exist?
    for cell in cells:
        if cell.get("cell_type") == "code" and any(DEBUG_TAG in (l or "") for l in cell.get("source", [])):
            cell["source"] = [line + ("\n" if not line.endswith("\n") else "") for line in DEBUG_CELL_SOURCE.splitlines()]
            nb_path.write_text(json.dumps(nb_json, ensure_ascii=False, indent=1), encoding="utf-8")
            return 0  # updated
    # find insertion index: after helper definition cell (search for 'set_rerank_weights(' helper)
    insert_idx = None
    for i, cell in enumerate(cells):
        if cell.get("cell_type") == "code" and any("set_rerank_weights(" in (l or "") for l in cell.get("source", [])):
            insert_idx = i + 1
            break
    if insert_idx is None:
        insert_idx = len(cells)
    new_cell = {
        "cell_type": "code",
        "metadata": {},
        "source": [line + "\n" for line in DEBUG_CELL_SOURCE.splitlines()],
        "execution_count": None,
        "outputs": [],
    }
    cells.insert(insert_idx, new_cell)
    nb_json["cells"] = cells
    nb_path.write_text(json.dumps(nb_json, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1  # inserted


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/insert_debug_weight_diag_cell.py PATH_TO_NOTEBOOK.ipynb")
        sys.exit(2)
    nb_path = Path(sys.argv[1]).resolve()
    if not nb_path.exists():
        print(f"[ERROR] notebook not found: {nb_path}")
        sys.exit(1)
    changed = insert_or_update_debug_cell(nb_path)
    if changed == 0:
        print(f"[UPDATED] Debug cell refreshed in {nb_path.name}")
    else:
        print(f"[ADDED] Debug cell inserted into {nb_path.name}")

if __name__ == "__main__":
    main()