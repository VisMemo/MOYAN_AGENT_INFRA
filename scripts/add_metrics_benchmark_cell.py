from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_metrics_benchmark_cell.py <notebook.ipynb>")
        raise SystemExit(1)
    p = sys.argv[1]
    nb = nbf.read(p, as_version=4)
    v4 = nbf.v4
    src = (
        "# Metrics Benchmark: write/search latency, throughput, recall, graph coverage (EN labels)\n"
        "import os, time, json, statistics, requests\n"
        "BASE=os.getenv('MEMORY_API_BASE','http://127.0.0.1:8000')\n"
        "def _write(items):\n"
        "    t=[]\n"
        "    ok=0\n"
        "    for ent in items:\n"
        "        t0=time.perf_counter()\n"
        "        r=requests.post(f'{BASE}/write', json={'entries':[ent]}, timeout=30)\n"
        "        dt=(time.perf_counter()-t0)*1000\n"
        "        t.append(dt)\n"
        "        ok+=1 if r.status_code==200 else 0\n"
        "    return {'ok':ok,'lat_ms':t}\n"
        "def _search(q, filters=None):\n"
        "    t0=time.perf_counter()\n"
        "    r=requests.post(f'{BASE}/search', json={'query':q,'topk':10,'expand_graph':True,'filters':(filters or {})}, timeout=30)\n"
        "    dt=(time.perf_counter()-t0)*1000\n"
        "    hits=(r.json() or {}).get('hits',[]) if r.status_code==200 else []\n"
        "    neighbors=(r.json() or {}).get('neighbors',{}) if r.status_code==200 else {}\n"
        "    return {'ok': r.status_code==200, 'lat_ms':dt, 'hits':hits, 'neighbors':neighbors}\n"
        "# 1) Write 100 text entries with vectors (1536-dim zeros)\n"
        "dim=1536\n"
        "vec=[0.0]*dim\n"
        "items=[{'kind':'semantic','modality':'text','contents':[f'bench item {i}'],'vectors':{'text':vec},'metadata':{'user_id':['bench_user'],'memory_domain':'bench','run_id':'bench_session'}} for i in range(100)]\n"
        "wr=_write(items)\n"
        "print('Write: ok',wr['ok'],'median(ms)=',round(statistics.median(wr['lat_ms']),2),'p95(ms)=', round(sorted(wr['lat_ms'])[int(0.95*len(wr['lat_ms']))],2),'throughput(ops/s)=', round(100.0/(sum(wr['lat_ms'])/1000.0),2))\n"
        "# 2) Search latency (5 queries)\n"
        "queries=['bench item 1','bench item 50','bench item 99','sofa tv remote','living room tv']\n"
        "s_lat=[]; s_hits=[]; s_nbr=[]\n"
        "flt={'user_id':['bench_user'],'memory_domain':'bench','run_id':'bench_session'}\n"
        "for q in queries:\n"
        "    sr=_search(q, flt)\n"
        "    s_lat.append(sr['lat_ms'])\n"
        "    s_hits.append(len(sr['hits']))\n"
        "    s_nbr.append(sum(len(v) for v in (sr['neighbors'] or {}).values()))\n"
        "print('Search: avg_lat(ms)=', round(statistics.mean(s_lat),2),'hits@10=', s_hits,'graph_neighbors=', s_nbr)\n"
        "# 3) Qdrant collection info (dim check)\n"
        "try:\n"
        "    qc=requests.get('http://localhost:6333/collections/memory_text', timeout=5).json()\n"
        "    vcfg = qc.get('result',{}).get('config',{}).get('params',{}).get('vectors',{})\n"
        "    size = vcfg.get('size',None) if isinstance(vcfg,dict) else None\n"
        "    print('Qdrant vectors.size=',size)\n"
        "except Exception as e:\n"
        "    print('Qdrant info failed:', e)\n"
    )
    nb.cells.append(v4.new_code_cell(metadata={'tags':['diag','metrics-benchmark']}, source=src))
    nbf.write(nb, p)
    print('Appended metrics-benchmark cell')


if __name__ == '__main__':
    main()

