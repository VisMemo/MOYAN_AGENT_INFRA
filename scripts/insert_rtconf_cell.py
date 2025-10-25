"""
Patch a Jupyter notebook by inserting a helper code cell that exposes
`apply_local_weights(weights)` using the in-process runtime_config.

Usage:
  python3 scripts/insert_rtconf_cell.py Experiment/03_Memory_Parameter_Optimization.ipynb

This script is safe: it inserts a single code cell near the top and writes the modified notebook.
"""
import json
import sys
from pathlib import Path

CODE_CELL = {
    "cell_type": "code",
    "execution_count": None,
    "metadata": {},
    "outputs": [],
    "source": [
        "# NOTE: 插入的辅助函数 — 在当前 Python 进程内设置重排权重覆盖（不会触及远端 API）\n",
        "from modules.memory.application import runtime_config as rtconf\n",
        "def apply_local_weights(weights: dict):\n",
        "    \"\"\"将权重设置为本进程的 runtime override，Notebook 后续直接调用 memory_service.search() 时会生效\"\"\"\n",
        "    rtconf.set_rerank_weights(weights)\n",
        "    print('Applied local override:', rtconf.get_rerank_weights_override())\n",
        "\n",
        "# 示例：调用 apply_local_weights({'alpha_vector':0.7,'beta_bm25':0.2,'gamma_graph':0.1})\n"
    ]
}

def insert_cell(nb_path: Path) -> int:
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cells = nb.get("cells", [])
    # Insert after initial imports: heuristics -> find first code cell that imports common libs
    insert_idx = 1
    for i, c in enumerate(cells[:6]):  # inspect first few cells
        if c.get("cell_type") == "code":
            src = "".join(c.get("source") or [])
            if "import os" in src or "Project Root" in src or "from modules.memory.application.config" in src:
                insert_idx = i + 1
                break
    cells.insert(insert_idx, CODE_CELL)
    nb["cells"] = cells
    nb_path.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    return insert_idx

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/insert_rtconf_cell.py PATH_TO_NOTEBOOK.ipynb")
        sys.exit(2)
    nb_path = Path(sys.argv[1])
    if not nb_path.exists():
        print(f"Notebook not found: {nb_path}")
        sys.exit(1)
    idx = insert_cell(nb_path)
    print(f"Inserted helper cell at index {idx} in {nb_path}")

if __name__ == "__main__":
    main()
