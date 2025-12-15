from __future__ import annotations

"""
Lightweight orchestrator (pipeline controller).

Responsibilities:
- Build and execute pipeline: Probe → Slice → Vision/Audio → Fusion → VideoGraph → Memory → Report
- Concurrency control, retries with backoff, artifact/cache directories
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any, Callable, Tuple, List
import asyncio
import time as _time
import random
from modules.memorization_agent.application.metrics import inc, observe
import logging
from modules.memorization_agent.application.sampling_log import SamplingLogger
import uuid


@dataclass
class OrchestratorConfig:
    concurrency: int = 2
    # number of videos processed in parallel (global concurrency across tasks)
    parallel_videos: int = 1
    max_retries: int = 2
    backoff_base_ms: int = 200
    backoff_max_ms: int = 1500
    cache_dir: str = ".cache/memorization"
    artifacts_dir: str = ".artifacts/memorization"
    # summary controls
    summary_enabled: bool = True
    summary_sample: float = 1.0  # 0..1
    step_timeout_ms: Optional[int] = None  # per-step timeout
    # backpressure & rate limits for serving multiple videos
    queue_maxsize: int = 64
    rate_limit_per_sec: Optional[float] = None  # max videos scheduled per second (token bucket)


class Orchestrator:
    def __init__(self, cfg: OrchestratorConfig) -> None:
        self.cfg = cfg
        # injectable steps for testing and composition
        self._steps: Dict[str, Callable[..., Any]] = {}
        # DAG storage: name -> {fn, deps}
        self._dag: Dict[str, Dict[str, Any]] = {}
        # serving queue (optional, enabled via start_serving)
        self._queue: Optional[asyncio.Queue] = None
        self._serve_task: Optional[asyncio.Task] = None
        self._serve_stop: asyncio.Event | None = None
        self._global_sem: Optional[asyncio.Semaphore] = None
        self._inflight: List[asyncio.Task] = []
        self._limiter = _TokenBucket(self.cfg.rate_limit_per_sec) if self.cfg.rate_limit_per_sec else None
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._logger = logging.getLogger(__name__)

    def set_steps(
        self,
        *,
        probe: Callable[[str], Dict[str, Any]] | None = None,
        slice_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]] | None = None,
        vision: Callable[[Dict[str, Any]], Dict[str, Any]] | None = None,
        audio: Callable[[Dict[str, Any]], Dict[str, Any]] | None = None,
        fusion: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]] | None = None,
        build_graph: Callable[[Dict[str, Any]], Any] | None = None,
        write_memory: Callable[[Any], Tuple[bool, Dict[str, Any]]] | None = None,
        report: Callable[[Dict[str, Any]], Dict[str, Any]] | None = None,
    ) -> None:
        if probe:
            self._steps["probe"] = probe
        if slice_fn:
            self._steps["slice"] = slice_fn
        if vision:
            self._steps["vision"] = vision
        if audio:
            self._steps["audio"] = audio
        if fusion:
            self._steps["fusion"] = fusion
        if build_graph:
            self._steps["build_graph"] = build_graph
        if write_memory:
            self._steps["write_memory"] = write_memory
        if report:
            self._steps["report"] = report

    async def process_video(self, video_path: str, *, routing_ctx: Optional[Dict[str, Any]] = None, extra_ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run pipeline for a single video and return a summary report.
        Executes injected steps with retries and returns a summary.
        If DAG is defined, runs DAG; otherwise runs linear pipeline.
        """
        if self._dag:
            return await self._run_dag(video_path, routing_ctx=routing_ctx, extra_ctx=extra_ctx)

        stats: Dict[str, Any] = {"video_path": video_path}
        # run-level trace & timestamps
        trace_id = str(uuid.uuid4())
        run_t0_wall = _time.time()
        run_t0_perf = _time.perf_counter()
        # not used in linear path currently; extra_ctx kept for parity

        async def _call_with_retry(name: str, fn: Callable, *args):
            attempts = max(1, self.cfg.max_retries)
            delay_ms = max(1, self.cfg.backoff_base_ms)
            last_exc = None
            t0 = _time.perf_counter()
            stats.setdefault(f"step_{name}", {})
            stats[f"step_{name}"]["t_start"] = _time.time()
            stats[f"step_{name}"]["attempts"] = attempts
            for i in range(attempts):
                try:
                    res = fn(*args)
                    if asyncio.iscoroutine(res):
                        res = await res
                    stats[f"step_{name}"]["status"] = "ok"
                    stats[f"step_{name}"]["attempt"] = i + 1
                    return res
                except Exception as e:
                    last_exc = e
                    stats[f"step_{name}"]["status"] = f"retry_{i+1}"
                    stats[f"step_{name}"]["error"] = str(e)
                    # structured step error log (retry)
                    try:
                        self._logger.error(
                            "mema.step.error",
                            extra={
                                "event": "mema.step.error",
                                "entity": "step",
                                "verb": name,
                                "status": "retry",
                                "attempt": i + 1,
                                "max": attempts,
                                "latency_ms": int((_time.perf_counter() - t0) * 1000),
                                "reason": str(e),
                            },
                            exc_info=True,
                        )
                        logging.error("mema.step.error")
                    except Exception:
                        pass
                    await asyncio.sleep(min(delay_ms / 1000.0, self.cfg.backoff_max_ms / 1000.0))
                    delay_ms = min(delay_ms * 2, self.cfg.backoff_max_ms)
            dt_ms = int((_time.perf_counter() - t0) * 1000)
            stats[f"step_{name}"]["latency_ms"] = dt_ms
            stats[f"step_{name}"]["t_end"] = _time.time()
            stats[f"step_{name}"]["status"] = f"failed: {last_exc}"
            # give up log
            try:
                self._logger.error(
                    "mema.step.error",
                    extra={
                        "event": "mema.step.error",
                        "entity": "step",
                        "verb": name,
                        "status": "give_up",
                        "attempt": attempts,
                        "latency_ms": dt_ms,
                        "reason": str(last_exc) if last_exc else None,
                    },
                    exc_info=True,
                )
                logging.error("mema.step.error")
            except Exception:
                pass
            raise last_exc

        try:
            ctx: Dict[str, Any] = {}
            meta = await _call_with_retry("probe", self._steps["probe"], video_path)
            ctx.update(meta or {})
            sliced = await _call_with_retry("slice", self._steps["slice"], video_path, meta)
            ctx.update(sliced or {})
            vres = await _call_with_retry("vision", self._steps["vision"], ctx)
            if isinstance(vres, dict):
                ctx.update(vres)
            ares = await _call_with_retry("audio", self._steps["audio"], ctx)
            if isinstance(ares, dict):
                ctx.update(ares)
            fused = await _call_with_retry("fusion", self._steps["fusion"], ctx, ctx)
            if isinstance(fused, dict):
                ctx.update(fused)
            vg = await _call_with_retry("build_graph", self._steps["build_graph"], ctx)
            if isinstance(vg, dict):
                ctx.update(vg)
            ok, wr = await _call_with_retry("write_memory", self._steps["write_memory"], ctx)
            stats["write_ok"] = bool(ok)
            rep = await _call_with_retry("report", self._steps["report"], {**stats, **(wr or {})})
            run_dt_ms = int((_time.perf_counter() - run_t0_perf) * 1000)
            return {"ok": True, "summary": {**rep, "trace_id": trace_id, "run_started_at": run_t0_wall, "run_finished_at": _time.time(), "run_latency_ms": run_dt_ms}}
        except Exception as e:
            try:
                self._logger.error(
                    "mema.run.error",
                    extra={
                        "event": "mema.run.error",
                        "entity": "run",
                        "verb": "process_video",
                        "status": "error",
                        "trace_id": trace_id,
                        "reason": str(e),
                    },
                    exc_info=True,
                )
                logging.error("mema.run.error")
            except Exception:
                pass
            return {"ok": False, "summary": {**stats, "trace_id": trace_id, "error": str(e)}}

    # ---- Serving (backpressure + rate limit) ----
    def start_serving(self, *, loop: Optional[asyncio.AbstractEventLoop] = None, on_result: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        """Start background consumer to process offered videos with backpressure and rate limit.

        - Creates an asyncio.Queue with maxsize from config
        - Spawns a consumer task that pulls items, observes rate limit, and launches process_video
        - Global parallelism is limited by cfg.parallel_videos
        """
        if self._queue is not None:
            return  # already running
        loop = loop or asyncio.get_event_loop()
        self._queue = asyncio.Queue(maxsize=max(1, int(self.cfg.queue_maxsize)))
        self._serve_stop = asyncio.Event()
        self._global_sem = asyncio.Semaphore(max(1, int(self.cfg.parallel_videos)))

        async def _consumer():
            try:
                while True:
                    # allow stop signal when queue drained
                    if self._serve_stop and self._serve_stop.is_set() and self._queue.qsize() == 0:
                        break
                    # rate limit (limit scheduling new videos)
                    if self._limiter is not None:
                        await self._limiter.acquire()
                    item = await self._queue.get()
                    video_path, routing_ctx, extra_ctx = item
                    async def _run_one():
                        async with self._global_sem:  # limit parallel videos
                            try:
                                res = await self.process_video(video_path, routing_ctx=routing_ctx, extra_ctx=extra_ctx)
                                if on_result:
                                    try:
                                        on_result(res)
                                    except Exception:
                                        pass
                            finally:
                                self._queue.task_done()
                    t = asyncio.create_task(_run_one())
                    self._inflight.append(t)
                    def _done(_):
                        try:
                            self._inflight.remove(t)
                        except Exception:
                            pass
                    t.add_done_callback(_done)
            except asyncio.CancelledError:
                return

        self._serve_task = loop.create_task(_consumer())

    def stop_serving(self) -> None:
        """Signal the consumer to stop after draining the queue."""
        if self._serve_stop:
            self._serve_stop.set()

    async def drain(self) -> None:
        """Wait until all queued items are processed."""
        if self._queue is not None:
            await self._queue.join()
        # wait inflight tasks
        for t in list(self._inflight):
            try:
                await t
            except Exception:
                pass

    def offer(self, video_path: str, *, routing_ctx: Optional[Dict[str, Any]] = None, extra_ctx: Optional[Dict[str, Any]] = None) -> bool:
        """Try to enqueue a video for processing. Returns False if queue is full or not started."""
        if self._queue is None:
            return False
        try:
            self._queue.put_nowait((video_path, routing_ctx or {}, extra_ctx or {}))
            try:
                inc("mema_offer_total", labels={"status": "enqueued"})
            except Exception:
                pass
            return True
        except asyncio.QueueFull:
            try:
                inc("mema_offer_total", labels={"status": "full"})
                inc("mema_queue_full_total")
            except Exception:
                pass
            return False

    # ---- DAG mode ----
    def define_dag(self, steps: List[Tuple[str, Callable[[Dict[str, Any]], Any], List[str]]]) -> None:
        """Define a DAG of steps.

        steps: list of (name, fn(ctx)->result, deps)
        """
        self._dag.clear()
        for name, fn, deps in steps:
            self._dag[name] = {"fn": fn, "deps": list(deps or [])}

    async def _run_dag(self, video_path: str, *, routing_ctx: Optional[Dict[str, Any]] = None, extra_ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = self.cfg
        ctx: Dict[str, Any] = {
            "video_path": video_path,
            "routing_ctx": routing_ctx or {},
            "results": {},
            "stats": {},
        }
        # run-level trace & timestamps
        trace_id = str(uuid.uuid4())
        ctx["trace_id"] = trace_id
        run_t0_wall = _time.time()
        run_t0_perf = _time.perf_counter()
        if extra_ctx:
            try:
                ctx.update(extra_ctx)
            except Exception:
                pass

        pending: Dict[str, asyncio.Task] = {}
        started: Dict[str, bool] = {k: False for k in self._dag.keys()}
        done: Dict[str, bool] = {k: False for k in self._dag.keys()}
        failed: Optional[Tuple[str, Exception]] = None
        sem = asyncio.Semaphore(max(1, int(cfg.concurrency)))

        async def _exec_step(name: str, fn: Callable[[Dict[str, Any]], Any]):
            attempts = max(1, cfg.max_retries)
            delay_ms = max(1, cfg.backoff_base_ms)
            err: Optional[Exception] = None
            t0 = _time.perf_counter()
            t0_wall = _time.time()
            # init step stats holder
            if f"step_{name}" not in ctx["stats"]:
                ctx["stats"][f"step_{name}"] = {}
            ctx["stats"][f"step_{name}"]["t_start"] = t0_wall
            ctx["stats"][f"step_{name}"]["attempts"] = attempts
            for i in range(attempts):
                try:
                    if self._cancel_event.is_set():
                        raise asyncio.CancelledError()
                    async with sem:
                        res = fn(ctx)
                        if asyncio.iscoroutine(res):
                            if cfg.step_timeout_ms and cfg.step_timeout_ms > 0:
                                res = await asyncio.wait_for(res, timeout=cfg.step_timeout_ms / 1000.0)
                            else:
                                res = await res
                    ctx["results"][name] = res
                    step_stat = ctx["stats"][f"step_{name}"]
                    step_stat["status"] = "ok"
                    step_stat["attempt"] = i + 1
                    try:
                        inc("mema_step_success_total", labels={"step": name})
                    except Exception:
                        pass
                    break
                except asyncio.CancelledError as e:
                    err = e
                    step_stat = ctx["stats"].setdefault(f"step_{name}", {})
                    step_stat["status"] = "cancelled"
                    step_stat["error"] = "cancelled"
                    raise
                except Exception as e:
                    err = e
                    step_stat = ctx["stats"].setdefault(f"step_{name}", {})
                    step_stat["status"] = f"retry_{i+1}"
                    step_stat["error"] = str(e)
                    try:
                        inc("mema_step_retries_total", labels={"step": name})
                        # record exception class
                        inc("mema_step_exception_total", labels={"step": name, "exc": e.__class__.__name__})
                    except Exception:
                        pass
                    await asyncio.sleep(min(delay_ms / 1000.0, cfg.backoff_max_ms / 1000.0))
                    delay_ms = min(delay_ms * 2, cfg.backoff_max_ms)
            dt_ms = int((_time.perf_counter() - t0) * 1000)
            step_stat = ctx["stats"].setdefault(f"step_{name}", {})
            step_stat["latency_ms"] = dt_ms
            step_stat["t_end"] = _time.time()
            try:
                observe("mema_step_latency_ms", dt_ms, labels={"step": name})
            except Exception:
                pass
            if err is not None and ctx["stats"][f"step_{name}"]["status"].startswith("retry_"):
                # all attempts failed
                try:
                    inc("mema_step_failures_total", labels={"step": name})
                except Exception:
                    pass
                raise err

        # scheduler loop
        try:
            while True:
                # schedule ready nodes
                progress = False
                for name, spec in self._dag.items():
                    if started[name] or done[name]:
                        continue
                    deps = spec.get("deps") or []
                    if all(done.get(d, False) for d in deps):
                        # ready to run
                        started[name] = True
                        progress = True
                        task = asyncio.create_task(_exec_step(name, spec["fn"]))
                        pending[name] = task

                if not pending and all(started.values()):
                    break  # all done
                if not progress and not pending:
                    # deadlock (cycle or missing deps)
                    raise RuntimeError("DAG scheduling deadlock: no progress and no pending tasks")

                # wait one to complete
                if pending:
                    done_set, _ = await asyncio.wait(pending.values(), return_when=asyncio.FIRST_COMPLETED)
                    for t in done_set:
                        # find name
                        fin_name = None
                        for k, v in list(pending.items()):
                            if v is t:
                                fin_name = k
                                break
                        try:
                            t.result()
                            if fin_name:
                                done[fin_name] = True
                                del pending[fin_name]
                        except Exception as e:
                            failed = (fin_name or "", e)
                            if fin_name:
                                del pending[fin_name]
                            # cancel others
                            for k, v in pending.items():
                                v.cancel()
                            pending.clear()
                            raise

            # build final summary (controllable)
            run_dt_ms = int((_time.perf_counter() - run_t0_perf) * 1000)
            summary = {
                **ctx["stats"],
                "video_path": video_path,
                "trace_id": trace_id,
                "run_started_at": run_t0_wall,
                "run_finished_at": _time.time(),
                "run_latency_ms": run_dt_ms,
            }
            try:
                inc("mema_pipeline_runs_total")
                observe("mema_run_latency_ms", run_dt_ms)
            except Exception:
                pass
            # sampling control
            sampled = cfg.summary_enabled and (random.random() <= float(cfg.summary_sample))
            if sampled:
                # run-level sampling log if configured
                slog = (extra_ctx or {}).get("sampling_log") if isinstance(extra_ctx, dict) else None
                if isinstance(slog, dict) and slog.get("enabled"):
                    try:
                        logger = SamplingLogger(
                            path=str(slog.get("path", ".logs/memorization_agent.jsonl")),
                            sample_rate=float(slog.get("sample_rate", 0.1)),
                            max_bytes=int(slog.get("max_bytes", 5_000_000)),
                            masking=(slog.get("masking") or {}),
                        )
                        logger.log({
                            "ok": True,
                            "trace_id": trace_id,
                            "video_path": video_path,
                            "run_started_at": summary["run_started_at"],
                            "run_finished_at": summary["run_finished_at"],
                            "run_latency_ms": summary["run_latency_ms"],
                            "stats": summary,
                        })
                    except Exception:
                        pass
                return {"ok": True, "summary": summary, "results": ctx.get("results")}
            else:
                return {"ok": True, "summary": {"sampled": False, "trace_id": trace_id}, "results": ctx.get("results")}

        except asyncio.CancelledError as e:
            # cancelled run
            slog = (extra_ctx or {}).get("sampling_log") if isinstance(extra_ctx, dict) else None
            if isinstance(slog, dict) and slog.get("enabled"):
                try:
                    logger = SamplingLogger(
                        path=str(slog.get("path", ".logs/memorization_agent.jsonl")),
                        sample_rate=float(slog.get("sample_rate", 0.1)),
                        max_bytes=int(slog.get("max_bytes", 5_000_000)),
                        masking=(slog.get("masking") or {}),
                    )
                    logger.log({
                        "ok": False,
                        "trace_id": trace_id,
                        "video_path": video_path,
                        "stats": ctx.get("stats", {}),
                        "error": "cancelled",
                    })
                except Exception:
                    pass
            return {"ok": False, "summary": {**ctx.get("stats", {}), "trace_id": trace_id, "error": "cancelled"}, "results": ctx.get("results")}
        except Exception as e:
            # run-level sampling log if configured
            slog = (extra_ctx or {}).get("sampling_log") if isinstance(extra_ctx, dict) else None
            if isinstance(slog, dict) and slog.get("enabled"):
                try:
                    logger = SamplingLogger(
                        path=str(slog.get("path", ".logs/memorization_agent.jsonl")),
                        sample_rate=float(slog.get("sample_rate", 0.1)),
                        max_bytes=int(slog.get("max_bytes", 5_000_000)),
                        masking=(slog.get("masking") or {}),
                    )
                    logger.log({
                        "ok": False,
                        "trace_id": trace_id,
                        "video_path": video_path,
                        "stats": ctx.get("stats", {}),
                        "error": str(e),
                    })
                except Exception:
                    pass
            return {"ok": False, "summary": {**ctx.get("stats", {}), "trace_id": trace_id, "error": str(e)}, "results": ctx.get("results")}

    # ---- Cancellation controls ----
    def request_cancel(self) -> None:
        """Signal current/next steps to cancel ASAP."""
        try:
            self._cancel_event.set()
        except Exception:
            pass

    def cancel_serving(self) -> None:
        """Stop serving and cancel inflight tasks."""
        self.stop_serving()
        self.request_cancel()
        for t in list(self._inflight):
            try:
                t.cancel()
            except Exception:
                pass


class _TokenBucket:
    """Simple token bucket limiter (async) for rate limiting videos per second."""
    def __init__(self, rate_per_sec: Optional[float]) -> None:
        self.rate = float(rate_per_sec) if rate_per_sec else 0.0
        # start cold (no initial burst)
        self._tokens = 0.0
        self._last = _time.perf_counter()

    async def acquire(self, tokens: float = 1.0) -> None:
        if self.rate <= 0.0:
            return
        # refill loop
        while True:
            now = _time.perf_counter()
            elapsed = now - self._last
            if elapsed > 0:
                self._tokens = min(self.rate, self._tokens + elapsed * self.rate)
                self._last = now
            if self._tokens >= tokens:
                self._tokens -= tokens
                return
            # need to wait for more tokens
            deficit = tokens - self._tokens
            # time to wait to get enough tokens
            wait_s = max(0.0, deficit / self.rate)
            await asyncio.sleep(min(wait_s, 0.5))
