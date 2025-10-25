# Control Agent：抽象层与文件架构设计（顶层→可落地）
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> 目标：在“战略目标→架构分层→数据契约→函数接口→文件架构树”的粒度上给出完整设计，使后续可以按图填空、无歧义落地。

---

## 1. 战略对齐与成功判据
- 可控智能：用户意图→可审计/可回滚/可确认的行动序列，高风险必确认。
- 记忆闭环：执行前用记忆提升计划质量；执行后把事实与偏好写回，越用越懂用户。
- 可靠可运维：统一指标/日志/追踪；幂等与重试健全；异常可降级不阻塞。
- 指标目标（参考）：端到端 P95<2s；非高风险成功率>99%；确认链路漏失<0.5%。

---

## 2. 分层架构（六边形）
- 入站层（Inbound）：API/事件入口，转换为标准请求。
- 应用层（Application）：用例编排与状态机，注入端口；无直接外部实现细节。
- 领域层（Domain）：纯函数（意图/计划/风险/确认），无 I/O 副作用。
- 端口层（Ports）：对外依赖契约（Memory/Device/EventBus/LLM）。
<!-- canonical: 2-Abstract_Layers_and_Project_Structure.md -->
- 出站层（Adapters）：外部实现适配（local/http/第三方）。
- 配置与测试（Config/Tests）：YAML/校验与 unit/integration/e2e。

---

## 3. 文件架构树（新版，对齐 AGENTS.md）

