from __future__ import annotations

import argparse
import asyncio
import glob
import os
import statistics
import time
from typing import Dict, Any, List

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps


def discover_files(root: str, pattern: str) -> List[str]:
    paths = sorted(glob.glob(os.path.join(root, pattern)))
    return [p for p in paths if os.path.isfile(p)]


def make_mock_dag(lat_ms: int):
    async def _sleep(ctx: Dict[str, Any]):
        await asyncio.sleep(lat_ms / 1000.0)
        return {"ok": True}

    return [
        ("probe", lambda ctx: _sleep(ctx), []),
        ("slice", lambda ctx: _sleep(ctx), ["probe"]),
        ("vision", lambda ctx: _sleep(ctx), ["slice"]),
        ("audio", lambda ctx: _sleep(ctx), ["slice"]),
        ("fusion", lambda ctx: _sleep(ctx), ["vision", "audio"]),
        ("build_graph", lambda ctx: _sleep(ctx), ["fusion"]),
        ("write_memory", lambda ctx: _sleep(ctx), ["build_graph"]),
        ("report", lambda ctx: _sleep(ctx), ["write_memory"]),
    ]


def make_real_dag():
    return [
        ("probe", lambda ctx: steps.step_probe(ctx), []),
        ("slice", lambda ctx: steps.step_slice(ctx), ["probe"]),
        ("vision", lambda ctx: steps.step_vision(ctx), ["slice"]),
        ("audio", lambda ctx: steps.step_audio(ctx), ["slice"]),
        ("semantic_enhance", lambda ctx: steps.step_semantic_enhance(ctx), ["vision", "audio"]),
        ("fusion", lambda ctx: steps.step_fusion(ctx), ["vision", "audio"]),
        ("build_graph", lambda ctx: steps.step_build_graph(ctx), ["fusion", "semantic_enhance"]),
        ("write_memory", lambda ctx: steps.step_write_memory(ctx), ["build_graph"]),
        ("report", lambda ctx: steps.step_report(ctx), ["write_memory"]),
    ]


async def run_file(path: str, orch: Orchestrator) -> float:
    t0 = time.perf_counter()
    await orch.process_video(path, routing_ctx={})
    return (time.perf_counter() - t0) * 1000.0


async def run_many(paths: List[str], mock: bool, concurrency: int, lat_ms: int) -> List[float]:
    cfg = OrchestratorConfig(concurrency=concurrency)
    orch = Orchestrator(cfg)
    if mock:
        orch.define_dag(make_mock_dag(lat_ms))
    else:
        orch.define_dag(make_real_dag())

    sem = asyncio.Semaphore(concurrency)
    lats: List[float] = []

    async def _one(p: str):
        async with sem:
            ms = await run_file(p, orch)
            lats.append(ms)

    await asyncio.gather(*[_one(p) for p in paths])
    return lats


def main():
    ap = argparse.ArgumentParser(description="Concurrent bench for Memorization Agent")
    ap.add_argument("--dir", type=str, default=".")
    ap.add_argument("--pattern", type=str, default="*.mp4")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--mock", action="store_true", default=True)
    ap.add_argument("--lat_ms", type=int, default=10)
    args = ap.parse_args()

    files = discover_files(args.dir, args.pattern)[: args.limit]
    if not files:
        print("No files found; generating synthetic list for mock mode")
        files = [f"mock_{i}.mp4" for i in range(args.limit)]
        args.mock = True

    lats = asyncio.run(run_many(files, args.mock, args.concurrency, args.lat_ms))
    lats_sorted = sorted(lats)
    def pct(p):
        k = max(0, min(len(lats_sorted) - 1, int(len(lats_sorted) * p) - 1))
        return lats_sorted[k]
    dur = sum(lats) / 1000.0
    rps = len(lats) / dur if dur > 0 else 0
    print(f"files={len(lats)} concurrency={args.concurrency} RPS={rps:.2f} P50={pct(0.5):.2f}ms P95={pct(0.95):.2f}ms P99={pct(0.99):.2f}ms Mean={statistics.mean(lats):.2f}ms")


if __name__ == "__main__":
    main()

