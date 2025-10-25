# Control Agent New Docs Index

> MOYAN 控制智能体（Control Agent）全新文档系统（2025-10-03）

本套文档重新确立了 Control Agent 的顶层架构、数据流、上下文工程与会话策略。旧版文档已归档至 `docs/old/`。

目录

1. 01-Architecture_Overview.md — 顶层架构与数据流（单编排 + 三模式）
2. 02-Routing_and_ModePolicy.md — 路由三轨与模式策略（ModePolicy）
3. 03-Context_Engineering.md — 两区上下文工程（固定前缀 + 滑动尾部）
4. 04-Session_and_Conversation_Policy.md — 会话治理与模式切换下的 Tail 规则
5. 05-LLMProfile_and_PromptPack.md — 模型策略与提示打包（PromptPack + Overlay）
6. 06-Ports_and_Contracts.md — 统一契约（Ports/DTO）
7. 07-Safety_and_Observability.md — 安全（审批/风险）与可观测（日志/指标/追踪）
8. 08-Execution_and_Concurrency.md — 执行器与同层并发（规划/执行/回退）
9. 09-Decisions_and_Open_Questions.md — 设计决策记录与开放议题

---

快速预览（Mermaid）

```mermaid
flowchart LR
  A[User Input] --> B[Router simple tool complex]
  B --> C[Load Policies ModePolicy LLMProfile PromptPack]
  C --> D[ContextBuilder PrefixFixed TailSliding]
  D --> E[State Machine retrieve-plan-assess-confirm-execute]
  E --> F[Ports DevicePort MemoryPort LLMPort]
  F --> G[Results And MemoryWrite]
  E --> H[Observability logs metrics trace]
  C --> I[Session Governance TTL run_id reset]
```

---

术语与机制速览

- Router：轻量门卫，给出 route 与 mode_hint，不做副作用。
- ModePolicy：编排“硬约束”开关（是否检索/计划/执行、工具可用、并发等）。
- LLMProfile：模型与参数策略（小模型/FC稳定/强推理等）。
- PromptPack：提示“软约束”（BasePack + ModeOverlay）。
- ContextBuilder：两区上下文（Prefix 固定，Tail 滑动）。
- DomainPlugin：仅允许 Tail 注入，不改 Prefix。
- Retrieval One-Card：检索结果合并为单卡片注入 Tail。

---

快速伪代码

```pseudo
route, conf = router.classify(intent_text)
mode_hint = (route == 'complex' ? 'task' : 'short')

policy  = load_mode_policy(mode_hint)
profile = select_llm_profile(mode_hint)
prompts = build_prompt_pack(base_pack, overlay_for(route))

messages = ContextBuilder(policy, profile, prompts)
             .with_domain_plugin(domain_plugin)
             .build(session, ctx)

if policy.enable_retrieval:
  messages.tail.attach(retrieve_one_card(memory_port, session, policy))

if not policy.enable_plan and not policy.enable_execute:
  return answer_direct(messages)

plan = planner(messages, profile, tools=policy.tools)
risk = assessor(plan, ctx.risk_policy)

if risk.requires_confirmation and policy.require_confirmation:
  return awaiting_confirmation(plan, risk)

results = executor(plan, device_port, concurrency=policy.enable_concurrency)
return summarize(results, plan)
```