```text
MOYAN_Agent_Infra/modules/control_agent/
├─ __init__.py                         # 公共 API 出口（只导出稳定接口与类型）
│
├─ api/                                # 入站层：HTTP/SSE（仅协议→服务调用，不含业务）
│  ├─ server.py                        # FastAPI：/control.handle /control.confirmation_response /health /metrics
│  ├─ sse.py                           # SSE 发送器：事件封装/批量/节流（与 appendix-01 契约一致）
│  └─ schemas.py                       # Pydantic 入参/出参模型（仅桥接，领域模型在 domain）
│
├─ application/                        # 应用层：用例编排/状态机/执行器/上下文
│  ├─ control_service.py               # ControlService：主用例（会话→检索→状态机→写回）
│  ├─ router.py                        # Router：请求分类（简单/复杂/高风险）
│  ├─ state_machine.py                 # 状态机：状态/守卫/动作/转移 run(session, ctx)->ControlResult
│  ├─ executor.py                      # 执行编排：拓扑并发、重试、幂等、取消/超时
│  ├─ context/                         # 上下文工程
│  │  ├─ builder.py                    # 三键检索/合并/预算
│  │  ├─ compressor.py                 # 自动压缩：摘要写回/命中优先
│  │  └─ sliding_window.py             # 模态滑窗：文本/图片/音频差异化
│  ├─ multi_agent/                     # 多Agent编排（V3.0：DomainPlugin架构）
│  │  ├─ composable.py                 # ComposableAgent：插件路由/生命周期钩子
│  │  ├─ domain_plugin.py              # DomainPlugin 抽象基类（domain/can_handle/pre/post钩子）
│  │  ├─ plugins/                      # 领域插件实现
│  │  │  ├─ home_plugin.py             # HomeDomainPlugin：家居领域（6房间/8设备）
│  │  │  ├─ office_plugin.py           # OfficeDomainPlugin：办公领域（5空间/6设备）
│  │  │  └─ __init__.py                # 导出所有插件
│  │  └─ __init__.py
│  ├─ performance/                     # 性能与并发
│  │  └─ concurrent_executor.py        # 并发/批量/背压调度器
│  └─ __init__.py
│
├─ domain/                             # 领域层：纯函数（可独立单测，不访问 I/O）
│  ├─ models.py                        # ExecutionPlan/Action/Risk...
│  ├─ intent.py                        # 意图与槽位抽取（从PromptRegistry读取实体，domain参数通用化）
│  ├─ planner.py                       # 计划生成（设备映射/依赖图/回滚/估时，domain参数通用化）
│  ├─ risk.py                          # 风险评估（动作/设备/时间/在场性，从PromptRegistry读取风险模式）
│  ├─ confirm.py                       # 确认摘要与响应应用
│  └─ __init__.py
│
├─ prompts/                            # Prompt管理层（V3.0新增，配置驱动多领域）
│  ├─ __init__.py                      # 导出get_registry()单例访问
│  ├─ registry.py                      # PromptRegistry：YAML加载/渲染/实体提取/风险模式查询
│  └─ templates/                       # YAML模板库
│     ├─ base/                         # 通用Prompt（领域无关）
│     │  ├─ system.yaml                # 通用系统提示
│     │  └─ reasoning.yaml             # ReAct推理框架
│     └─ domains/                      # 领域Prompt（可插拔）
│        ├─ home/
│        │  └─ intent.yaml             # 家居意图识别（6房间/8设备/7动作/风险规则）
│        ├─ office/
│        │  └─ intent.yaml             # 办公意图识别（5空间/6设备/8任务/门禁规则）
│        └─ health/
│           └─ intent.yaml             # 健康意图识别（7指标/5设备/6任务/异常检测）
│
├─ ports/                              # 端口层：外部依赖契约（Protocol/ABC）
│  ├─ memory_port.py                   # MemoryPort：search/write/update/link
│  ├─ device_port.py                   # DevicePort：execute/get_status/list_devices
│  ├─ event_bus_port.py                # EventBusPort：publish/subscribe
│  ├─ task_port.py                     # TaskQueuePort：submit/wait（重算任务队列）
│  ├─ llm_port.py                      # LLMPort（可选）：extract_intent/reason
│  └─ __init__.py
│
├─ adapters/                           # 出站层：端口实现（local/http/第三方）
│  ├─ memory_local.py                  # Memory 本地直连适配
│  ├─ memory_http.py                   # Memory HTTP 客户端
│  ├─ device_dummy.py                  # 假设备（开发/测试），可模拟成功/失败/超时
│  ├─ device_http.py                   # CAL Gateway HTTP 客户端
│  ├─ bus_local.py                     # 本地事件总线（回调/内存队列）
│  ├─ llm_litellm.py                   # 基于 LiteLLM 的 LLM 适配（可禁用，规则降级）
│  ├─ task_client/                     # Task 队列客户端
│  │  ├─ base.py                       # 抽象接口（与 ports.task_port 对齐）
│  │  ├─ inproc.py                     # 进程内线程池实现（开发/单测）
│  │  └─ celery.py                     # 生产适配（预留：Celery/Ray/NATS）
│  ├─ sandbox/                         # 代码执行沙箱
│  │  ├─ policy.py                     # 策略（RO/Workspace/Danger）
│  │  └─ docker_sandbox.py             # Docker 执行器（资源/网络/文件限制）
│  ├─ mcp/                             # MCP 客户端（可选）
│  │  └─ client.py
│  └─ __init__.py
│
├─ types/                              # 模块内通用类型/DTO（领域无 I/O 依赖）
│  ├─ task.py                          # TaskRequest/Handle/Result
│  ├─ sse_events.py                    # SSE 事件 DTO（与 appendix-01 一致）
│  ├─ tool_schema.py                   # 工具参数 JSON Schema（强校验）
│  └─ config.py                        # 配置对象（默认/校验）
│
├─ observability/                      # 可观测性（统一封装，供应用/适配器复用）
│  ├─ metrics.py                       # Prom 指标（counter/histogram/gauge）
│  ├─ tracing.py                       # OpenTelemetry span/attrs
│  └─ logging.py                       # 结构化日志（JSON/脱敏）
│
├─ config/
│  ├─ control_agent.yaml               # 统一配置（memory/cal/execution/llm/observability/security）
│  ├─ validation.py                    # 载入与校验、env 覆盖、默认值注入
│  └─ __init__.py
│
├─ tests/                              # 测试（遵循金字塔：unit→integration→e2e）
│  ├─ unit/
│  ├─ integration/
│  └─ e2e/
│
└─ docs/
```

