from __future__ import annotations

import asyncio
import time

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_offer_queue_full_with_rate_limit():
    """When rate limiter blocks before queue.get(), queue should back up and offer() returns False when full."""
    cfg = OrchestratorConfig(
        concurrency=1,
        parallel_videos=1,
        queue_maxsize=1,
        rate_limit_per_sec=0.01,  # very low, consumer waits long before get
        summary_sample=0.0,
        max_retries=1,
        backoff_base_ms=1,
        backoff_max_ms=2,
    )
    orch = Orchestrator(cfg)

    def probe(ctx):
        # trivial probe
        return {"ok": True}

    orch.define_dag([("probe", probe, [])])

    async def run_case():
        orch.start_serving()
        ok1 = orch.offer("/tmp/a.mp4")
        ok2 = orch.offer("/tmp/b.mp4")
        # second offer should fail since queue_maxsize=1 and consumer hasn't consumed yet (rate limiter blocks)
        return ok1, ok2

    ok1, ok2 = asyncio.run(run_case())
    assert ok1 is True
    assert ok2 is False


def test_rate_limit_spacing():
    """Videos should be scheduled no faster than rate_limit_per_sec."""
    rate = 5.0  # 5 per second -> ~0.2s spacing
    cfg = OrchestratorConfig(
        concurrency=1,
        parallel_videos=2,
        queue_maxsize=10,
        rate_limit_per_sec=rate,
        summary_sample=0.0,
        max_retries=1,
        backoff_base_ms=1,
        backoff_max_ms=2,
    )
    orch = Orchestrator(cfg)

    starts = {}

    def probe(ctx):
        # record start time per video
        vp = ctx.get("video_path")
        starts[vp] = time.perf_counter()
        return {"ok": True}

    orch.define_dag([("probe", probe, [])])

    async def run_case():
        orch.start_serving()
        for p in ["/tmp/a.mp4", "/tmp/b.mp4", "/tmp/c.mp4"]:
            assert orch.offer(p) is True
        await orch.drain()

    asyncio.run(run_case())
    # ensure we recorded all three
    assert len(starts) == 3
    # extract times in submission order
    t1, t2, t3 = (starts["/tmp/a.mp4"], starts["/tmp/b.mp4"], starts["/tmp/c.mp4"])
    # minimum spacing should be roughly >= 1/rate with a small tolerance for scheduling
    min_gap = 1.0 / rate
    assert (t2 - t1) >= (min_gap * 0.75)
    assert (t3 - t2) >= (min_gap * 0.75)

