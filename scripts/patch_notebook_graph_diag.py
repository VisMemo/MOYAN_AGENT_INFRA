from __future__ import annotations

"""
Append graph diagnostics cells to the notebook:
 - Set graph rel_whitelist (adds EQUIVALENCE/CO_OCCURS) via Memory API
 - Write two fixed-id entries + link(confirm=true) to self-verify edge merge
 - Audit exported VG/Memory graph JSONs for rel type distribution

Run:
  python scripts/patch_notebook_graph_diag.py Experiment/02_System_Performance_Validation.ipynb
"""

import sys
from typing import List


def build_cells() -> List[dict]:
    import time
    import nbformat as nbf
    v4 = nbf.v4
    ts = time.strftime("%Y-%m-%d %H:%M:%S")

    header = v4.new_markdown_cell(
        source=(
            f"### 🔧 Graph Diagnostics Cells (auto-inserted {ts})\n\n"
            "这些单元用于验证：1) 图白名单设置是否生效；2) /write+/link(confirm=true) 能否建边；3) 导出图是否包含期望关系类型。\n"
        )
    )

    cell1 = v4.new_code_cell(
        metadata={"tags": ["diag", "graph-config"]},
        source=(
            "# 设置图白名单（加入 equivalence / co_occurs），便于检索扩展\n"
            "import os, requests, json\n"
            "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
            "payload = {\n"
            "  'rel_whitelist': ['appears_in','describes','temporal_next','prefer','equivalence','co_occurs'],\n"
            "  'max_hops': 1, 'neighbor_cap_per_seed': 5\n"
            "}\n"
            "r = requests.post(f'{BASE}/config/graph', json=payload, timeout=10)\n"
            "print('POST /config/graph', r.status_code, r.text[:300])\n"
            "try:\n"
            "    r2 = requests.get(f'{BASE}/config/graph', timeout=5)\n"
            "    print('GET /config/graph', r2.status_code, r2.text[:300])\n"
            "except Exception as e:\n"
            "    print('GET /config/graph failed:', e)\n"
        ),
    )

    cell2 = v4.new_code_cell(
        metadata={"tags": ["diag", "write-link"]},
        source=(
            "# /write 两个固定ID条目 + /link(confirm=true) 建 equivalence 自证；随后 /search(expand_graph) 打印邻居\n"
            "import os, requests, json\n"
            "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
            "headers = {}\n"
            "tok = os.getenv('MEMORY_API_TOKEN')\n"
            "if tok: headers['X-API-Token'] = tok\n"
            "entries = [\n"
            "  {\n"
            "    'id':'diag-A', 'kind':'semantic','modality':'text',\n"
            "    'contents':['diagnostic anchor A'],\n"
            "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
            "  },\n"
            "  {\n"
            "    'id':'diag-B', 'kind':'semantic','modality':'text',\n"
            "    'contents':['diagnostic anchor B'],\n"
            "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
            "  }\n"
            "]\n"
            "w = requests.post(f'{BASE}/write', json={'entries': entries}, headers=headers, timeout=20)\n"
            "print('POST /write', w.status_code, w.text[:300])\n"
            "lnk = requests.post(f'{BASE}/link', json={'src_id':'diag-A','dst_id':'diag-B','rel_type':'equivalence','confirm': True}, headers=headers, timeout=20)\n"
            "print('POST /link', lnk.status_code, lnk.text[:300])\n"
            "body = {\n"
            "  'query':'diagnostic anchor A', 'topk': 5, 'expand_graph': True,\n"
            "  'filters': {\n"
            "     'user_id':['performance_test_user'], 'memory_domain':'system_validation', 'run_id':'diag_run',\n"
            "     'rel_types':['equivalence']\n"
            "   }\n"
            "}\n"
            "s = requests.post(f'{BASE}/search', json=body, timeout=30)\n"
            "print('POST /search', s.status_code)\n"
            "try:\n"
            "    data = s.json()\n"
            "    print('neighbors(diag-A):', data.get('neighbors',{}).get('diag-A', []))\n"
            "    hits = data.get('hits', [])\n"
            "    print('hits:', [(h.get('id'), round(float(h.get('score',0.0)),3)) for h in hits])\n"
            "except Exception as e:\n"
            "    print('parse search json failed:', e, s.text[:500])\n"
        ),
    )

    cell3 = v4.new_code_cell(
        metadata={"tags": ["diag", "audit-json"]},
        source=(
            "# 审计 VG/Memory 完整导出的 JSON（若存在）\n"
            "import os, json\n"
            "base_dir = 'Experiment/.artifacts/visual'\n"
            "def _summarize(path: str):\n"
            "    try:\n"
            "        with open(path, 'r', encoding='utf-8') as f:\n"
            "            data = json.load(f)\n"
            "        edges = data.get('edges') or data.get('links') or []\n"
            "        types = {}\n"
            "        sample = []\n"
            "        for ed in edges:\n"
            "            if isinstance(ed, dict):\n"
            "                r = ed.get('rel') or ed.get('rel_type') or ed.get('type') or '?'\n"
            "            elif isinstance(ed, (list, tuple)) and len(ed) >= 3:\n"
            "                r = ed[2]\n"
            "            else:\n"
            "                r = '?'\n"
            "            types[r] = types.get(r,0)+1\n"
            "            if len(sample) < 5: sample.append(ed)\n"
            "        print(os.path.basename(path), 'edges=', len(edges), 'by_type=', {k: types[k] for k in sorted(types)})\n"
            "        print('sample:', sample)\n"
            "    except FileNotFoundError:\n"
            "        print(os.path.basename(path), 'not found')\n"
            "    except Exception as e:\n"
            "        print('failed to read', path, e)\n"
            "_summarize(os.path.join(base_dir, 'vg_graph_full.json'))\n"
            "_summarize(os.path.join(base_dir, 'memory_graph_full.json'))\n"
        ),
    )

    # Ensure Qdrant collections exist (dim/layout alignment)
    cell0 = v4.new_code_cell(
        metadata={"tags": ["diag", "ensure-collections"]},
        source=(
            "# 确保向量集合存在（避免维度/集合不存在导致 /write 500）\n"
            "import os, requests\n"
            "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
            "r = requests.post(f'{BASE}/admin/ensure_collections', timeout=30)\n"
            "print('POST /admin/ensure_collections', r.status_code, r.text[:300])\n"
        ),
    )

    # Write-with-vectors variant to bypass server-side embedding dependency
    cell2b = v4.new_code_cell(
        metadata={"tags": ["diag", "write-link-vectors"]},
        source=(
            "# /write（带文本向量1536维）+ /link(confirm=true) + /search 验证邻居\n"
            "import os, requests, json\n"
            "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
            "headers = {}\n"
            "tok = os.getenv('MEMORY_API_TOKEN')\n"
            "if tok: headers['X-API-Token'] = tok\n"
            "dim = 1536\n"
            "vec = [0.0]*dim\n"
            "entries = [\n"
            "  {\n"
            "    'id':'diag-VA', 'kind':'semantic','modality':'text',\n"
            "    'contents':['diagnostic anchor A'], 'vectors': {'text': vec},\n"
            "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
            "  },\n"
            "  {\n"
            "    'id':'diag-VB', 'kind':'semantic','modality':'text',\n"
            "    'contents':['diagnostic anchor B'], 'vectors': {'text': vec},\n"
            "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
            "  }\n"
            "]\n"
            "w = requests.post(f'{BASE}/write', json={'entries': entries}, headers=headers, timeout=30)\n"
            "print('POST /write(vectors)', w.status_code, w.text[:300])\n"
            "lnk = requests.post(f'{BASE}/link', json={'src_id':'diag-VA','dst_id':'diag-VB','rel_type':'equivalence','confirm': True}, headers=headers, timeout=30)\n"
            "print('POST /link', lnk.status_code, lnk.text[:300])\n"
            "body = {\n"
            "  'query':'diagnostic anchor A', 'topk': 5, 'expand_graph': True,\n"
            "  'filters': {\n"
            "     'user_id':['performance_test_user'], 'memory_domain':'system_validation', 'run_id':'diag_run',\n"
            "     'rel_types':['equivalence']\n"
            "   }\n"
            "}\n"
            "s = requests.post(f'{BASE}/search', json=body, timeout=30)\n"
            "print('POST /search', s.status_code)\n"
            "try:\n"
            "    data = s.json()\n"
            "    print('neighbors(diag-VA):', data.get('neighbors',{}).get('diag-VA', []))\n"
            "    hits = data.get('hits', [])\n"
            "    print('hits:', [(h.get('id'), round(float(h.get('score',0.0)),3)) for h in hits])\n"
            "except Exception as e:\n"
            "    print('parse search json failed:', e, s.text[:500])\n"
        ),
    )

    return [header, cell0, cell1, cell2, cell2b, cell3]


def main() -> None:
    import os
    import nbformat as nbf
    if len(sys.argv) < 2:
        print("Usage: python scripts/patch_notebook_graph_diag.py <notebook.ipynb>")
        sys.exit(1)
    path = sys.argv[1]
    if not os.path.exists(path):
        print(f"Notebook not found: {path}")
        sys.exit(2)
    nb = nbf.read(path, as_version=4)
    cells = build_cells()
    nb.cells.extend(cells)
    # normalize to ensure cell ids exist (avoid future hard errors)
    try:
        nbf.validate(nb)
    except Exception:
        pass
    nbf.write(nb, path)
    print(f"Appended {len(cells)} cells to {path}")


if __name__ == "__main__":
    main()
