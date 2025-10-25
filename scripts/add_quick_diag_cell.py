from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_quick_diag_cell.py <notebook.ipynb>")
        sys.exit(1)
    p = sys.argv[1]
    nb = nbf.read(p, as_version=4)
    v4 = nbf.v4
    cell = v4.new_code_cell(
        metadata={"tags": ["diag", "quick-check"]},
        source=(
            "# 快速诊断：检查图后端健康、自动取回ID并直接读取邻居（绕过作用域过滤）\n"
            "import os, requests, json\n"
            "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
            "print('BASE', BASE)\n"
            "# 1) 健康检查：确认 graph 是否 ok\n"
            "try:\n"
            "    h = requests.get(f'{BASE}/health', timeout=5)\n"
            "    print('GET /health', h.status_code, h.text[:300])\n"
            "except Exception as e:\n"
            "    print('GET /health failed:', e)\n"
            "# 2) 搜索取回种子ID（diagnostic anchor A）\n"
            "seed_id = None\n"
            "try:\n"
            "    body = {\n"
            "      'query':'diagnostic anchor A', 'topk': 5, 'expand_graph': False,\n"
            "      'filters': {'user_id':['performance_test_user'], 'memory_domain':'system_validation', 'run_id':'diag_run'}\n"
            "    }\n"
            "    s = requests.post(f'{BASE}/search', json=body, timeout=20)\n"
            "    print('POST /search(seed)', s.status_code)\n"
            "    d = s.json()\n"
            "    hits = d.get('hits') or []\n"
            "    if hits:\n"
            "        seed_id = hits[0].get('id')\n"
            "    print('seed_id', seed_id)\n"
            "except Exception as e:\n"
            "    print('seed search failed:', e)\n"
            "# 3) 直接读取邻居（绕过 user/domain 限制），验证是否真的有边\n"
            "if seed_id:\n"
            "    try:\n"
            "        payload = {'seed_id': seed_id, 'rel_whitelist': ['EQUIVALENCE','DESCRIBES','TEMPORAL_NEXT','CO_OCCURS','APPEARS_IN'], 'max_hops': 1, 'cap': 20}\n"
            "        r = requests.post(f'{BASE}/admin/diag_neighbors', json=payload, timeout=20)\n"
            "        print('POST /admin/diag_neighbors', r.status_code)\n"
            "        print(r.text[:800])\n"
            "    except Exception as e:\n"
            "        print('diag_neighbors failed:', e)\n"
            "else:\n"
            "    print('no seed_id; skip diag_neighbors')\n"
        ),
    )
    nb.cells.append(cell)
    try:
        nbf.validate(nb)
    except Exception:
        pass
    nbf.write(nb, p)
    print('Appended quick-check cell at end.')


if __name__ == '__main__':
    main()

