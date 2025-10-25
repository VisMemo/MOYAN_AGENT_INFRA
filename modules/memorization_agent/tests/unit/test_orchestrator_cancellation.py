from __future__ import annotations

import asyncio
import time

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_orchestrator_cancel_run():
    cfg = OrchestratorConfig(concurrency=1, max_retries=1, backoff_base_ms=1, backoff_max_ms=2, step_timeout_ms=50)
    orch = Orchestrator(cfg)

    async def long_step(ctx):
        await asyncio.sleep(0.2)
        return {"ok": True}

    orch.define_dag([
        ("probe", lambda ctx: {"meta": True}, []),
        ("long", long_step, ["probe"]),
    ])

    async def run_and_cancel():
        task = asyncio.create_task(orch.process_video("/tmp/dummy.mp4"))
        # small delay then cancel
        await asyncio.sleep(0.05)
        orch.request_cancel()
        return await task

    res = asyncio.run(run_and_cancel())
    assert res["ok"] is False
