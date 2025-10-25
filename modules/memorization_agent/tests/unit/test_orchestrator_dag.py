from __future__ import annotations

import asyncio
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_orchestrator_dag_parallel_order():
    cfg = OrchestratorConfig(concurrency=2, max_retries=2, backoff_base_ms=1, backoff_max_ms=2, summary_sample=1.0)
    orch = Orchestrator(cfg)

    order = []

    def probe(ctx):
        order.append("probe")
        ctx["meta"] = {"fps": 30}
        return ctx["meta"]

    def slice_fn(ctx):
        order.append("slice")
        ctx["sliced"] = True
        return {"sliced": True}

    def vision(ctx):
        order.append("vision")
        return {"v": 1}

    def audio(ctx):
        order.append("audio")
        return {"a": 1}

    def fusion(ctx):
        order.append("fusion")
        # requires vision+audio results
        assert "vision" in ctx["results"] and "audio" in ctx["results"]
        return {"fused": True}

    def build_graph(ctx):
        order.append("build_graph")
        return {"vg": True}

    def write_memory(ctx):
        order.append("write_memory")
        return True, {"written": 2}

    def report(ctx):
        order.append("report")
        return {"ok": True}

    orch.define_dag([
        ("probe", probe, []),
        ("slice", slice_fn, ["probe"]),
        ("vision", vision, ["slice"]),
        ("audio", audio, ["slice"]),
        ("fusion", fusion, ["vision", "audio"]),
        ("build_graph", build_graph, ["fusion"]),
        ("write_memory", write_memory, ["build_graph"]),
        ("report", report, ["write_memory"]),
    ])

    res = asyncio.run(orch.process_video("/tmp/demo.mp4"))
    assert res["ok"] is True
    # Ensure vision/audio both executed after slice, fusion after both
    assert order.index("slice") < order.index("vision")
    assert order.index("slice") < order.index("audio")
    assert order.index("vision") < order.index("fusion")
    assert order.index("audio") < order.index("fusion")
    assert order[-1] == "report"

