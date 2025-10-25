from __future__ import annotations

"""State machine contracts (skeleton)."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List
import json
import time

from ..domain import intent as intent_mod
from ..domain import planner as planner_mod
from ..domain import risk as risk_mod
from ..domain import confirm as confirm_mod
from ..domain.models import ControlResult, ExecutionPlan
from ..types.policy import (
    build_mode_policy_for_route,
    mode_hint_from_route,
    select_llm_profile_for_route,
    build_prompt_pack_for_route,
)
from ..config.loader import load_config, build_mode_policy_from_config, select_llm_profile_from_config
from .executor import ExecutionOrchestrator
from ..observability.metrics import get_metrics
from ..observability.logging import log_event
from ..observability.tracing import new_trace_id
from .llm_planner import plan_from_llm_response


class ControlState(str, Enum):
    RECEIVED = "received"
    RETRIEVED = "retrieved"
    PLANNED = "planned"
    ASSESSED = "assessed"
    WAITING_CONFIRMATION = "waiting_confirmation"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class FSMContext:
    state: ControlState
    data: Dict[str, Any]


def _prepare_llm_messages(
    intent_text: str,
    base_messages: List[Dict[str, Any]] | None,
    schema: Dict[str, Any],
) -> List[Dict[str, Any]]:
    prepared: List[Dict[str, Any]] = []
    if base_messages:
        for message in base_messages:
            if isinstance(message, dict):
                prepared.append({**message})
            else:
                prepared.append(message)

    schema_text = json.dumps(schema, ensure_ascii=False, indent=2)
    system_instruction = (
        "你是 Moyan 控制代理的计划生成器。先理解用户意图，再做必要取舍，"
        "仅输出一个JSON对象，严格匹配下方Schema。输入很长时，请先自行压缩无关细节，"
        "保证结果简洁可执行。不要输出解释、代码块或多余键。\n\n"
        "将整个JSON放在 <<JSON>> 与 <<END>> 之间，方便程序提取。"
    )
    system_message = {
        "role": "system",
        "content": f"{system_instruction}\n\nJSON_SCHEMA:\n{schema_text}\n\n只返回JSON，且必须位于标记之间。",
    }
    has_guardrail = any(
        isinstance(msg, dict)
        and msg.get("role") == "system"
        and "JSON_SCHEMA" in str(msg.get("content", ""))
        for msg in prepared
    )
    if not has_guardrail:
        prepared.insert(0, system_message)

    user_instruction = (
        "请严格按照上方JSON Schema输出，仅返回JSON，不要任何解释。"
        "用 <<JSON>> 和 <<END>> 包裹JSON内容。"
    )
    user_indices = [idx for idx, msg in enumerate(prepared) if isinstance(msg, dict) and msg.get("role") == "user"]
    if user_indices:
        idx = user_indices[-1]
        content = str(prepared[idx].get("content") or "").strip()
        additions: List[str] = []
        if intent_text and intent_text not in content:
            additions.append(intent_text)
        if user_instruction not in content:
            additions.append(user_instruction)
        if additions:
            combined = "\n\n".join([c for c in [content] + additions if c])
            prepared[idx]["content"] = combined
    else:
        fallback_text = intent_text.strip() if intent_text else "请根据用户请求制定设备控制计划。"
        prepared.append({"role": "user", "content": f"{fallback_text}\n\n{user_instruction}"})

    return prepared


async def run(session: Dict[str, Any], ctx: Dict[str, Any]) -> ControlResult:  # noqa: ANN401 - generic skeleton
    """Run finite-state orchestration (Happy Path minimal)."""
    user_id: List[str] = session.get("user_id", [])
    memory_domain: str | None = session.get("memory_domain")
    run_id: str | None = session.get("run_id")
    intent_text: str = session.get("intent_text", "")

    # Determine agent domain (default to "home" for backward compatibility)
    agent_domain: str = session.get("agent_domain", "home")

    memory_port = ctx.get("memory_port")
    device_port = ctx.get("device_port")
    router = ctx.get("router")
    context_builder = ctx.get("context_builder")
    risk_policy = ctx.get("risk_policy", {"security_devices_pattern": "lock|door|alarm"})

    # Optional: classification via router to set route and mode hint
    policy = None
    profile = None
    prompts = None
    # create trace id for the request if absent
    trace_id = session.get("trace_id") or new_trace_id()
    session["trace_id"] = trace_id
    if router is not None:
        try:
            route = await router.classify(intent_text)
        except Exception:
            route = "tool"
        session["route"] = route
        session["mode_hint"] = mode_hint_from_route(route)

        # Build policy/profile/prompts (prefer config overrides if provided)
        cfg_obj = None
        if ctx.get("config"):
            cfg_obj = load_config(ctx.get("config"))
        policy = build_mode_policy_from_config(route, cfg_obj) if cfg_obj else build_mode_policy_for_route(route)
        profile = select_llm_profile_from_config(route, cfg_obj) if cfg_obj else select_llm_profile_for_route(route)
        prompts = build_prompt_pack_for_route(route)
        # Currently not wired through ContextBuilder; placeholders for P2
    else:
        # default labels for observability when router is not provided
        route = session.setdefault("route", "tool")
        session.setdefault("mode_hint", mode_hint_from_route(session["route"]))
        policy = build_mode_policy_for_route(route)
        profile = select_llm_profile_for_route(route)
        prompts = build_prompt_pack_for_route(route)

    # RECEIVED -> RETRIEVED
    t0 = time.perf_counter()
    log_event("control.retrieve", route=session.get("route", "tool"), mode=session.get("mode_hint", "short"), trace_id=trace_id)
    # Retrieve memory hints (lightweight)
    sr = await memory_port.search(intent_text, topk=5, filters=ctx.get("search_filters_factory", lambda u,d,r: None)(user_id, memory_domain, run_id) if ctx.get("search_filters_factory") else None)  # noqa: E501
    memory_slice = {"hints": getattr(sr, "hints", "")}

    # RETRIEVED -> PLANNED
    log_event("control.plan", route=session.get("route", "tool"), trace_id=trace_id)
    plan: ExecutionPlan | None = None
    # Build context for LLM if available
    messages = None
    if context_builder is not None:
        messages = await context_builder.build(
            intent_text=intent_text,
            user_id=user_id,
            memory_port=memory_port,
            memory_domain=memory_domain,
            run_id=run_id,
            history=[],
            policy=policy,
            profile=profile,
            prompts=prompts,
            domain_plugin=None,
            agent_domain=agent_domain,
        )

    # If policy disables plan/execute and llm is provided, return direct answer
    llm = ctx.get("llm_port")
    if llm is not None and policy and (not policy.enable_plan and not policy.enable_execute):
        try:
            direct_messages = messages if messages else [
                {
                    "role": "user",
                    "content": intent_text or "请直接回答用户问题。",
                }
            ]
            resp = await llm.chat(direct_messages, tools=None)  # type: ignore[arg-type]
            status = "success"
            dt = time.perf_counter() - t0
            get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
            get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
            log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000))
            return ControlResult(status=status, plan=None, message=str(resp.get("content", "")))
        except Exception:
            # fall back to domain planner
            pass

    # If llm provided and planning is enabled, try LLM plan first
    if llm is not None and policy and policy.enable_plan:
        print(f"🔍 DEBUG: LLM planning enabled, policy.enable_plan={policy.enable_plan}")
        try:
            # Import JSON Schema for structured output
            from .schemas import DEVICE_CONTROL_RESPONSE_FORMAT

            schema_payload = DEVICE_CONTROL_RESPONSE_FORMAT["json_schema"]["schema"]
            plan_messages = _prepare_llm_messages(intent_text, messages, schema_payload)

            print(f"🔍 DEBUG: Calling LLM with {len(plan_messages)} messages and JSON Schema constraint")
            # Use JSON Schema to enforce structured output (no tools needed!)
            resp = await llm.chat(
                plan_messages,
                tools=None,  # Not using function calling anymore
                response_format=DEVICE_CONTROL_RESPONSE_FORMAT  # Enforce JSON Schema
            )  # type: ignore[arg-type]
            print(f"🔍 DEBUG: LLM response received with guaranteed JSON Schema compliance")
            
            # capture LLM usage for token budgeting
            usage = resp.get("usage") if isinstance(resp, dict) else None
            llm_plan = plan_from_llm_response(resp)
            if llm_plan is not None:
                print(f"🔍 DEBUG: LLM plan generated with {len(llm_plan.actions)} actions")
                if isinstance(usage, dict):
                    total_tokens = int(usage.get("total_tokens", 0) or (usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)))
                    llm_plan.metadata["estimated_tokens"] = total_tokens
                # reconcile polarity & augment missing steps for robustness
                from .llm_planner import reconcile_and_augment_plan
                plan = reconcile_and_augment_plan(intent_text, llm_plan)
                print(f"🔍 DEBUG: After reconciliation, plan has {len(plan.actions)} actions")
            else:
                print(f"🔍 DEBUG: Initial parse failed; attempting one-shot JSON self-repair")
                try:
                    from .llm_planner import repair_llm_json
                    content = str(resp.get("content", "") or resp.get("text", ""))
                    repaired_plan = await repair_llm_json(llm, schema_payload, content)
                    if repaired_plan is not None:
                        from .llm_planner import reconcile_and_augment_plan as _reconcile
                        plan = _reconcile(intent_text, repaired_plan)
                        print(f"🔍 DEBUG: Repair succeeded, plan has {len(plan.actions)} actions")
                    else:
                        print("⚠️  Repair did not produce a valid plan")
                except Exception as _e:
                    print(f"⚠️  Repair attempt errored: {_e}")
        except Exception as e:
            print(f"🔍 DEBUG: LLM planning failed: {e}")
            plan = None

    if plan is None:
        extracted = intent_mod.extract(intent_text, memory_slice, history=[], domain=agent_domain)
        memory_slice["slots"] = extracted.get("slots", {})
        plan = await planner_mod.generate_plan(
            extracted.get("intent", "unknown"),
            memory_slice,
            device_states={},
            preferences={},
            domain=agent_domain,
        )
        try:
            from .llm_planner import reconcile_and_augment_plan as _reconcile

            plan = _reconcile(intent_text, plan)
        except Exception:
            pass

    # PLANNED -> ASSESSED
    log_event("control.assess", route=session.get("route", "tool"), trace_id=trace_id)
    assessment = await risk_mod.assess(plan, context={"risk_policy": risk_policy}, domain=agent_domain)
    auto_confirm = ctx.get("auto_confirm_high_risk", False)
    if assessment.requires_confirmation:
        if policy and policy.require_confirmation and not auto_confirm:
            creq = confirm_mod.build_request(plan, assessment.factors)
            if context_builder is not None:
                context_builder.maybe_update_anchor(agent_domain=agent_domain, plan=plan, assessment=assessment, policy=policy, force=True)
            status = "awaiting_confirmation"
            dt = time.perf_counter() - t0
            get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
            get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
            log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000), trace_id=trace_id)
            return ControlResult(status=status, plan=plan, confirmation_request=creq, message="等待用户确认", trace_id=trace_id)
        else:
            if isinstance(getattr(plan, "metadata", None), dict):
                plan.metadata.setdefault("flags", {})
                plan.metadata["flags"]["auto_confirmed"] = True
            else:
                plan.metadata = {"flags": {"auto_confirmed": True}}
            log_event("control.auto_confirm", route=session.get("route", "tool"), trace_id=trace_id)

    # Budget gate before execution (actions count)
    cfg_exec = (ctx.get("config", {}) or {}).get("execution", {})
    budget = (cfg_exec or {}).get("budget", {})
    max_actions_per_plan = int(budget.get("max_actions_per_plan", 0) or 0)
    if max_actions_per_plan and len(plan.actions) > max_actions_per_plan:
        status = "failed"
        msg = f"计划动作数超出上限: {len(plan.actions)} > {max_actions_per_plan}"
        dt = time.perf_counter() - t0
        get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
        get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
        log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000))
        return ControlResult(status=status, plan=plan, message=msg)

    # Budget gate: tokens (estimate)
    max_cost_tokens = int(budget.get("max_cost_tokens", 0) or 0)
    if max_cost_tokens:
        est_tokens = int(plan.metadata.get("estimated_tokens", 0)) if isinstance(plan.metadata, dict) else 0
        if est_tokens <= 0:
            est_tokens = len(plan.actions) * 20  # naive fallback
        if est_tokens > max_cost_tokens:
            status = "failed"
            msg = f"计划预计 tokens 超出上限: {est_tokens} > {max_cost_tokens}"
            dt = time.perf_counter() - t0
            get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
            get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
            log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000), trace_id=trace_id)
            return ControlResult(status=status, plan=plan, message=msg, trace_id=trace_id)

    # ASSESSED -> EXECUTING
    log_event("control.execute", route=session.get("route", "tool"), trace_id=trace_id)
    # Use orchestrator with per-layer parallelism if enabled
    max_parallel = 4 if (policy and policy.enable_concurrency) else 1
    max_parallel_per_target = int((cfg_exec or {}).get("max_parallel_per_target", 1) or 1)
    # configure circuit breaker if provided
    cb_cfg = (cfg_exec or {}).get("circuit_breaker", {})
    from control_agent.application.reliability.health import TargetHealthStore
    # Use per-request store by default to avoid cross-test interference; allow override via ctx['health_store']
    health_store = ctx.get("health_store") or TargetHealthStore(
        failure_rate_threshold=float(cb_cfg.get("failure_rate_threshold", 0.5) or 0.5),
        window_sec=float(cb_cfg.get("window_sec", 60) or 60),
        half_open_after_sec=float(cb_cfg.get("half_open_after_sec", 30) or 30),
        weight_decay=float(cb_cfg.get("weight_decay", 1.0) or 1.0),
    )
    ctx["health_store"] = health_store
    orchestrator = ExecutionOrchestrator(
        device_port=device_port,
        max_parallel_per_layer=max_parallel,
        max_parallel_per_target=max_parallel_per_target,
        health_store=health_store,
    )
    exec_results = await orchestrator.execute(plan)
    if any(r.status != "success" for r in exec_results):
        failed = next((r for r in exec_results if r.status != "success"), None)
        detail = (failed.error_message if failed else "") or ""
        msg = f"执行失败: {failed.action_id if failed else ''}{(' - ' + detail) if detail else ''}"
        if context_builder is not None:
            # failure also updates anchor non-forced
            from types import SimpleNamespace
            assess_ns = SimpleNamespace(requires_confirmation=False)
            context_builder.maybe_update_anchor(agent_domain=agent_domain, plan=plan, assessment=assess_ns, policy=policy, exec_results=exec_results, force=False)
        status = "failed"
        dt = time.perf_counter() - t0
        get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
        get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
        log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000), trace_id=trace_id)
        return ControlResult(status=status, plan=plan, message=msg, error=msg, trace_id=trace_id)

    # EXECUTING -> COMPLETED
    status = "success"
    dt = time.perf_counter() - t0
    if context_builder is not None:
        from types import SimpleNamespace
        assess_ns = SimpleNamespace(requires_confirmation=False)
        context_builder.maybe_update_anchor(agent_domain=agent_domain, plan=plan, assessment=assess_ns, policy=policy, exec_results=exec_results, force=False)
    get_metrics().inc_request(session.get("mode_hint", "short"), session.get("route", "tool"), status)
    get_metrics().observe_latency(session.get("mode_hint", "short"), status, dt)
    log_event("control.finish", status=status, route=session.get("route", "tool"), latency_ms=int(dt * 1000), trace_id=trace_id)
    return ControlResult(status=status, plan=plan, message="执行完成", trace_id=trace_id)