### 3.1 依赖矩阵（Import 规则）
- api → application/types（不得依赖 adapters 实现）
- application → domain/ports/types/observability（不得依赖 adapters）
- domain → types（严禁 I/O 与外部库）
- adapters → ports/types/observability（不得反向依赖 application/domain）
- tests 可引入任意层，但优先 mock 端口，避免真实 I/O

符合 AGENTS.md：模块是上下文的唯一单元；领域纯净；端口稳定；出站实现可替换；公共 API 仅经 __init__.py 暴露。

### 3.2 公共 API 出口（`__init__.py`）
- 只导出稳定接口与 DTO：如 `TaskClient/InprocTaskClient/TaskRequest/TaskHandle/TaskResult`。
- 禁止从深层实现导出（如具体 HTTP 客户端）；调用者仅通过端口与应用层交互。

> 注：本节取代旧版“文件架构树”描述；后续以此为唯一参考。



---

## 4. 数据契约（Pydantic）
- 文件：`domain/models.py`
- 关键模型（入参/出参/内部结构）：
  - ControlRequest
    - request_id:str?（默认UUID）
    - type: Literal['user_direct','observer_proposal','scheduled_task']
    - intent:str
    - user_id:list[str]
    - memory_domain:str
    - run_id:str?
    - context:dict = {}
    - priority:int=5（1..10）
    - requires_confirmation:bool?
  - ControlResult
    - request_id:str
    - status: Literal['success','partial','failed','cancelled','pending_confirmation']
    - plan:ExecutionPlan?
    - actions_executed:list[ActionResult]
    - confirmation_request:ConfirmationRequest?
    - memory_version:str?
    - response_text:str
    - trace_id:str
    - timestamp:datetime
  - ExecutionPlan / Action / ActionResult / RollbackPlan / RiskAssessment / RiskFactor / ConfirmationRequest / ConfirmationResponse（详见 1-Unified_Architecture.md/本节附录，字段同上）。

---

## 5. 端口协议（Ports / Protocols）
- 文件：`ports/*.py`
- MemoryPort
  - `async def search(query:str, filters:dict, topk:int=20, expand_graph:bool=True, scope:str|None=None) -> dict`
    - filters 支持：user_id:list[str], memory_domain:str, run_id:str?, modality:list[str]?, character_id:list[str]?
    - 返回：MemorySlice dict（hits/neighbors/hints/trace）
  - `async def write(entries:list, links:list|None=None) -> dict`（{version,count}）
  - `async def update(id:str, patch:dict, reason:str) -> dict`（{version}）
  - `async def link(src_id:str, dst_id:str, rel_type:str, confirm:bool) -> dict`（{ok,error?}）
- DevicePort
  - `async def execute(action:Action, idempotency_key:str) -> ActionResult`
  - `async def get_status(target:str) -> dict`
  - `async def list_devices(type:str|None=None) -> list[dict]`
- EventBusPort
  - `async def publish(topic:str, payload:dict) -> None`
  - `async def subscribe(topic:str, handler:Callable[[dict],Awaitable[None]]) -> None`
- TaskQueuePort
  - `async def submit(req:TaskRequest) -> TaskHandle`
  - `async def wait(handle:TaskHandle, timeout_seconds:Optional[int]=None) -> TaskResult`
- LLMPort（可选）
  - `async def extract_intent(messages:list[dict], context:dict) -> dict(intent:str, slots:dict, confidence:float)`
  - `async def reason(messages:list[dict], tools:dict, budget:dict) -> dict(decision:str, tool_calls:list, response_text:str?)`

---

## 6. 应用层职责与函数签名
- ControlService（`application/control_service.py`）
  - `async def handle_request(req:ControlRequest, auth:dict) -> ControlResult`
  - `async def _init_session(req) -> dict`（trace_id、idempotency_key、start_ts）
  - `async def _build_context(session) -> dict`（memory_slice、device_states、preferences）
  - `async def _persist_result(session, result:ControlResult) -> None`
