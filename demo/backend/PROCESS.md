# PROCESS

本周期目标（Demo 隔离 + 前端可用性修复 + 兼容性）

- 后端：按视频稳定隔离（memory_scope），并在图数据库邻居扩展中应用同样过滤；停止在 Runner 中强制 `scope=job_id`，改为在 probe 后基于视频元数据稳定化；缓存接口支持按视频名恢复。
- 前端：知识图谱移除 `cytoscape-d3-force`，改用内置 COSE 布局；节点与文字自适应；读取缓存按钮可用。
- 兼容性：Notebook/旧接口完全向后兼容；所有新过滤项均为可选。

## 代码实现

1) Neo4j 隔离
- `modules/memory/infra/neo4j_store.py`
  - 写入节点时增加 `memory_scope` 属性。
  - `expand_neighbors()` 支持 `memory_scope` 与 `restrict_to_scope` 参数，拼接 `WHERE n.memory_scope = $mscope`。

2) 搜索路径传递 scope
- `modules/memory/application/service.py`
  - `get_graph_settings` 默认新增 `restrict_to_scope/allow_cross_scope`（保守默认真/假）。
  - 在图扩展调用中传入 `memory_scope=fdict.get('memory_scope')` 与 `restrict_to_scope`。

3) Runner 取消强制 scope=job_id
- `demo/backend/services/nb02_runner.py`
  - 移除 `rc["memory_scope"] = job_id`，保留 `run_id/session_id=job_id`。
  - 仍在 `probe` 后基于 `(path|duration|fps|width×height)` 稳定化 `memory_scope = vh::<sha8>`。

4) 缓存读取增强
- `demo/backend/app.py`
  - `/api/video_jobs/{id}/cached_ctx` 在 id 为视频名时返回同名 snapshot。
  - `/api/cached_jobs` 列表增加 `scope` 字段（从 snapshot.routing_ctx.memory_scope 提取）。

5) 前端图谱稳定
- `demo/frontend/src/components/KnowledgeGraph/KnowledgeGraph.tsx`
  - 移除 `cytoscape-d3-force` 插件注册；默认使用 COSE 布局。
  - 仅首次 `fit`；事件/缩放自然；边仅连接有效节点；标签去 emoji；字体/节点 size 自适应。

## 测试验证

- 新增：`modules/memory/tests/unit/test_graph_scope_filter.py`
  - 构造 `MemoryService`，注入 `GraphCapture` stub，断言 `expand_neighbors` 收到 `memory_scope` 且 `restrict_to_scope=True`。

手动验证步骤：
- 运行一次 Demo 任务，确认 `.artifacts/backend/memorization/snapshots/{job}.json` 与 `{video_name}.json` 生成。
- 刷新前端，点击“读取缓存”，可列出缓存并恢复图谱；切换布局无报错。
- 在检索/Agent 侧（不显式传入 memory_scope）仍可检索旧数据（向后兼容）。

## 评估与兼容性

- 兼容性：
  - SearchFilters 新增 `memory_scope` 为可选；不传时行为不变。
  - Neo4j 节点增加 `memory_scope` 属性，不影响已有查询（未使用该字段）。
  - Runner 改动不影响 Notebook：Notebook 不传 `memory_scope` 仍可运行；Demo 端 pipeline 自行稳定化 scope。

- 风险：
  - 若现有图中混有旧数据（无 memory_scope），在开启 `restrict_to_scope` 的检索中不会被返回，符合期望的隔离语义。

## 下一步（规划）

- 若需要按 scope 直接取图：新增 `/api/video_jobs/graph_by_scope?scope=vh::<sha8>`。
- 文档：在 memory 模块 README 补充分页“过滤参数说明与向后兼容语义”。

## 本轮新增（Agent 快速/专家模式对接）

