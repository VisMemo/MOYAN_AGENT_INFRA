# ADK 语义工具与 Agentic API 设计阶段目标与实施思路 v1

> 文档定位：ADK 设计阶段的顶层规划与执行入口（目标、范围、分解、验收、风险控制）。  
> 版本：v1（2026-02-22）  
> 适用范围：`memory` 相关 Agentic 能力（基于 `memory/v1/*` 与 `memory/state/*`）

---

## 1. 阶段定位（当前我们处于哪里）

当前阶段判断：

1. `Infra API` 能力底座已基本成型
- `memory/v1` 与 `memory/state` 原子能力已具备
- `Explain`、Topic 归一化、TopicRegistry、主链路 Mention 建边已落地
- `modules/memory` 全测稳定（`492 passed, 6 skipped`）

2. 下一阶段不是继续堆 Infra 功能，而是进入 **ADK 设计阶段**
- 目标是把“能调用的 API”变成“Agent 能稳定使用的语义工具体系”
- 同时为后续 `Agentic API` 的实现做接口与行为规范

---

## 2. 阶段目标（What success looks like）

### 2.1 总目标

构建一层 **语义友好、行为可控、可观测、可测试** 的 ADK 门面，使 Agent 可以使用语义字段（实体名、话题、属性、时间表达）调用记忆能力，而无需直接操作 UUID 或理解底层路由细节。

### 2.2 子目标

1. 逐 API 完成 ADK 使用设计
- 明确语义入参
- 明确内部调用链
- 明确歧义处理策略
- 明确错误归一化策略
- 明确选路策略（`graph_filter / graph_search / retrieval_rag`）

2. 补齐必要 API 契约文档
- 尤其 `开发者API 说明文档.md` 的 `5.23` 状态接口返回体字段表与错误语义
- 降低 ADK 开发的字段猜测成本

3. 产出可直接指导实现的工具规范
- 工具级契约文档（输入/输出/行为）
- 统一返回结构
- 可观测字段规范
- 测试策略与验收标准

4. 为下一阶段 Agentic API 构建做准备
- 明确模型在 ADK 中负责什么、不负责什么
- 固化“先工具规范、再工作流编排”的路线

---

## 3. 设计边界（必须遵守）

### 3.1 不回退到 Infra 的内容

以下能力不下沉到 `modules/memory/api/server.py`：

1. 复杂自然语言事件解析瀑布（`SemanticResolver` 风格）
2. 多步推理编排与追问策略
3. 歧义静默选择逻辑
4. 依赖模型的属性/时间/实体自由文本推断

### 3.2 ADK 层负责的内容

1. 实体解析编排（`resolve-entity`）
2. 状态属性映射（基于 `state/properties` 词表）
3. 时间表达归一化（如“上周”“去年底”）
4. 工具调用选路（图过滤 / 图检索 / Retrieval-RAG）
5. 错误归一化、歧义处理、追问策略

---

## 4. 初步实施思路（How we will do it）

### 4.1 三层结构（已确认）

1. `Layer 0: Infra API`（原子能力层，已有）
- 18 个 HTTP 端点，稳定 ID、结构化过滤
- 不做任何语义包装

2. `Layer 1: ADK Tool Layer`（语义工具层）
- 目标：给 Infra API 套智能中间件（resolve + normalize + default + call + wrap）
- 收敛为 13 个包装后的工具函数（含 `state_time_since`）
- 特点：纯异步函数、确定性输入输出、可单测、可回归、可观测
- 不含 LLM 调用

3. `Layer 2: Semantic Router API`（语义路由层）
- 目标：提供一个自然语言入口 `POST /memory/agentic/query`
- 通过 1 次 LLM 调用做意图识别 + 参数提取，选择调用哪个 Layer 1 工具
- 返回工具的**结构化数据**，不生成自然语言答案
- 调用方拿到数据后自行决定展示或进一步处理
- 特点：极薄路由器，策略迭代快，但依赖 Layer 1 稳定性

### 4.2 选路策略（初版先规则化，后续可升级）

1. 有结构化锚点（实体、topic_id/path、属性、时间）：
- 优先 `graph_filter`（低成本、稳定）

2. 自由文本找事件候选：
- 优先 `graph_search`

3. 图过滤/图检索不足，或 topic 归一化失效：
- 回退 `retrieval_rag`

4. 已有 `event_id`：
- 直接 `explain`

说明：先用规则化选路保证可控性，等有观测数据后再考虑“模型辅助选路”。

### 4.3 模型在 Layer 2 / 上层 Agent 编排中的职责

模型应做：

1. 实体歧义消解（候选排序、追问文案）
2. 属性映射（自然语言属性 -> canonical property）
3. 时间归一化（自然语言时间 -> ISO / 时间范围）
4. 意图识别与参数提取（Layer 2 v1）

后续扩展（非 Layer 2 v1 必选）：

1. 多步工具调用计划（如 `quotes -> explain`）
2. 答案组织（若未来提供“回答生成型”上层服务）

模型不应做：

1. 绕过工具直接猜结果
2. 静默吞掉歧义
3. 替代 Infra 的确定性查询逻辑

---

## 5. 语义工具设计模板（每个工具必须具备）

每个 ADK 工具在设计文档中必须包含以下部分：

1. 工具名称（面向 Agent）
- 示例：`entity_status(entity, property, when?)`

2. 适用用户问题
- 示例：“张三现在的工作状态是什么？”

3. 语义入参
- `entity/topic/property/when/time_range/...`
- 是否支持高级参数（如 `entity_id` 调试直通）

4. 内部调用链
- 调用哪些 Infra API
- 调用顺序与分支条件
- 是否存在 fallback

