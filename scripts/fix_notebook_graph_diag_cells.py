from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/fix_notebook_graph_diag_cells.py <notebook.ipynb>")
        sys.exit(1)
    p = sys.argv[1]
    nb = nbf.read(p, as_version=4)
    v4 = nbf.v4
    updated = 0
    for c in nb.cells:
        tags = (c.get('metadata') or {}).get('tags', [])
        if 'write-link-vectors' in tags:
            c['source'] = (
                "# /write（服务端生成文本向量）→ 搜索取ID → /link(confirm=true) 建 equivalence → /search(expand_graph) 打印邻居\n"
                "import os, requests, json, time\n"
                "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
                "headers = {}\n"
                "tok = os.getenv('MEMORY_API_TOKEN')\n"
                "if tok: headers['X-API-Token'] = tok\n"
                "entries = [\n"
                "  {\n"
                "    'kind':'semantic','modality':'text',\n"
                "    'contents':['diagnostic anchor A'],\n"
                "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
                "  },\n"
                "  {\n"
                "    'kind':'semantic','modality':'text',\n"
                "    'contents':['diagnostic anchor B'],\n"
                "    'metadata':{'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':'diag_run','source':'diag'}\n"
                "  }\n"
                "]\n"
                "w = requests.post(f'{BASE}/write', json={'entries': entries}, headers=headers, timeout=30)\n"
                "print('POST /write', w.status_code, w.text[:300])\n"
                "# 取回两个ID（通过各自的查询）\n"
                "def _find_id(txt):\n"
                "    body = {\n"
                "      'query': txt, 'topk': 1, 'expand_graph': False,\n"
                "      'filters': {'user_id':['performance_test_user'], 'memory_domain':'system_validation', 'run_id':'diag_run'}\n"
                "    }\n"
                "    s = requests.post(f'{BASE}/search', json=body, timeout=30)\n"
                "    if s.status_code>=400:\n"
                "        print('find_id search failed', s.status_code, s.text[:200]); return None\n"
                "    d = s.json(); hits = d.get('hits') or []\n"
                "    return hits[0]['id'] if hits else None\n"
                "idA = _find_id('diagnostic anchor A')\n"
                "idB = _find_id('diagnostic anchor B')\n"
                "print('ids', idA, idB)\n"
                "if idA and idB:\n"
                "    lnk = requests.post(f'{BASE}/link', json={'src_id':idA,'dst_id':idB,'rel_type':'equivalence','confirm': True}, headers=headers, timeout=30)\n"
                "    print('POST /link', lnk.status_code, lnk.text[:300])\n"
                "# 最终搜索 + 邻居打印（以 A 为 query 种子）\n"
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
                "    hits = data.get('hits', [])\n"
                "    sid = hits[0]['id'] if hits else idA\n"
                "    print('neighbors(seed):', (data.get('neighbors') or {}).get(sid, []))\n"
                "    print('hits:', [(h.get('id'), round(float(h.get('score',0.0)),3)) for h in hits])\n"
                "except Exception as e:\n"
                "    print('parse search json failed:', e, s.text[:500])\n"
            )
            updated += 1
        if 'write-link' in tags:
            # remove explicit id fields to let service assign UUID
            src = ''.join(c.get('source', [])) if isinstance(c.get('source'), list) else c.get('source', '')
            if "'id':" in src:
                c['source'] = src.replace("'id':'diag-A', ", "").replace("'id':'diag-B', ", "")
                updated += 1
    try:
        nbf.validate(nb)
    except Exception:
        pass
    nbf.write(nb, p)
    print(f"Updated cells: {updated}")


if __name__ == '__main__':
    main()