- 后端：AgentBridge 支持 `mode=react`（专家模式，≤3轮）
  - /api/chat 与 /api/chat/stream 接收 `mode` 与 `show_reasoning` 字段
  - 专家模式流程：LLM 生成工具计划（timeline/object/speech/entity）→ 执行工具（调用 MemoryService）→ LLM 生成最终回答
  - 事件流保持兼容：thinking/search_result/content/complete

- 前端：AgentChat 增加模式切换与“显示思维链”开关
  - 快速模式：沿用 FastAgent 流式
  - 专家模式：调用 /api/chat/stream，body 带 `{ mode:'react', show_reasoning:true }`

### 增量（本次）—— ReAct 规则路由与测试

- 实现：在 `demo/backend/services/agent_bridge.py` 新增 `_detect_plan(user_query)`
  - 规则覆盖：
    - 时间范围（如“第100秒到600秒”）→ `timeline_summary(start_time,end_time)`
    - 对话/说话 → `speech_search` + 辅助 `timeline_summary`
    - 物体/场景/“有哪些” → `object_search`
    - 人物+动作（男子/女孩/他/她 + 做了/进入/拿起…）→ `entity_event_anchor` + 辅助 `timeline_summary`
  - 在 `_chat_react/_chat_stream_react` 中优先调用 `_detect_plan`，无命中再回退 LLM 规划。
- 测试：新增 `demo/backend/tests/test_agent_routing.py` 覆盖以上 4 类规则。
- 兼容：不影响 fast 模式；专家模式若规则未命中则保持原 LLM 规划路径。

### 增量（本次）—— 专家模式命中统计与可用性修复

- 修复：`_react_execute_plan` 在处理 `timeline_summary` 时错误地执行 `hit_count += res['segments']`，导致抛出 `TypeError`、工具结果被当成错误步骤，最终回答为空。现改为根据 `events` 列表长度累加，并在无记忆服务时直接返回 `memory_service_unavailable`。
- 补充：`_summarize_exec_result` 改读 `events` 列表生成 `[time_range] 描述` 行，确保存量 timeline_summary 输出能形成 fallback 答复。
- 保障：新增单测 `demo/backend/tests/test_agent_execute_plan.py` 验证命中计数、“无服务”分支与 fallback 摘要；回归跑通所有 ReAct 相关测试。
- 影响：专家模式现在可以稳定得到 `timeline_summary` 输出，前端会收到实际回答/兜底摘要，不再出现“只有开始→REACT→完成、无回答”的情况。

### 增量（本次）—— 专家模式流式回答

- 目的：减少“等待LLM最终回答”的空窗，提升交互感知。
- 实现：在 `_chat_stream_react` 中，若 `llm.available` 且非离线，则优先走 `llm.generate_stream()`，逐 token 发送 `executing` 事件，并在结束时发送空 `content` 事件（仅携带 `model_used/fallback/time_range`），前端保留累积正文。
- 超时：受 `DEMO_AGENT_LLM_TIMEOUT` 控制（默认25s，若设置为5s则与非流式一致）。超时或异常回退到本地摘要（携带 `fallback` 标志）。

### 配置硬编码（Demo-only）

- 目的：不要求用户设置任何后端环境变量即可运行专家/快速模式。
- 实现：新增 `demo/backend/config.py`，默认值如下（仍允许通过环境变量覆盖）：
  - `DEFAULT_DEMO_AGENT_OFFLINE = False`
  - `DEFAULT_GLM_API_KEY = <用户提供>`；`DEFAULT_GLM_MODEL = 'glm-4.6'`
  - `DEFAULT_DEMO_AGENT_LLM_TIMEOUT = 25.0`
- 接入点：
  - `fast_agent.LLMService`：默认读取 config 中的 API Key 与模型名
  - `create_fast_agent`：默认在线，使用硬编码 API Key
  - `AgentBridge`：默认在线；超时默认 25s；流式 deadline 25s
- 注意：此为 Demo 硬编码，生产环境请改为安全的密钥注入方式。
