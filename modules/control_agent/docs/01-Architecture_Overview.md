# 01. Architecture Overview — 单一编排核 + 三种执行模式

本章描述 Control Agent 的顶层结构：一个编排核（状态机）在策略驱动下以三种模式（simple/tool/## 1.2 三种执行模式（在同一编排核内的"策略差异"）

- simple（短回合）：直答/解释/状态；不执行设备副作用；Tail 极短（2–3 轮摘要），可选一次检索卡片。
- tool（短回合）：少步工具调用（可能一次确认）；Tail 3–4 轮摘要；槽位缺失再注入单卡片检索。
- complex（任务型）：多步规划/依赖/多次确认/回滚/阶段小结；Tail 6–8 轮与检索卡片；完成/失败后重置会话。

### 三种模式本质差异对比表

| 维度 | simple | tool | complex |
|------|--------|------|---------|
| **检索（Retrieval）** | ❌ 不检索 | ✅ 槽位缺失时检索 | ✅ 总是检索 |
| **计划（Planning）** | ❌ 直答 | ✅ 1–2 步计划 | ✅ 多步 + DAG 依赖 |
| **风险评估（Risk）** | ❌ 无 | ✅ 有 | ✅ 有 |
| **确认（Confirmation）** | ❌ 无 | ✅ 高风险需确认 | ✅ 多次确认 |
| **执行（Execute）** | ❌ 不执行设备 | ✅ 串行执行 | ✅ 同层并发执行 |
| **Tail 历史轮数** | 2–3 轮 | 3–4 轮 | 6–8 轮 |
| **会话类型** | 短回合（单次完成） | 短回合（单次完成） | 任务型（完成后重置） |
| **工具可用** | `tools=[]` | `tools=[Device,Memory]` | `tools=[Device,Memory]` |
| **tool_choice** | `none` | `auto` | `auto` |
| **并发策略** | N/A | 禁用 | 同层并发 |

**运行期升级/降级规则**（按实际行为而非预测）：

- **升级为 complex**（满足任一条件）：
  - 计划产出多步骤且存在依赖关系
  - 需要多次用户确认
  - Tail 预算连续吃满
  - 用户显式表达"继续"/"下一步"
  - 跨设备/跨域协同操作

- **保持/降级为 short**（满足任一条件）：
  - 单步即可完成
  - 确认后直接执行完毕
  - 任务完成或失败
  - 域切换或高风险触发强制重置ex）运行，领域差异通过插件（DomainPlugin）做少量尾部注入，端口（Ports）维持统一契约。

## 1.1 组件与依赖边界

- 核心编排：State Machine（retrieve → plan → assess → confirm → execute）
- 路由门卫：Router（启发式为主，LLM可选，产出 route + confidence + mode_hint）
- 策略装载：ModePolicy（阶段开关/会话/工具）、LLMProfile（模型与参数）、PromptPack（前缀打包 + 模式覆层）
- 上下文工程：ContextBuilder（Prefix 固定 + Tail 滑动）
- 领域注入：DomainPlugin（只允许改 Tail，不触碰 Prefix）
- 统一契约：Ports/DTO（LLMPort/DevicePort/MemoryPort + Action/Plan/Result 等）
- 观测与安全：结构化日志/指标/追踪；风险评估与审批 Gate

```mermaid
graph TB
  subgraph Entry
    U[User Input]
    R[Router simple tool complex]
  end
  subgraph Policies
    MP[ModePolicy]
    LP[LLMProfile]
    PP[PromptPack]
  end
  subgraph Context
    CB[ContextBuilder PrefixFixed TailSliding]
    DP[DomainPlugin TailOnlyInject]
  end
  subgraph Orchestration
    SM[State Machine retrieve-plan-assess-confirm-execute]
  end
  subgraph Ports
    LLM[LLMPort]
    DEV[DevicePort]
    MEM[MemoryPort]
  end
  subgraph Observability
    LOG[logs]
    MET[metrics]
    TR[trace]
  end

  U-->R-->MP
  R-->LP
  R-->PP
  MP-->CB
  LP-->CB
  PP-->CB
  DP-->CB
  CB-->SM
  SM-->LLM
  SM-->DEV
  SM-->MEM
  SM-->LOG
  SM-->MET
  SM-->TR
```

---

术语表

- Router：请求分流器，产出 route（simple/tool/complex）与 mode_hint（short/task）。
- ModePolicy：模式策略，控制检索/计划/执行等阶段开关以及工具/并发等硬约束。
- LLMProfile：为不同模式选择合适模型与参数（温度、max_tokens、tool_choice 等）。
- PromptPack：提示包。BasePack 为静态前缀，ModeOverlay 为模式差异的小片文本。
- ContextBuilder：根据策略构造两区上下文（Prefix 固定、Tail 滑动）。
- DomainPlugin：领域插件，只能往 Tail 注入微量上下文或风险提示，不改变 Prefix。

示例（状态机伪代码）

```pseudo
function run(session, ctx):
  route, conf = ctx.router.classify(session.intent_text)
  session.route = route
  session.mode_hint = (route == 'complex' ? 'task' : 'short')

  policy  = load_mode_policy(session.mode_hint)
  profile = select_llm_profile(session.mode_hint)
  prompts = build_prompt_pack(base_pack, overlay_for(route))

  messages = ContextBuilder(policy, profile, prompts)
               .with_domain_plugin(ctx.domain_plugin)
               .build(session, ctx)

  if policy.enable_retrieval:
    retrieval_card = retrieve_one_card(ctx.memory_port, session, policy)
    messages.tail.attach(retrieval_card)

  if not policy.enable_plan and not policy.enable_execute:
    return answer_direct(messages)

  plan = planner(messages, profile, tools=policy.tools)
  risk = assessor(plan, ctx.risk_policy)

  if risk.requires_confirmation and policy.require_confirmation:
    return await_confirmation(plan, risk)

  if policy.enable_execute:
    results = executor(plan, ctx.device_port, concurrency=policy.enable_concurrency)
    return summarize(results, plan)
```


## 1.2 三种执行模式（在同一编排核内的“策略差异”）

- simple（短回合）：直答/解释/状态；不执行设备副作用；Tail 极短（2–3 轮摘要），可选一次检索卡片。
- tool（短回合）：少步工具调用（可能一次确认）；Tail 3–4 轮摘要；槽位缺失再注入单卡片检索。
- complex（任务型）：多步规划/依赖/多次确认/回滚/阶段小结；Tail 6–8 轮与检索卡片；完成/失败后重置会话。

## 1.3 统一两区上下文

- Prefix（静态、字节级稳定）：系统准则、风险/审批策略、工具 schema、观测字段、域公共知识、少量固定示例。
- Tail（滑动、预算感知）：最近 N 轮“摘要”、本轮“检索单卡片”、当前用户输入；确定性模板（键顺序/缩进/用词一致）。

## 1.4 原则

- 路由轻、回退稳、可观测全：Router 只给提示与置信度，不做副作用；低置信回退启发式。
- 策略硬控制、提示软引导：跳/开阶段由 ModePolicy 决定；Prompt 仅指导输出风格与结构；工具可用由代码层 tools/tool_choice 控制。
- 领域注入 Tail-only：DomainPlugin 不得修改 Prefix，避免前缀抖动影响 KV 复用。
