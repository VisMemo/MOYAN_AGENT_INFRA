from __future__ import annotations

import logging
import asyncio


def test_orchestrator_step_error_logging(caplog):
    from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig

    def _boom_probe(vp: str):
        raise RuntimeError("probe failed")

    # dummy steps won't be called due to probe failure
    o = Orchestrator(OrchestratorConfig(max_retries=2, backoff_base_ms=1, backoff_max_ms=2))
    o.set_steps(
        probe=_boom_probe,
        slice_fn=lambda vp, meta: {},
        vision=lambda ctx: {},
        audio=lambda ctx: {},
        fusion=lambda v, a: {},
        build_graph=lambda f: {},
        write_memory=lambda vg: (True, {}),
        report=lambda s: s,
    )
    caplog.set_level(logging.ERROR)
    loop = asyncio.get_event_loop()
    res = loop.run_until_complete(o.process_video("v.mp4"))
    assert not res.get("ok")
    msgs = [r.msg for r in caplog.records]
    assert "mema.step.error" in msgs or any("mema.step.error" in m for m in msgs)

