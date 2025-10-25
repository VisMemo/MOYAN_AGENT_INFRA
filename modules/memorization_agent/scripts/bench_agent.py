from __future__ import annotations

"""
Micro bench for Memorization Agent orchestrator without heavy deps.
Runs a synthetic DAG with sleep to simulate work; prints P50/P95/P99.
"""

import argparse
import asyncio
import random
import statistics
import time
from typing import Dict, Any

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def make_dag(lat_ms: int):
    async def _sleep_step(ctx: Dict[str, Any]):
        await asyncio.sleep(lat_ms / 1000.0)
        return {"ok": True}

    return [
        ("probe", lambda ctx: _sleep_step(ctx), []),
        ("slice", lambda ctx: _sleep_step(ctx), ["probe"]),
        ("vision", lambda ctx: _sleep_step(ctx), ["slice"]),
        ("audio", lambda ctx: _sleep_step(ctx), ["slice"]),
        ("fusion", lambda ctx: _sleep_step(ctx), ["vision", "audio"]),
        ("build_graph", lambda ctx: _sleep_step(ctx), ["fusion"]),
        ("write_memory", lambda ctx: _sleep_step(ctx), ["build_graph"]),
        ("report", lambda ctx: _sleep_step(ctx), ["write_memory"]),
    ]


async def run_once(lat_ms: int, timeout_ms: int, concurrency: int) -> float:
    cfg = OrchestratorConfig(concurrency=concurrency, step_timeout_ms=timeout_ms)
    orch = Orchestrator(cfg)
    orch.define_dag(make_dag(lat_ms))
    t0 = time.perf_counter()
    await orch.process_video("/dev/null")
    return (time.perf_counter() - t0) * 1000.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--lat_ms", type=int, default=10)
    ap.add_argument("--timeout_ms", type=int, default=2000)
    ap.add_argument("--concurrency", type=int, default=2)
    args = ap.parse_args()

    lats = []
    for i in range(args.runs):
        ms = asyncio.run(run_once(args.lat_ms, args.timeout_ms, args.concurrency))
        lats.append(ms)
    lats_sorted = sorted(lats)
    def pct(p):
        k = max(0, min(len(lats_sorted) - 1, int(len(lats_sorted) * p) - 1))
        return lats_sorted[k]
    print(f"runs={len(lats)} P50={pct(0.5):.2f}ms P95={pct(0.95):.2f}ms P99={pct(0.99):.2f}ms Mean={statistics.mean(lats):.2f}ms")


if __name__ == "__main__":
    main()

