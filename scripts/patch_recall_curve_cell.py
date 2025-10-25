from __future__ import annotations

import json
import sys
from typing import Any, List


NEW_CODE = (
    "# Recall vs Threshold (HTTP) – English labels, no asyncio.run()\n"
    "import os, requests, statistics, matplotlib.pyplot as plt\n"
    "BASE=os.getenv('MEMORY_API_BASE','http://127.0.0.1:8000')\n"
    "SCOPE={'user_id':['bench_user'],'memory_domain':'bench','run_id':'bench_session'}\n"
    "# Ensure collections\n"
    "try:\n"
    "    rc=requests.post(f'{BASE}/admin/ensure_collections', timeout=10)\n"
    "    print('ensure_collections', rc.status_code)\n"
    "except Exception as e:\n"
    "    print('ensure_collections failed:', e)\n"
    "# Seed edges for graph expansion (equivalence)\n"
    "try:\n"
    "    ent=[\n"
    "      {'kind':'semantic','modality':'text','contents':['rt seed A'],'metadata':SCOPE},\n"
    "      {'kind':'semantic','modality':'text','contents':['rt seed B'],'metadata':SCOPE},\n"
    "    ]\n"
    "    w=requests.post(f'{BASE}/write', json={'entries':ent}, timeout=15)\n"
    "    print('write', w.status_code)\n"
    "    def _id(q):\n"
    "        body={'query':q,'topk':1,'expand_graph':False,'filters':SCOPE}\n"
    "        s=requests.post(f'{BASE}/search', json=body, timeout=10)\n"
    "        return (s.json().get('hits') or [{}])[0].get('id') if s.status_code==200 else None\n"
    "    ida, idb = _id('rt seed A'), _id('rt seed B')\n"
    "    if ida and idb:\n"
    "        l=requests.post(f'{BASE}/link', json={'src_id':ida,'dst_id':idb,'rel_type':'equivalence','confirm':True}, timeout=10)\n"
    "        print('link', l.status_code)\n"
    "except Exception as e:\n"
    "    print('seed edges failed:', e)\n"
    "# Queries (English-only to avoid font issues)\n"
    "queries=['living room tv remote','couch and popcorn','person holding remote','playing cards on table','tablet and phone on coffee table']\n"
    "thresholds=[None,0.0,0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9]\n"
    "avg_hits=[]; avg_neighbors=[]\n"
    "for thr in thresholds:\n"
    "    hlist=[]; nlist=[]\n"
    "    for q in queries:\n"
    "        body={'query':q,'topk':10,'expand_graph':True,'filters':SCOPE}\n"
    "        if thr is not None: body['threshold']=thr\n"
    "        r=requests.post(f'{BASE}/search', json=body, timeout=15)\n"
    "        if r.status_code!=200:\n"
    "            hlist.append(0); nlist.append(0); continue\n"
    "        data=r.json(); hits=data.get('hits') or []\n"
    "        neighbors=data.get('neighbors') or {}\n"
    "        hlist.append(len(hits))\n"
    "        nlist.append(sum(len(v) for v in neighbors.values()))\n"
    "    avg_hits.append(statistics.mean(hlist))\n"
    "    avg_neighbors.append(statistics.mean(nlist))\n"
    "print('avg_hits@10 by threshold:', list(zip(thresholds, [round(x,2) for x in avg_hits])))\n"
    "print('avg_graph_neighbors by threshold:', list(zip(thresholds, [round(x,2) for x in avg_neighbors])))\n"
    "# Plot\n"
    "plt.figure(figsize=(7,4)); plt.plot([str(t) for t in thresholds], avg_hits, marker='o', label='Avg Hits@10');\n"
    "plt.plot([str(t) for t in thresholds], avg_neighbors, marker='s', label='Avg Graph Neighbors');\n"
    "plt.title('Recall vs Threshold'); plt.xlabel('Score Threshold'); plt.ylabel('Average (per query)'); plt.grid(True, linestyle='--', alpha=0.5); plt.legend(); plt.show()\n"
)


def patch_cell(nb_path: str) -> None:
    with open(nb_path, "r", encoding="utf-8") as f:
        nb = json.load(f)
    target_idx: int | None = None
    for i, cell in enumerate(nb.get("cells", [])):
        src = cell.get("source", [])
        if isinstance(src, list):
            txt = "".join(src)
        else:
            txt = str(src)
        # find the CN title used in the notebook for this curve block
        if "命中率与分数阈值曲线" in txt or "分数阈值" in txt:
            target_idx = i
            break
    if target_idx is None:
        # append new cell at end if not found
        nb.setdefault("cells", []).append({
            "cell_type": "code",
            "metadata": {"tags": ["diag", "recall-threshold-http"]},
            "source": NEW_CODE,
            "outputs": [],
            "execution_count": None,
        })
    else:
        nb["cells"][target_idx]["source"] = NEW_CODE
        nb["cells"][target_idx]["metadata"] = {"tags": ["diag", "recall-threshold-http"]}
    with open(nb_path, "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=2)
    print("patched")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/patch_recall_curve_cell.py <notebook.ipynb>")
        sys.exit(1)
    patch_cell(sys.argv[1])

