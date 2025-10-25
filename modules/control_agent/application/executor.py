from __future__ import annotations

"""Execution orchestrator with per-layer concurrency, timeout and retry."""

from dataclasses import dataclass, field
from typing import Any, Dict, List
import asyncio

from control_agent.domain.models import ExecutionPlan, Action
from control_agent.ports.device_port import DevicePort, DeviceResult
from control_agent.contracts.registry import SchemaRegistry
from control_agent.application.reliability.health import TargetHealthStore


@dataclass
class ExecutionOrchestrator:
    device_port: DevicePort
    max_parallel_per_layer: int = 4
    max_parallel_per_target: int = 1
    default_action_timeout_ms: int = 30000
    schema_registry: SchemaRegistry = field(default_factory=SchemaRegistry.default)
    unhealthy_after_failures: int = 3
    _failures_by_target: Dict[str, int] = field(default_factory=dict)
    # circuit breaker store (shared across orchestrators to persist health)
    health_store: TargetHealthStore | None = None

    async def _exec_one(self, action: Action) -> DeviceResult:
        attempts = max(0, action.retry_max_attempts) + 1
        last_err: Exception | None = None
        timeout = (action.timeout_ms or self.default_action_timeout_ms) / 1000.0
        target = action.target or ""

        # circuit breaker guard
        if self.health_store is not None and self.health_store.is_open(target):
            return DeviceResult(action_id=action.action_id, status="error", error_message="circuit_open")
        # bulkhead unhealthy guard (checked after CB so tests can assert circuit_open)
        if self._failures_by_target.get(target, 0) >= self.unhealthy_after_failures:
            return DeviceResult(action_id=action.action_id, status="error", error_message="target_unhealthy")
        for _ in range(attempts):
            try:
                res = await asyncio.wait_for(self.device_port.execute(action), timeout=timeout)
                # record success
                if self.health_store is not None:
                    # If we are in half-open probe, update via on_probe_result
                    self.health_store.on_probe_result(target, True)
                # reset bulkhead failure counter on success
                if target in self._failures_by_target:
                    self._failures_by_target[target] = 0
                return res
            except Exception as e:  # includes TimeoutError
                last_err = e
                continue
        # all attempts failed
        # record failure for bulkhead and CB after exhausting attempts
        self._failures_by_target[target] = self._failures_by_target.get(target, 0) + 1
        if self.health_store is not None:
            self.health_store.on_probe_result(target, False)
        return DeviceResult(action_id=action.action_id, status="error", error_message=str(last_err) if last_err else "unknown")

    async def execute(self, plan: ExecutionPlan) -> List[DeviceResult]:
        """Execute plan actions by layer with same-layer parallelism.

        Short-circuits on first failed layer (after finishing that layer).
        """
        # group by layer
        by_layer: Dict[int, List[Action]] = {}
        for a in plan.actions:
            by_layer.setdefault(a.layer or 0, []).append(a)

        results: List[DeviceResult] = []
        for layer in sorted(by_layer.keys()):
            actions = by_layer[layer]
            global_sem = asyncio.Semaphore(max(1, self.max_parallel_per_layer))
            # per-target semaphores
            target_sems: Dict[str, asyncio.Semaphore] = {}

            async def run_with_sem(act: Action) -> DeviceResult:
                tgt = act.target or ""
                if tgt not in target_sems:
                    target_sems[tgt] = asyncio.Semaphore(max(1, self.max_parallel_per_target))
                tsem = target_sems[tgt]
                async with global_sem:
                    async with tsem:
                        # schema validation (fail-fast)
                        try:
                            # Use stable schema v1.1 for runtime validation to avoid over-constraining internal names
                            self.schema_registry.validate_device_action(act, version="1.1")
                        except Exception as e:
                            return DeviceResult(action_id=act.action_id, status="error", error_message=f"schema: {e}")
                        # Convert to dataclass for better compatibility with external adapters (dataclasses.asdict)
                        act_call = _to_action_call(act)
                        return await self._exec_one(act_call)  # type: ignore[arg-type]

            layer_tasks = [asyncio.create_task(run_with_sem(a)) for a in actions]
            layer_results = await asyncio.gather(*layer_tasks)
            results.extend(layer_results)

            if any(r.status != "success" for r in layer_results):
                break  # short-circuit after this layer

        return results
@dataclass
class ActionCall:
    action_id: str
    name: str
    target: str
    params: Dict[str, Any]
    depends_on: List[str]
    layer: int
    timeout_ms: int
    retry_max_attempts: int
    idempotency_key: Any
    description: Any
    category: Any


def _to_action_call(a: Action) -> ActionCall:
    return ActionCall(
        action_id=a.action_id,
        name=a.name,
        target=a.target,
        params=dict(a.params or {}),
        depends_on=list(a.depends_on or []),
        layer=int(a.layer or 0),
        timeout_ms=int(a.timeout_ms or 0),
        retry_max_attempts=int(a.retry_max_attempts or 0),
        idempotency_key=getattr(a, "idempotency_key", None),
        description=getattr(a, "description", None),
        category=getattr(a, "category", None),
    )
