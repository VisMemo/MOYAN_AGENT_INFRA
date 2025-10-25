from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_one_click_validate_cell.py <notebook.ipynb>")
        raise SystemExit(1)
    p = sys.argv[1]
    nb = nbf.read(p, as_version=4)
    v4 = nbf.v4
    code = (
        "# One-click: rebuild edges for perf scope and validate (EN labels)\n"
        "import os, time, inspect, asyncio, requests\n"
        "from modules.memorization_agent.application import pipeline_steps as steps\n"
        "BASE=os.getenv('MEMORY_API_BASE','http://127.0.0.1:8000')\n"
        "VIDEO_PATH=os.getenv('VIDEO_PATH','/Users/zhaoxiang/Downloads/living_room_01.mp4')\n"
        "RUN_ID=os.getenv('PERF_RUN_ID','perf_test_auto')\n"
        "SCOPE={'user_id':['performance_test_user'],'memory_domain':'system_validation','run_id':RUN_ID}\n"
        "ctx={'video_path':VIDEO_PATH,'routing_ctx':SCOPE}\n"
        "print('Scope:', SCOPE)\n"
        "# -- rebuild edges via pipeline (auto-detect async/sync) --\n"
        "async def _run_step(fn, c):\n"
        "    if inspect.iscoroutinefunction(fn): return await fn(c)\n"
        "    r=fn(c);\n"
        "    if inspect.isawaitable(r): return await r\n"
        "    return r\n"
        "async def _rebuild():\n"
        "    t=time.perf_counter()\n"
        "    for name in ['step_probe','step_slice','step_vision','step_audio','step_fusion','step_semantic_enhance','step_build_graph']:\n"
        "        await _run_step(getattr(steps,name), ctx)\n"
        "        print(f'✓ {name} done')\n"
        "    ok, wr = await _run_step(steps.step_write_memory, ctx)\n"
        "    print('WriteMemory ok=', ok, 'details=', wr)\n"
        "    print('Elapsed(s)=', round(time.perf_counter()-t,2))\n"
        "# run with Jupyter loop support\n"
        "try:\n"
        "    import nest_asyncio\n"
        "    try:\n"
        "        loop=asyncio.get_running_loop(); nest_asyncio.apply(); loop.run_until_complete(_rebuild())\n"
        "    except RuntimeError:\n"
        "        asyncio.run(_rebuild())\n"
        "except Exception:\n"
        "    asyncio.run(_rebuild())\n"
        "# -- validation (HTTP) --\n"
        "q='living room tv remote'\n"
        "body={'query':q,'topk':10,'expand_graph':True,'filters':SCOPE}\n"
        "r=requests.post(f'{BASE}/search', json=body, timeout=30)\n"
        "print('search status', r.status_code)\n"
        "data=r.json() if r.status_code==200 else {}\n"
        "hits=data.get('hits',[])\n"
        "sid=hits[0]['id'] if hits else None\n"
        "nbr=(data.get('neighbors') or {}).get(sid,[]) if sid else []\n"
        "print('hits@10=', len(hits),'neighbors(seed)=', len(nbr))\n"
    )
    nb.cells.append(v4.new_code_cell(metadata={'tags':['diag','one-click-validate']}, source=code))
    nbf.write(nb, p)
    print('Appended one-click-validate cell')


if __name__ == '__main__':
    main()

