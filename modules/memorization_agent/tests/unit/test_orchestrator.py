from __future__ import annotations

import asyncio
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_orchestrator_pipeline_with_retries():
    cfg = OrchestratorConfig(concurrency=1, max_retries=2, backoff_base_ms=1, backoff_max_ms=2)
    orch = Orchestrator(cfg)

    order = []
    failed_once = {"vision": False}

    def probe(video_path: str):
        order.append("probe")
        return {"meta": 1}

    def slice_fn(video_path: str, meta):
        order.append("slice")
        return {"sliced": True}

    def vision(sliced):
        order.append("vision")
        if not failed_once["vision"]:
            failed_once["vision"] = True
            raise RuntimeError("transient vision error")
        return {"v": 1}

    def audio(sliced):
        order.append("audio")
        return {"a": 1}

    def fusion(vres, ares):
        order.append("fusion")
        return {"fused": True}

    def build_graph(fused):
        order.append("build_graph")
        return {"vg": True}

    def write_memory(vg):
        order.append("write_memory")
        return True, {"written": 3}

    def report(stats):
        order.append("report")
        return stats

    orch.set_steps(
        probe=probe,
        slice_fn=slice_fn,
        vision=vision,
        audio=audio,
        fusion=fusion,
        build_graph=build_graph,
        write_memory=write_memory,
        report=report,
    )

    res = asyncio.run(orch.process_video("/tmp/x.mp4"))
    assert res["ok"] is True
    # ensure order is respected and vision retried
    assert order[0:2] == ["probe", "slice"]
    assert order.count("vision") == 2
    assert order[-1] == "report"