- StateMachine（`application/state_machine.py`）
  - `async def run(session:dict, ctx:dict) -> ControlResult`
  - 状态集：IDLE / RETRIEVING_MEMORY / UNDERSTANDING_INTENT / PLANNING_ACTIONS / ASSESSING_RISK / REQUESTING_CONFIRMATION / EXECUTING_ACTIONS / UPDATING_MEMORY / GENERATING_RESPONSE / RECORDING_FEEDBACK / COMPLETED / FAILED
- Executor（`application/executor.py`）
  - `async def run(plan:ExecutionPlan, idempotency_store:Any) -> list[ActionResult]`
  - 并发/重试/幂等/去抖/取消与超时策略由配置驱动。
- ContextBuilder（`application/context_builder.py`）
  - `async def build(req:ControlRequest, memory_port:MemoryPort, device_port:DevicePort) -> dict`

---

## 7. 领域层职责与函数签名（纯函数）
- Intent（`domain/intent.py`）
  - `def extract(intent_text:str, memory_slice:dict, history:list[dict]) -> dict(intent:str, slots:dict, confidence:float)`
- Planner（`domain/planner.py`）
  - `async def generate_plan(intent:str, memory_slice:dict, device_states:dict, preferences:dict) -> ExecutionPlan`
- RiskAssessor（`domain/risk.py`）
  - `async def assess(plan:ExecutionPlan, context:dict) -> RiskAssessment`
- Confirm（`domain/confirm.py`）
  - `def build_request(plan:ExecutionPlan, factors:list[RiskFactor]) -> ConfirmationRequest`
  - `def apply_response(plan:ExecutionPlan, resp:ConfirmationResponse) -> dict(decision:str, reason:str?)`

---

## 8. API 入站（`api/server.py`）
- `POST /control.handle`：Body=ControlRequest + headers(auth)，返回 ControlResult。
- `POST /control.confirmation_response`：Body=ConfirmationResponse，更新状态机等待的请求。
- `GET /health`：健康检查（下游 memory/cal 可选探测）。
- `GET /metrics_prom`：Prometheus 文本指标导出。

---

## 9. 配置（`config/control_agent.yaml` 示例）
- memory：service_url、default_topk、cache_enabled
- cal_gateway：service_url、timeout_seconds、retry_max_attempts
- risk_policy：security_devices_pattern、unusual_time_{start,end}、critical_always_confirm
- execution：max_parallel_per_layer、idempotency.window_seconds、dedup.enabled
- llm：enabled、provider、model、budget.prompt_tokens
- observability：metrics_enabled、tracing.enabled
- security：api_token_required、rbac.enabled

---

## 10. 可观测性与治理
- 指标（Prom）：
  - control_requests_total{type,status}、control_request_duration_ms（直方图）
  - control_actions_executed_total{target_type,status}
  - control_confirmations_total{approved}
  - control_memory_ops_total{op}、control_device_errors_total{code}
  - control_idempotency_short_circuit_total
- 日志（JSON 结构，脱敏 token/password/api_key/credential）。
- 追踪（OpenTelemetry）：control_request 根 span，子 span：memory.search / intent.extract / plan.generate / risk.assess / device.execute* / memory.write。
- 重试/熔断/降级：对 CAL/Memory 的退避与熔断；LLM 降级为规则；Memory 不可用→空上下文继续。

---

## 11. 开发落地顺序（建议）
1) 生成骨架与契约（models/ports/application 空实现 + API 外壳）→ 可编译 + 单测跑通。
2) 规则版 Planner/Risk/Intent（无 LLM）→ 状态机 happy-path + 集成测试。
3) 执行器并发/重试/幂等 → 设备假适配器 + e2e。
4) 确认链路（事件发布/订阅）→ 超时/拒绝路径。
5) LLM 可选接入（严格 JSON + 降级策略）。
6) 指标/日志/追踪完善与性能基线。

---

## 附录：关键模型字段速查
- 参见 `domain/models.py` 与 01-Overview_Architecture.md 中“ExecutionPlan/Action/Risk”等章节，字段定义与含义一致。

```text
本文件用于指导代码骨架与接口生成，遵循“端口稳定、领域纯净、应用可测”的工程约束。
```