5. 歧义处理策略
- 何时返回 `candidates`
- 何时追问
- 何时终止

6. 错误归一化策略
- 底层 `404/400/503/504` 如何映射到统一语义

7. 选路策略
- `graph_filter / graph_search / retrieval_rag` 的触发条件

8. 输出结构（统一）
- LLM 可见层：`matched/needs_disambiguation/message/data`
- 调试层（trace 日志）：`error_type/retryable/resolution_meta/source_mode/fallback_used/...`

9. 可观测字段
- `source_mode`
- `fallback_used`
- `raw_api_calls`（可选，debug 模式）
- `latency_ms`

10. 测试与验收
- 单测（参数映射/错误归一化/歧义）
- 场景测试（真实问题）

---

## 6. 本阶段的最小交付物（MVP）

### 6.1 文档交付物（先行）

1. `开发者API 说明文档.md` 第 `5.23` 契约补齐（状态接口）
2. `ADK 语义工具规范 v1`（逐工具契约）
3. `ADK 选路策略规范 v1`
4. `ADK 错误归一化规范 v1`
5. `ADK 歧义处理规范 v1`

### 6.2 工具交付物（首批）

建议先实现以下高价值语义工具：

1. `find_entity`（可选探索工具）
2. `entity_profile`
3. `time_since`
4. `quotes`
5. `topic_timeline`
6. `explain`
7. `entity_status`
8. `status_changes`

### 6.3 质量交付物

1. 工具级测试（参数映射、错误归一、歧义处理）
2. 场景级测试样例（用户问题 -> 工具调用链 -> 返回结果）
3. 调试日志字段约定（便于观测和回放）

---

## 7. 分阶段 TODO（钱学森式顶层分解，v1）

> 每项任务遵循循环：代码实现 / 测试验证 / 文档记录（PROCESS.md）  
> 注：本阶段先以“设计与契约”为主，部分任务为文档产出，不一定涉及代码。

### Phase A：契约补齐（P0）

目标：消除 ADK 开发中的字段猜测和契约歧义。

1. 补齐 `5.23` 状态接口返回体字段表与错误语义（进行中 -> 完成）
2. 修复 `5.23` 重复小节（进行中 -> 完成）
3. 对 `5.22/5.23` 做一轮“ADK 视角复核”（字段命名一致性、错误风格标注）

验收：

1. 状态接口每个端点都有请求表 + 返回表 + 错误语义
2. 无重复小节/明显冲突描述

### Phase B：语义工具规范（P0）

目标：在写代码前固化工具行为，避免后续实现散架。

1. 定义统一返回结构规范（工具层）
2. 定义统一错误归一化规范
3. 定义统一歧义处理规范（候选/追问/终止）
4. 逐工具完成规范（首批 6~8 个）

验收：

1. 每个工具都能回答“输入是什么、内部怎么调、何时失败、何时追问”
2. 至少覆盖高频问题：实体画像 / 时间间隔 / 原话 / 状态查询

### Phase C：首批语义工具实现（P1）

目标：把规范落成可调用代码。

1. 实现 `find_entity`
2. 实现 `entity_profile`
3. 实现 `time_since`
4. 实现 `entity_status`
5. 实现 `status_changes`

验收：

1. 工具级单测通过
2. 工具返回结构一致
3. `source_mode` / `fallback_used` 可观测

### Phase D：Layer 2 语义路由 API 实现（P1/P2）

目标：在 Layer 1 工具可用后，构建语义路由入口。

前置条件：Layer 1 首批工具（entity_profile / time_since / quotes / entity_status）已落地并通过工具级单测。

1. 设计路由 prompt（意图识别 + 参数提取，强制 tool_choice）
2. 实现 `POST /memory/agentic/query` 端点
3. 首版范围：单步路由（1 个 query -> 1 个工具 -> 1 个结构化返回）
4. 评估路由准确率、延迟、成本
5. 形成第一版策略约束（哪些问题能稳定路由、哪些需要 fallback）

关键约束：

1. LLM 调用 1 次（意图+参数提取合一），不做答案生成
2. 返回结构化数据，不返回自然语言文本
3. `needs_disambiguation` 透传给调用方，路由层不替用户做决定
4. 默认加载 5 个核心工具 schema（参见工具分组策略）

验收：

1. 5 个代表性问题路由准确率 >= 90%（无需 UUID）
2. 歧义场景透传 candidates，不静默误判
3. 端到端延迟 <= 3s（含 1 次 LLM + 1 次工具调用）
4. 错误与超时有结构化反馈（LLM 可见层 + 调试层分离；`error_type / retryable` 进入调试层）

---

## 8. 风险与控制点（提前声明）

### 8.1 主要风险

1. ADK 过度“智能化”，绕过工具导致结果不可控
2. 工具返回结构不统一，后续工作流 prompt 变得脆弱
3. 状态属性映射不稳定，导致状态类问答误判
4. retrieval fallback 使用过多，造成延迟和成本上升

### 8.2 控制点

1. 工具层先行，工作流层后行
2. 统一返回结构与错误语义必须先定
3. 选路策略先规则化，再逐步引入模型辅助
4. 所有阶段记录到 `modules/memory/PROCESS.md`

---

## 9. 本文档与其它文档的关系

1. `语义记忆与状态API_Agent可用性评估及ADK改造遵循_v1.md`
- 回答：当前 API 对 Agent 是否可用、改造原则是什么

2. `开发者API 说明文档.md`
- 回答：底层 HTTP 契约是什么（字段级真值表）

3. 本文档（当前）
- 回答：ADK 设计阶段怎么推进、产出什么、按什么验收
