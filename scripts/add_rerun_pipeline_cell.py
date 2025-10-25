from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_rerun_pipeline_cell.py <notebook.ipynb>")
        raise SystemExit(1)
    p = sys.argv[1]
    nb = nbf.read(p, as_version=4)
    v4 = nbf.v4
    code = (
        "# Rebuild edges for perf scope by re-running pipeline (English output)\n"
        "import os, asyncio, time\n"
        "from modules.memorization_agent.application import pipeline_steps as steps\n"
        "VIDEO_PATH = os.getenv('VIDEO_PATH', '/Users/zhaoxiang/Downloads/living_room_01.mp4')\n"
        "SCOPE = { 'user_id':['performance_test_user'], 'memory_domain':'system_validation', 'run_id': os.getenv('PERF_RUN_ID','perf_test_auto') }\n"
        "ctx = {'video_path': VIDEO_PATH, 'routing_ctx': SCOPE}\n"
        "print('Video:', VIDEO_PATH); print('Scope:', SCOPE)\n"
        "async def run_all():\n"
        "    t=time.perf_counter()\n"
        "    await steps.step_probe(ctx); await steps.step_slice(ctx); await steps.step_vision(ctx); await steps.step_audio(ctx); await steps.step_fusion(ctx)\n"
        "    await steps.step_semantic_enhance(ctx); await steps.step_build_graph(ctx)\n"
        "    ok, wr = await steps.step_write_memory(ctx)\n"
        "    print('WriteMemory ok=', ok, 'details=', wr)\n"
        "    print('Elapsed(s)=', round(time.perf_counter()-t,2))\n"
        "try:\n"
        "    await run_all()\n"
        "except SyntaxError:\n"
        "    # In some IPython versions, top-level await not enabled; fallback to nest_asyncio if available\n"
        "    import nest_asyncio, asyncio as _aio; nest_asyncio.apply(); _aio.get_event_loop().run_until_complete(run_all())\n"
    )
    nb.cells.append(v4.new_code_cell(metadata={'tags':['diag','rerun-pipeline-perf']}, source=code))
    nbf.write(nb, p)
    print('Appended rerun-pipeline-perf cell')


if __name__ == '__main__':
    main()

