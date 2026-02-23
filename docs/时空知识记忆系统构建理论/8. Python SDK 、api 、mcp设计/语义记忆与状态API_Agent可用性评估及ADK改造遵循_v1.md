# 语义记忆与状态API Agent可用性评估及 ADK 改造遵循 v1

> 文档定位：作为后续 `Agent` 开发、`ADK/SDK/MCP` 语义门面设计、以及 Memory API 改造时的统一遵循依据；同时作为“逐 API 产品化与 ADK 语义调用方案”的主文档。  
> 版本：v1.1（2026-02-22，执行规范升级）  
> 适用范围：`/memory/v1/*` 与 `/memory/state/*`（当前实现与 `开发者API 说明文档.md` 对齐）

---

## 1. 背景与目标

本项目已明确架构边界：

1. `memory infra` 负责确定性、可测、稳定的原子能力（HTTP API）
2. 复杂自然语言理解、歧义消解、多步编排由 `Agentic ADK` 承担
3. `Agent` 不应直接以 `uuid/entity_id/event_id` 作为主要交互方式

因此，本文件的目标不是“把 Infra API 改造成自然语言接口”，而是：

1. 评估当前 API 对 `Agent` 的直接可用性
2. 明确哪些能力必须经 `ADK/SDK/MCP` 语义门面封装
3. 形成逐 API 的产品化与 ADK 语义调用执行规范（工具签名、调用链、输出映射、边界行为、上下文预算）
4. 给出 API 文档补齐与最小改造建议（以支持后续 Agent 稳定开发）

---

## 2. 核心架构决议（作为遵循）

### 2.1 三层架构（必须遵守）

本系统采用三层架构，每层职责明确、独立可测：

```
+---------------------------------------------------+
|  Layer 2: 语义路由 API（Agentic API）              |
|                                                    |
|  输入：自然语言 query                               |
|  职责：LLM 意图识别 + 参数提取 -> 选工具 -> 调用    |
|  输出：工具返回的结构化数据（不生成自然语言答案）    |
|  产品形态：POST /memory/agentic/query              |
+----------------------------------------------------+
|  Layer 1: ADK 工具层（语义中间件）                  |
|                                                    |
|  输入：结构化语义参数（entity/topic/property/when） |
|  职责：resolve + normalize + default + call + wrap  |
|  输出：统一 4 字段结构（matched/needs_dis.../...）  |
|  产品形态：Python 函数 / MCP Tool / SDK 方法        |
+----------------------------------------------------+
|  Layer 0: Infra API（原子能力）                     |
|                                                    |
|  输入：UUID / 结构化参数                            |
|  输出：原始图数据                                   |
|  产品形态：POST /memory/v1/* 等 18 个端点           |
+----------------------------------------------------+
```

**各层边界约束**：

1. `Layer 0: Infra HTTP API` 保持"原子工具"定位
- 以稳定 ID、结构化过滤、可回归测试为核心
- 不在 handler 中引入复杂语义解析瀑布（如 `SemanticResolver` 风格）

2. `Layer 1: ADK 工具层` 提供"语义工具门面"
- Agent / 语义路由输入使用 `entity/topic/property/when` 等语义字段
- 门面内部负责实体解析、属性映射、时间归一化、错误归一化
- 不包含 LLM 调用（最多仅含极轻量的规则辅助）
- 每个工具是纯异步函数，确定性输入->确定性输出，可单测

3. `Layer 2: 语义路由 API` 提供"自然语言入口"
- 接受任意自然语言 query
- 通过 **1 次 LLM 调用** 做意图识别 + 参数提取，选择调用哪个 Layer 1 工具
- 返回的是**工具的结构化数据**，不生成自然语言答案
- 调用方（前端/第三方 Agent/其他服务）拿到结构化数据后自行决定展示或进一步处理

**为什么 Layer 2 不生成自然语言答案**：

1. 调用方可能不是聊天场景——它可能要画图、填表、做后续推理
2. 调用方的 Agent 有自己的语言风格和上下文，二手总结会丢失信息
3. 保持结构化输出让 Layer 2 可测试——断言 JSON 字段比断言自然语言文本稳定得多
4. 避免"套娃"——如果外层 Agent 再调一次 LLM 总结，就变成了 3 次 LLM 调用

### 2.2 工具设计原则（ADK/SDK/MCP）

1. 入参语义化
- 优先 `entity`、`topic`、`property`、`time_range/when`
- 将 `entity_id/topic_id/event_id/subject_id` 作为高级/调试参数，而不是默认入口

2. 输出统一化
- 对不同接口的 `404 / found=false / 200+null / 503纯文本` 做统一语义封装
- LLM 可见层仅包含：`matched`、`needs_disambiguation`、`message`、`data`
- 调试信息（`retryable`、`error_type`、`resolution_meta`）写入调试层，不进 LLM 上下文

3. 歧义显式化
- 解析歧义时返回 `candidates`，不在底层"猜一个"
- 由 Layer 2 或调用方 Agent 决定追问、重试或基于上下文二次判定

4. 轻重分层
- 默认调用轻量接口或轻量参数组合
- 需要证据/详情时再调用 `explain` 或重型查询

---

## 3. 评估基线与当前状态

### 3.1 评估基线

- 文档基线：`MOYAN_AGENT_INFRA/开发者API 说明文档.md` 第 `5.22`、`5.23` 节
- 代码核验基线：`modules/memory/api/server.py` 当前实现

### 3.2 当前总体结论

1. `/memory/v1/*`（10 个端点）整体已具备良好的原子工具能力，适合作为 ADK 工具链底座
2. `/memory/state/*`（8 个端点）功能上可用，但请求体明显偏 Infra 参数（`subject_id/property/t_iso`），不适合 Agent 直连
3. `开发者API 说明文档.md` 的 `5.22` 已较完整，`5.23` 返回体字段描述明显不足（多为示例而非字段表）

### 3.3 检索路径分层与选路原则（图过滤 / 图检索 / Retrieval-RAG）

这是后续 ADK 设计必须明确的一个前提：**当前系统并不是“所有记忆查询都走图检索”**，而是存在三类路径，且应按问题类型选路。

#### 3.3.1 三类路径（必须区分）

1. 图过滤 / 图遍历（低计算复杂度）
- 特征：基于结构化字段直接过滤（如 `topic_id/topic_path/tags/keywords/entity_id/property/time`）
- 优点：成本低、稳定、可预测、便于做 SLA
- 典型能力：`topic_timeline`（图过滤分支）、`entity_profile`、`relations`、`explain`、`state/*`

2. 图关键词检索（Graph Search）
- 特征：输入自由文本 query，在图侧做候选事件检索，再按需展开证据
- 入口：`POST /graph/v1/search`
- 适合场景：已有图谱但缺少明确结构化入口（没有 `topic_id/topic_path`）

3. Retrieval / RAG 检索编排（高成本）
- 特征：检索编排管线（`/retrieval` / `/retrieval/dialog/v2`），可返回证据候选并支持更强的文本检索能力
- 优点：自由文本召回能力更强
- 代价：更高计算成本、更高波动性，需要熔断与超时保护

#### 3.3.2 哪些节点/对象可用 topic/tag/keywords 做低成本过滤

当前直接支持 `topic/tag/keywords` 低成本过滤的核心对象是 **Event 节点**：

1. `Event.topic_id`
2. `Event.topic_path`
3. `Event.tags`
4. `Event.keywords`

这意味着：

1. `Event`（事件）可以作为低成本过滤的主入口
2. `UtteranceEvidence / Knowledge / Entity` 通常不是直接按 topic/tag 过滤，而是：
- 先筛出 `Event`
- 再通过图边（或 `explain`）展开到语录/知识/实体
3. `State / PendingState` 不走 topic/tag 路径，而走 `subject_id + property + time` 的状态查询路径

#### 3.3.3 当前 `/memory/v1/*` 的实际选路（不是“全图检索”）

当前 Memory v1 路由是混合策略，至少分为三类：

1. 图过滤/图遍历为主（不走 retrieval）
- `POST /memory/v1/entity-profile`
- `POST /memory/v1/relations`
- `POST /memory/v1/explain`
- 以及 `GET /memory/v1/entities`、`GET /memory/v1/topics`、`POST /memory/v1/resolve-entity`

2. graph-first + retrieval fallback（混合路径）
- `POST /memory/v1/topic-timeline`
- `POST /memory/v1/quotes`
- `POST /memory/v1/time-since`

这三个接口会优先尝试图过滤（如 topic_path/topic_id 可用时），在“缺少稳定 topic 锚点”或 topic 归一化落入 `_uncategorized/*` 等场景下回退到 `retrieval`，再用 `event_ids` 回图做精查。

3. 状态接口（独立图查询链）
- `/memory/state/*` 不走 topic/tag，也不走 retrieval
- 它们是按 `subject_id/property/time` 查询的专用图路径

#### 3.3.4 “哪些只能靠关键词图检索 / retrieval” 的判断口径

当问题缺少可用结构化锚点时（例如没有明确 `entity_id/topic_id/topic_path`，只有自由文本描述），通常不能走低成本图过滤，需走以下路径之一：

1. 图关键词检索（`/graph/v1/search`）
- 适合“自由文本找事件候选”，再按需 `explain`

2. Retrieval / RAG 检索编排（`/retrieval`）
- 适合 topic 归一化失败、文本模糊、需要更强召回的场景
- 当前已作为 `topic-timeline / quotes / time-since` 的 fallback 使用

#### 3.3.5 Agent 是否“都用图检索”？结论与遵循

结论：**不是**。Agent 不应统一走图检索，而应按意图和输入质量选路：

1. 有结构化条件（实体、话题、状态属性、时间）：
- 优先图过滤 / 图遍历（低成本）

2. 只有自由文本描述、缺少稳定锚点：
- 走图关键词检索或 Retrieval/RAG

3. 已拿到 `event_id`，需要可解释性：
- 直接 `explain`（确定性图遍历）

#### 3.3.6 Memory API 与 RAG 是否明确区分

结论：**在产品/API 层明确区分，在实现层允许桥接 fallback**。

1. 产品/API 层（清晰边界）
- `/memory/v1/*`：任务型记忆 API（画像、关系、时间线、时间间隔、解释）
- `/graph/v1/search`：图关键词检索
- `/retrieval/*`：检索编排 / RAG

2. 实现层（允许桥接）
- 某些 `memory/v1` 接口在图过滤不足时调用 `retrieval(...)` 作为回退
- 这是“保证召回”的实现策略，不等于边界混乱

#### 3.3.7 对 ADK 的直接要求（选路可观测）

ADK 工具层应记录本次调用的来源模式，至少区分：

1. `graph_filter`
2. `graph_search`
3. `retrieval_rag`

这样后续才能稳定分析：

1. 为什么这次调用慢（是否走了 retrieval）
2. 为什么这次结果波动（是否 fallback）
3. 哪些场景可降级回低成本图过滤

### 3.4 文档角色升级（从“评估报告”到“执行规范主文档”）

本文件自 `v1.1` 起不再仅是“问题清单”，而是后续两类工作的主文档：

1. `ADK` 语义工具设计（逐工具签名、调用链、错误归一化、歧义处理）
2. `Memory API` 产品化改造（必要时补齐字段、统一行为、降低 Agent 使用成本）

执行方式采用“两层结构”：

1. 评估索引层（当前第 `4/5` 章）
- 用于快速查看每个 API 的定位、风险、可用性评级

2. 详细规范层（新增/持续扩展）
- 按统一模板给出可直接落地的 ADK 工具规范
- 作为后续代码实现与测试的直接依据

### 3.5 逐 API 执行规范模板（统一 8+1 项）

从本版本开始，每个 API 的 ADK 方案应至少覆盖以下模板项（用于“可执行”而不是“可讨论”）：

1. 产品定位（已有）
2. Agent 可用性评级（已有）
3. 底层 Infra 接口与前置依赖（已有/待细化）
4. ADK 工具签名（参数名、类型、默认值、是否高级参数）
5. 内部调用链（含选路与 fallback）
6. 输出映射规则（底层字段 -> ADK 统一返回结构）
7. 边界行为映射表（空结果、404、超时、熔断、歧义等）
8. 上下文预算估算（典型返回体大小、是否需要裁剪、默认调用档位）
9. 测试要点（参数映射/歧义/错误归一/预算控制）

说明：

1. 第 `4/5` 章保留“评估索引”价值，便于全局浏览
2. 详细规范按优先级逐步补齐（先高价值工具，再全覆盖）

### 3.6 评级修订（基于阶段评审结论）

以下评级在 `v1` 基础上做了修订，用于后续 ADK 工具设计优先级判断：

| API | v1 评级 | v1.1 评级 | 修订理由 |
| --- | --- | --- | --- |
| `/memory/v1/resolve-entity` | 高 | 中 | 更适合作为内部辅助步骤；不应默认作为面向用户的终态工具 |
| `/memory/v1/entity-profile` | 中高 | 高 | 自带 `entity` 文本入参 + resolve，是“一步到位”查询接口 |
| `/memory/v1/quotes` | 高 | 中高 | 返回体偏大、缺命中依据；更适合作为按需展开工具 |
| `/memory/v1/time-since` | 高 | 中高 | 存在 AND 语义陷阱、无 `found` 字段，直连易误用 |
| `/memory/state/what-changed` | 中高 | 中 | 与 `/changes` 底层能力等价，仅名称更语义化；不应单独上调底层能力评级 |

---

## 4. API 逐项 Agent 可用性评估（/memory/v1，评估索引层）

评分口径：

- `高`：可直接作为 ADK 工具的核心底层接口
- `中`：可用，但建议通过 ADK 做语义封装/错误归一化
- `低`：不建议 Agent 直接使用，必须包装

### 4.1 发现与解析类

#### 4.1.1 `GET /memory/v1/entities`

- 产品定位：列出租户下实体列表（发现/浏览）
- Agent 可用性：`中`
- 适合场景：候选发现、歧义辅助、分页浏览
- 主要问题：
  - 分页游标与过滤参数对 Agent prompt 不友好
  - 更适合工具内部使用，不适合作为回答主链路第一步
- ADK 建议：
  - 封装为 `list_entities(query?, type?, limit?)`
  - 隐藏游标分页，默认只取一页候选

#### 4.1.2 `GET /memory/v1/topics`

- 产品定位：列出租户下话题列表（发现/浏览）
- Agent 可用性：`中`
- 适合场景：话题候选、面板展示、歧义对齐
- 主要问题：
  - 与实体发现类似，适合候选，不适合直接问答主链路
- ADK 建议：
  - 封装为 `list_topics(query?, parent_path?, min_events?, limit?)`
  - 默认返回 `topic_path/status/event_count/last_mentioned`

#### 4.1.3 `POST /memory/v1/resolve-entity`

- 产品定位：根据实体名称模糊匹配，返回候选 `entity_id`
- Agent 可用性：`中`
- 适合场景：实体型工具的内部辅助步骤；候选探索
- 优点：
  - `name` 语义入参天然适合 Agent
  - 支持 `candidates` 歧义返回
- 注意点（当前实现）：
  - `user_tokens` 会解析但未参与过滤（保留字段）
  - `debug` 暂未输出 `trace`
- ADK 建议：
  - **默认不作为独立面向 Agent 的工具暴露**；应内嵌在实体型工具的 `_resolve_if_needed()` 步骤中
  - 仅在“显式探索候选实体”场景暴露 `find_entity`
  - 当 `candidates` 存在时，转入追问或上下文重试，而非直接选择

#### 4.1.4 `GET /memory/v1/state/properties`

- 产品定位：列出可查询的状态属性词表
- Agent 可用性：`高`
- 适合场景：状态查询前的属性归一与提示
- 优点：
  - 是状态类 ADK 的关键“词表底座”
- 主要问题：
  - 当前字段缺少同义词/别名（适配自然语言会不足）
- ADK 建议：
  - 启动时缓存词表
  - 本地维护属性别名映射（后续可推动 Infra 词表增强）

### 4.2 查询类（话题/实体/证据）

#### 4.2.1 `POST /memory/v1/topic-timeline`

- 产品定位：根据话题获取事件时间线
- Agent 可用性：`中高`
- 优点：
  - 支持 `topic/topic_id/topic_path/keywords` 多入口
  - 返回时间线结构较完整
- 主要问题：
  - 接口较重（可选 `with_quotes/with_entities` 会进一步增重）
  - 无显式 `found`，空结果需靠 `timeline=[]` 判断
  - 存在 `503/504` 成本与超时分支
- ADK 建议：
  - 默认 `with_quotes=false`、`with_entities=false`
  - 输出统一字段 `matched = (total > 0)`
  - 需要证据时再逐条 `explain(event_id)`

#### 4.2.2 `POST /memory/v1/entity-profile`

- 产品定位：根据实体获取画像（属性 + 事实 + 近期事件）
- Agent 可用性：`高`
- 优点：
  - 支持 `entity` 文本名，接口聚合度高
  - 参数开关丰富，可裁剪 payload
- 主要问题：
  - 返回内容较重，`facts` 为透传结构，稳定性较弱
  - 未命中分支响应风格与其它接口不完全一致
- ADK 建议：
  - 使用**单一工具** `entity_profile(..., include=[...], limit=...)`，通过 `include` 控制模块，而不是拆成两个工具名
  - 默认轻量 `include=["facts","relations","events"]`；用户追问证据或状态时再按需追加 `quotes/states`
  - 统一未命中语义（`matched=false`）

#### 4.2.3 `POST /memory/v1/quotes`

- 产品定位：根据实体/话题获取关联原始对话原文
- Agent 可用性：`中高`
- 优点：
  - 适合回答“原话是什么”
  - 同时支持实体与话题入口
- 主要问题：
  - 结果可能较长，易超出 Agent 上下文预算
  - 缺少显式“命中依据”字段（实体命中 / 话题命中 / 交集命中）
- ADK 建议：
  - 默认 `limit` 小值（如 `5~10`）
  - 工具层附加 `match_basis`（本地推断）

#### 4.2.4 `POST /memory/v1/relations`

- 产品定位：根据实体获取关系图谱（邻居 + 首次见面）
- Agent 可用性：`中`
- 优点：
  - `candidates` 支持歧义处理
  - 关系结果包含 `strength/first_mentioned/last_mentioned/evidence_event_ids`
- 主要问题：
  - `found` 表示“实体是否解析成功”，不是“是否存在关系”
  - `memory_domain` 当前 handler 接受但未下推（保留字段）
- ADK 建议：
  - 工具层拆分语义：
    - `entity_resolved`
    - `has_relations`
  - 不直接把原始 `found` 暴露给上层 Agent 判断

#### 4.2.5 `POST /memory/v1/time-since`

- 产品定位：查询距上次提及多久（话题/实体）
- Agent 可用性：`中高`
- 优点：
  - 语义价值高，回答“多久前”非常直接
  - 支持实体+话题组合条件
- 主要问题：
  - 无显式 `found`
  - 无命中时用 `last_mentioned/days_ago/summary = null` 表达
  - 实体+话题为 **AND 语义**，Agent 容易误判
- ADK 建议：
  - 显式输出 `matched`
  - 回显 `filter_semantics="AND"`（当同时传实体+话题）

#### 4.2.6 `POST /memory/v1/explain`

- 产品定位：根据 `event_id` 获取证据链（已实现）
- Agent 可用性：`中高`（工具链核心，但不是自然语言入口）
- 优点：
  - 确定性图遍历，结构完整，是 ADK 可解释性的关键工具
- 主要问题：
  - 必须先拿到 `event_id`
  - payload 偏大，适合“二次详情”而不是“首跳工具”
- ADK 建议：
  - 保持 Infra 不变
  - 封装语义门面 `explain_event(event_ref)`：内部先找事件，再调用 `/explain`

---

## 5. API 逐项 Agent 可用性评估（/memory/state，评估索引层）

### 5.1 查询类（状态读取）

#### 5.1.1 `POST /memory/state/current`

- 产品定位：查询实体当前状态
- Agent 可用性：`低（直连） / 中（经 ADK 封装）`
- 主要问题：
  - 请求体要求 `subject_id + property`，对 Agent 不友好
  - 文档返回体只有示例，字段表不完整
- ADK 建议：
  - 对外工具使用 `entity + property`
  - 内部执行：`resolve-entity` + `state/properties` 词表映射 + `state/current`

#### 5.1.2 `POST /memory/state/at_time`

- 产品定位：查询实体在指定时间的状态
- Agent 可用性：`低（直连） / 中（经 ADK 封装）`
- 主要问题：
  - 还需 `t_iso`，必须做自然语言时间归一化
  - 文档未完整描述成功返回体字段
- ADK 建议：
  - 语义工具入参用 `when`（自然语言或 ISO）
  - 时间解析失败由 ADK 提前拦截，不把底层 `400 invalid_time` 直接暴露给 Agent

#### 5.1.3 `POST /memory/state/changes`

- 产品定位：查询状态变更历史
- Agent 可用性：`中（经 ADK 封装）`
- 主要问题：
  - 请求参数低层化（`subject_id/property/start_iso/end_iso`）
  - 文档返回体只有示例，`items[]` 字段未列全
- ADK 建议：
  - 封装 `status_changes(entity, property, time_range?, order?, limit?)`
  - 上层默认返回“摘要版变更时间线”，必要时附原始 `items`

#### 5.1.4 `POST /memory/state/what-changed`

- 产品定位：`changes` 的语义别名（更贴近产品语言）
- Agent 可用性：`中（经 ADK 封装）`
- 说明：
  - 底层能力与 `/memory/state/changes` 等价；优势主要来自命名更贴近产品语言
- ADK 建议：
  - ADK 对外保留 `what_changed`
  - 将 `changes` 视为底层兼容调用

#### 5.1.5 `POST /memory/state/time-since`

- 产品定位：查询距离上次状态变更多久
- Agent 可用性：`中（经 ADK 封装）`
- 优点：
  - 返回 `seconds_ago` 等字段，对问答很友好
- 主要问题：
  - 仍需 `subject_id + property`
  - 无命中通过 `404` 表达，与 `/memory/v1/time-since` 的 `200+null` 风格不同
- ADK 建议：
  - 统一封装成 `matched=false`
  - 保留底层 `404` 作为调试元信息
  - 字段 `seconds_ago` 可作为稳定语义字段使用（当前实现已确认）

### 5.2 审核类（Pending）

#### 5.2.1 `POST /memory/state/pending/list`

- 产品定位：列出待审核状态变更
- Agent 可用性：`低（通用 Agent） / 中（运维审核 Agent）`
- 主要问题：
  - admin 权限
  - 文档无返回字段表
- ADK 建议：
  - 仅暴露给 Ops/Review Agent
  - 对通用对话 Agent 不开放

#### 5.2.2 `POST /memory/state/pending/approve`

- 产品定位：批准待审核状态变更
- Agent 可用性：`低（高风险写操作）`
- 主要问题：
  - 高风险变更动作，需要明确审批语义
  - 文档未写明返回结构（实际含 `pending/applied/apply_result`）
- ADK 建议：
  - 仅供审核 Agent 使用
  - 强制双确认 / 审批流程节点，不允许自动执行

#### 5.2.3 `POST /memory/state/pending/reject`

- 产品定位：拒绝待审核状态变更
- Agent 可用性：`低（高风险写操作）`
- 主要问题：
  - 高风险写操作
  - 文档未写明返回结构（实际返回 `pending`）
- ADK 建议：
  - 同上，仅 Ops/Review Agent 使用

---

## 6. ADK 语义门面：包装层设计与工具暴露约定

### 6.0 设计定位：ADK（Layer 1）不是新 Infra API，是智能中间件

**核心原则**：不新建 Infra API 路由；工具命名默认与 Infra 路由同名（snake_case 化），在命名冲突/组合工具场景允许少量例外。ADK 是给已有 Infra API 套的**透明包装层**，职责五步：

```
Agent 输入（语义字段）
    │
    v
ADK 包装层（5 个自动化步骤）：
    ① resolve  ── 实体名 → entity_id
    ② normalize ── 话题文本归一化 / 属性映射 / 时间转换
    ③ default  ── 补充合理默认参数（limit/include/debug）
    ④ call     ── 调用 Infra API（原封不动）
    ⑤ wrap     ── 裁剪返回体 + 错误归一化 + 调试分离
    │
    v
Infra API（不改）
```

**为什么默认不新建一套工具名**：

1. Infra API 名称已经清晰（`entity-profile` / `quotes` / `relations`），新名增加映射维护成本
2. API 文档直接就是工具文档，开发者只需学一套概念
3. 日志 / 调试追踪时工具名和 API 路由一一对应，不需要查映射表
4. 扩展时新增 Infra API 自动变成工具候选，不需要额外命名

**补充约束（避免误解）**：

1. `Layer 2` 语义路由 API（如 `POST /memory/agentic/query`）是上层产品入口，不属于“Infra 路由新增”
2. ADK 工具契约本身需要版本化管理（即使不新增 HTTP 路由），避免参数/返回结构迭代时破坏调用方

### 6.1 面向 Agent 的工具暴露表

工具命名规则（默认）：Infra 路由去掉 `/memory/v1/` 或 `/memory/state/` 前缀，snake_case 化。

例外规则（允许）：命名冲突（如两个 `time-since`）、组合工具（如 `review_pending`）、或更符合产品语义的聚合工具（如 `entity_status` / `status_changes`）。

按**使用频率和独立回答能力**分为三组。

#### 第一组：核心查询工具（Agent 高频直接使用）

| tool name | 底层路由 | ADK 附加逻辑 | 能直接回答的问题 |
| --- | --- | --- | --- |
| `entity_profile` | `POST /memory/v1/entity-profile` | resolve + 默认 include + limit + trim | "张三最近在忙什么" |
| `topic_timeline` | `POST /memory/v1/topic-timeline` | normalize topic + 默认不带 quotes/entities | "项目推进有哪些进展" |
| `time_since` | `POST /memory/v1/time-since` | resolve + AND 语义标注 | "上次聊项目推进是什么时候" |
| `quotes` | `POST /memory/v1/quotes` | resolve + 默认 limit=5 + trim | "张三原话怎么说的" |
| `relations` | `POST /memory/v1/relations` | resolve + found 语义拆分 | "张三和李四什么关系" |

#### 第二组：辅助与深入工具（Agent 按需调用）

| tool name | 底层路由 | ADK 附加逻辑 | 使用场景 |
| --- | --- | --- | --- |
| `explain` | `POST /memory/v1/explain` | **只接受 event_id**（见 §6.4） | 用户追问"依据是什么" |
| `entity_status` | `POST /memory/state/current` 或 `at_time` | resolve + 属性映射 + 时间归一 | "张三现在的工作状态" |
| `status_changes` | `POST /memory/state/what-changed` | resolve + 属性映射 | "张三工作状态怎么变的" |
| `state_time_since` | `POST /memory/state/time-since` | resolve + 属性映射 + 时间范围归一 | "张三的工作状态多久没变了" |

#### 第三组：探索与管理工具（Agent 低频或特定角色使用）

| tool name | 底层路由 | ADK 附加逻辑 | 使用场景 |
| --- | --- | --- | --- |
| `find_entity` | `POST /memory/v1/resolve-entity` | 可选探索工具 | Agent 主动搜候选实体 |
| `list_entities` | `GET /memory/v1/entities` | 隐藏游标分页 | 浏览 / 面板 |
| `list_topics` | `GET /memory/v1/topics` | 隐藏游标分页 | 浏览 / 面板 |
| `review_pending` | `POST /memory/state/pending/*` | 仅审核 Agent | 运维审核 |

### 6.2 降低 Agent tool selection 压力（分组暴露策略）

13 个工具一次性暴露给 LLM 会导致 tool selection 准确率下降。采用**分组暴露策略**：按对话上下文动态加载工具组。

```
通用对话 Agent 默认加载的工具（5 个）：
  entity_profile, topic_timeline, time_since, quotes, relations

按需追加（Agent 判断需要时由 ADK 框架注入）：
  explain         ← 当对话中已产生 event_id 时
  entity_status   ← 当用户问"状态/情况"类问题时
  status_changes  ← 同上
  state_time_since ← 当用户问"多久没变/上次变更距今多久"时

始终不加载（仅特定 Agent 角色）：
  find_entity, list_entities, list_topics  ← 管理/浏览 Agent
  review_pending                           ← 审核 Agent
```

**原理**：LLM 在 5 个工具里做 tool selection 比在 13 个里做准确率高得多。其余工具不是不存在，而是根据对话上下文动态注入，减少每轮决策负担。

**ADK 实现方式**：在 Agent system prompt 的 tools 列表里做条件组装，不需要改 Infra。

### 6.3 统一返回结构：LLM 可见层 + 调试层分离

**核心原则：LLM 只看业务结果，调试信息不进上下文。**

#### 6.3.1 LLM 可见层（作为 tool output 返回给 Agent）

```json
{
  "matched": true,
  "needs_disambiguation": false,
  "message": null,
  "data": {
    "entity": {"id": "e-123", "name": "张三", "type": "PERSON"},
    "facts": [],
    "relations": [],
    "recent_events": []
  }
}
```

仅 4 个顶层字段：

| 字段 | 类型 | 语义 |
| --- | --- | --- |
| `matched` | `bool` | 是否有业务结果（替代底层 `found` / `200+null` / `timeline=[]` 等不统一表达） |
| `needs_disambiguation` | `bool` | 是否需要歧义消解（`true` 时 `data` 中包含 `candidates`） |
| `message` | `str\|null` | 给 Agent 的一句话说明（如 AND 语义提醒："查询的是张三在项目推进话题下的最近一次"） |
| `data` | `object\|null` | 业务结果（结构因工具而异） |

#### 6.3.2 调试层（写入 ADK trace 日志，不送入 LLM 上下文）

```json
{
  "tool_name": "entity_profile",
  "source_mode": "graph_filter",
  "error_type": null,
  "retryable": false,
  "latency_ms": 42,
  "resolution_meta": {
    "entity": {"input": "张三", "resolved_id": "e-123", "match_source": "exact"},
    "property": null,
    "time": null
  },
  "raw_api_response_keys": ["found", "entity", "facts", "relations", "recent_events"],
  "fallback_used": false
}
```

#### 6.3.3 为什么这样设计（对比原方案）

| 问题 | 原方案（单层 7 字段） | 新方案（双层 4+7） |
| --- | --- | --- |
| `ok` 与 `matched` 语义重叠 | 同时存在，Agent 困惑该看哪个 | 砍掉 `ok`，只保留 `matched` |
| `resolution_meta` 中 `resolved_id` 被 LLM 说出来 | 和 `data` 同层，LLM 经常引用 | 移入调试层，LLM 看不到 |
| `retryable` 需要 LLM 自己判断是否重试 | Agent 需理解"重试"概念 | 移入调试层，由 ADK 框架自动处理重试 |
| 每次调用额外消耗 200+ tokens 送调试信息 | 全部进入上下文 | 只送 4 个业务字段，大幅节省 token |

### 6.4 `explain` 工具设计：只接受 event_id（原子性约束）

**规则**：`explain` 只做一件事——给定 `event_id`，返回证据链。不内置事件搜索。

```python
async def explain(event_id: str) -> ToolResult:
    """给定 event_id，返回证据链。不做事件搜索。"""
```

**"从模糊描述找事件"的正确路径由 Agent 多步推理完成**：

```
用户："张三上次说的那句重要的话的依据是什么？"
    │
Agent 推理（多步）：
    │
    ├─ Step 1: quotes(entity="张三", limit=3)
    │   → 找到 quote，含 event_id="evt-abc"
    │
    └─ Step 2: explain(event_id="evt-abc")
        → 返回证据链
```

**为什么不在 explain 里内置语义搜索**：

1. **原子性**：一个工具做一件事。"搜索事件"和"解释事件"是两个独立操作
2. **可测试性**：`explain(event_id)` 的行为是确定性的，可写单测；内置搜索的 `explain(event_ref)` 依赖搜索结果，测试变成集成测试
3. **可组合性**：Agent 可用 `topic_timeline`、`quotes`、`entity_profile` 中任何一个先找到 `event_id`，再传给 `explain`——灵活性更高
4. **避免 mini-Agent 嵌套**：在工具里内置"先搜索再解释"等于嵌入一个 mini 推理链，违反 Unix 哲学

### 6.5 返回体上下文预算分级（全量 API 初版）

> 目的：指导 ADK 工具默认参数与是否二次展开。以下为经验级初版估算（需在后续联调中校准）。

预算分级口径（单次工具返回进入模型上下文后的典型量级）：

- `S`：`< 300 tokens`
- `M`：`300 ~ 1500 tokens`
- `L`：`1500 ~ 4000 tokens`
- `XL`：`> 4000 tokens`

| API | 典型预算 | 风险说明 | ADK 默认策略 |
| --- | --- | --- | --- |
| `/memory/v1/entities` | `M` | 分页列表，受 `limit` 影响 | 默认 `limit<=20` |
| `/memory/v1/topics` | `M` | 分页列表，字段稳定 | 默认 `limit<=20` |
| `/memory/v1/resolve-entity` | `S` | 候选数少时较轻 | 默认 `limit<=5` |
| `/memory/v1/state/properties` | `M` | 词表可能增长 | 启动缓存，避免频繁送入上下文 |
| `/memory/v1/topic-timeline` | `M/L` | 时间线条目多时快速变大 | 默认不带 `with_quotes/with_entities` |
| `/memory/v1/entity-profile` | `M/L/XL` | `facts/relations/events/quotes/states` 组合影响很大 | 默认轻量 include |
| `/memory/v1/quotes` | `L/XL` | 原话文本长度不稳定 | 默认小 `limit`，必要时分页/二次调用 |
| `/memory/v1/relations` | `M/L` | 关系条数与证据事件数影响大 | 默认 `limit<=20` |
| `/memory/v1/time-since` | `S/M` | 结果本身较小，debug 变大 | 默认 `debug=false` |
| `/memory/v1/explain` | `L/XL` | 证据链与原话列表常偏大 | 仅在需要解释时调用，可做字段裁剪 |
| `/memory/state/current` | `S` | 单项状态 | 直接使用 |
| `/memory/state/at_time` | `S` | 单项状态 | 直接使用 |
| `/memory/state/changes` | `M/L` | `items[]` 长度受 `limit` 影响 | 默认 `limit<=20`，优先摘要 |
| `/memory/state/what-changed` | `M/L` | 同 `/changes` | 同 `/changes` |
| `/memory/state/time-since` | `S` | 返回字段少 | 直接使用 |
| `/memory/state/pending/list` | `M/L` | 审核队列长度不确定 | 审核 Agent 默认小 `limit` |
| `/memory/state/pending/approve` | `S/M` | `apply_result` 可增大 | 审核 Agent 使用 |
| `/memory/state/pending/reject` | `S` | 单项返回 | 审核 Agent 使用 |

### 6.6 首批详细可执行规范（示范，按模板落地）

> 本节用于把"评估索引"升级为"可执行规范"。先覆盖高价值/高风险接口作为示范，后续按同模板扩展到全量 API。

#### 6.6.1 `resolve-entity` 的 ADK 定位（内部辅助步骤规范）

1. 定位裁定
- `POST /memory/v1/resolve-entity` 默认不作为面向用户的终态工具入口
- 它是实体型工具内部的 `_resolve_if_needed()` 辅助步骤
- 仅在"用户主动探索候选实体"场景暴露 `find_entity`

2. 适用工具（内嵌）
- `entity_profile`
- `relations`
- `quotes`（实体路径）
- `time_since`（实体路径）
- `entity_status` / `status_changes`

3. 统一歧义策略
- `candidates` 非空 -> `needs_disambiguation=true`
- 不继续执行后续查询
- 由 Agent 决定追问或基于上下文重试

#### 6.6.2 `entity_profile`（详细规范示范）

1. ADK 工具签名（建议）

```python
async def entity_profile(
    entity: str | None = None,
    *,
    entity_id: str | None = None,        # 高级：直传 ID 跳过 resolve
    include: list[str] = ["facts", "relations", "events"],
    limit: int = 10,                     # 统一控制各模块上限
) -> ToolResult:
    ...
```

设计原则：

- 使用单一工具 + `include` 参数，不拆 `profile_basic/profile_full`
- `entity_id` 为高级参数，不作为默认入口
- `limit` 为统一上限，避免 Agent 决策 `facts_limit/relations_limit/events_limit/...` 多个低层参数

2. 内部调用链（含选路）

1. `entity_id` 已提供？
   - 是：跳过实体解析
   - 否：调用 `resolve-entity(name=entity, limit=5)`
2. 实体解析分支：
   - `found=true` 且无歧义候选：继续
   - `candidates` 非空：返回 `needs_disambiguation=true`
   - `found=false`：返回 `matched=false`
3. 调用 `/memory/v1/entity-profile`
   - `entity_id=...`
   - `include_quotes = "quotes" in include`
   - `include_relations = "relations" in include`
   - `include_events = "events" in include`
   - `include_states = "states" in include`
   - `facts_limit/relations_limit/events_limit/quotes_limit = limit`
4. 路径标记（调试层）：
   - `source_mode = "graph_filter"`

3. 输出映射规则（底层 -> LLM 可见层）

- 底层 `found=false` -> `matched=false`, `data=null`
- 底层 `found=true` -> `matched=true`, `data={entity,facts,relations,recent_events,quotes?,states?}`
- 实体解析出现 `candidates` -> `needs_disambiguation=true`, `data.candidates=[...]`
- 底层 `503 temporarily unavailable` -> 调试层 `error_type="rate_limit"`, `retryable=true`
- 底层 `5xx` -> 调试层 `error_type="server_error"`, `retryable=true`

4. 边界行为映射表

| 底层行为 | LLM 可见层语义 | 调试层信息 | 备注 |
| --- | --- | --- | --- |
| 缺少 `entity/entity_id` -> `400` | `matched=false`, `message="缺少实体参数"` | `error_type="invalid_input"` | ADK 应在调用前拦截 |
| resolve 出现多个候选 | `needs_disambiguation=true`, `data.candidates=[...]` | `resolution_meta.entity.candidates` | 返回候选，不继续查 profile |
| resolve 成功但画像数据稀疏 | `matched=true`, `data` 中列表为空 | — | 不是错误 |
| `503 temporarily unavailable` | `matched=false`, `message="服务暂时不可用"` | `retryable=true` | ADK 框架可自动重试 |
| 未命中分支缺少 `resolved_entity/trace` | 不影响 | — | ADK 不依赖这两个字段 |

5. 上下文预算估算（初版）

- 轻量调用（默认 `include=["facts","relations","events"]`，`limit<=10`）：`M ~ L`
- 包含 `quotes/states` 的完整调用：`L ~ XL`
- 默认策略：首次调用轻量模式；用户追问"原话/证据/状态"时再展开

#### 6.6.3 `time_since`（详细规范示范）

1. ADK 工具签名（建议）

```python
async def time_since(
    entity: str | None = None,
    topic: str | None = None,
    *,
    entity_id: str | None = None,
    topic_id: str | None = None,
    topic_path: str | None = None,
) -> ToolResult:
    ...
```

2. 内部调用链（含选路）

1. 若传 `entity` 且未传 `entity_id`：
   - 调 `resolve-entity` 获取 `entity_id`
   - 出现 `candidates` -> `needs_disambiguation=true`，终止
2. 若传 `topic` 且未传 `topic_id/topic_path`：
   - 调用 topic 归一化（ADK 或依赖 Infra normalizer 行为）
3. 调用 `/memory/v1/time-since`
   - 使用 `entity_id/topic_id/topic_path`
   - `user_tokens`、`limit` 使用 ADK 默认值
4. 来源模式标记（调试层）：
   - `source_mode = graph_filter / retrieval_rag`

说明：

- 该接口底层已实现 graph-first + retrieval fallback，ADK 不应重复实现一套 retrieval 逻辑

3. 输出映射规则（底层 -> LLM 可见层）

- `last_mentioned=null` -> `matched=false`, `message="没有找到相关记录"`
- `last_mentioned` 存在 -> `matched=true`, `data={last_mentioned,days_ago,summary,...}`
- ADK 额外生成（LLM 可见层）：
  - `message`：当 entity + topic 同时传入时，明确说明 AND 语义

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 同时传 `entity + topic` | AND 语义交集 | `message` 说明 AND 语义 | `filter_semantics="AND"` | 防止被误解为 OR |
| 只传 entity | 查实体事件 | 正常 | `filter_semantics="entity_only"` | — |
| 只传 topic | 查话题事件 | 正常 | `filter_semantics="topic_only"` | — |
| entity resolve 出现候选 | 返回 `candidates` | `needs_disambiguation=true` | — | 不执行 `time-since` |
| 两者都未传 | 底层 `400` | `matched=false`, `message="缺少查询条件"` | `error_type="invalid_input"` | ADK 前置拦截 |
| retrieval fallback 超时 | 底层 `504` | `matched=false`, `message="查询超时"` | `error_type="timeout"`, `retryable=true` | ADK 框架可自动重试 |

5. 上下文预算估算（初版）

- 常规返回：`S`
- 开启 `debug`（含 trace）后：`S ~ M`
- 默认策略：`debug=false`；仅在诊断模式打开

#### 6.6.4 `entity_status`（详细规范，覆盖 `/memory/state/current` + `/memory/state/at_time`）

1. ADK 工具签名（建议）

```python
async def entity_status(
    entity: str | None = None,
    property: str | None = None,             # 自然语言属性名（如“工作状态/职位”）
    *,
    when: str | None = None,                 # 自然语言时间；为空时查 current
    entity_id: str | None = None,            # 高级：直传 ID 跳过 resolve
    property_canonical: str | None = None,   # 高级：直传 canonical key 跳过映射
) -> ToolResult:
    ...
```

设计原则：

- 一个工具统一封装 `/current` 与 `/at_time`，避免 Agent 在两个低层端点间做无意义选择
- `when=None` 默认走“当前状态”；有 `when` 才走“指定时刻状态”
- `entity_id` / `property_canonical` 仅作高级直通参数，不作为默认入口

2. 内部调用链（含选路）

1. 实体解析：
   - 若未传 `entity_id`，调用 `_resolve_if_needed(entity)`（底层 `resolve-entity`）
   - 出现 `candidates` -> `needs_disambiguation=true`，终止
2. 属性映射：
   - 若未传 `property_canonical`，使用 `state property vocab`（见 §6.6.7）进行 canonical 映射
   - 映射失败/歧义 -> 返回 `matched=false` 或 `needs_disambiguation=true`
3. 时间归一化：
   - `when is None` -> 调 `POST /memory/state/current`
   - `when is not None` -> 归一化为 `t_iso` 后调 `POST /memory/state/at_time`
4. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`

说明：

- 状态类接口当前不走 retrieval/RAG；纯图查询路径，适合做低成本稳定工具

3. 输出映射规则（底层 -> LLM 可见层）

- `/memory/state/current` 或 `/memory/state/at_time` 成功 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `entity`（若经过 resolve，可带 `id/name`）
  - `property`（`input` + `canonical`）
  - `when`（`null` 表示 current；否则为归一化后的 ISO）
  - `item`（底层返回的状态项）
- `404 state_not_found` -> `matched=false`, `message="未找到该状态"`
- `400 invalid_time`（仅 `at_time`）-> `matched=false`, `message="时间格式无效"`

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 未传 `entity/entity_id` | ADK 前置校验失败 | `matched=false`, `message="缺少实体参数"` | `error_type="invalid_input"` | 不应把无效请求发到 Infra |
| 未传 `property/property_canonical` | ADK 前置校验失败 | `matched=false`, `message="缺少状态属性"` | `error_type="invalid_input"` | 同上 |
| resolve 出现候选 | 不继续查询状态 | `needs_disambiguation=true`, `data.candidates=[...]` | `resolution_meta.entity.candidates` | 由调用方决定追问 |
| 属性映射出现多个候选 | 不继续查询状态 | `needs_disambiguation=true`, `data.property_candidates=[...]` | `resolution_meta.property.candidates` | 例如“状态”过于宽泛 |
| `when` 无法解析 | ADK 归一化失败（或底层 `400 invalid_time`） | `matched=false`, `message="时间格式无效"` | `error_type="invalid_input"` | ADK 应优先前置拦截，避免误触发 `/at_time` |
| 状态不存在 | 底层 `404 state_not_found` | `matched=false`, `message="未找到该状态"` | `error_type="not_found"` | 与“实体未找到”语义区分 |
| 服务端 `5xx` | 服务器异常 | `matched=false`, `message="服务暂时不可用"` | `error_type="server_error"`, `retryable=true` | ADK 框架可自动重试 |

5. 上下文预算估算（初版）

- 常规返回：`S`（单个 `item`）
- 调试层开启时：`S ~ M`
- 默认策略：直接返回完整 `item`；不做额外摘要

6. 测试要点（至少 3 条）

1. `when=None` 正确走 `/memory/state/current`，且输出 `data.when=null`
2. `when` 可解析时走 `/memory/state/at_time`，不可解析时前置返回 `invalid_input`
3. 实体歧义场景返回 `needs_disambiguation=true`，不继续调用状态端点
4. 属性映射失败/歧义时返回候选或明确失败，不静默透传错误 property

#### 6.6.5 `status_changes`（详细规范，覆盖 `/memory/state/what-changed` + `/memory/state/changes`）

1. ADK 工具签名（建议）

```python
async def status_changes(
    entity: str | None = None,
    property: str | None = None,
    *,
    when: str | None = None,                    # 可选：自然语言时间范围（如“最近三个月”）
    time_range: dict | None = None,             # 高级：{"start": "...", "end": "..."}
    entity_id: str | None = None,
    property_canonical: str | None = None,
    order: str = "desc",
    limit: int = 20,
) -> ToolResult:
    ...
```

设计原则：

- 对外工具名使用 `status_changes`（语义清晰），底层默认调用 `/memory/state/what-changed`
- 保留 `/memory/state/changes` 作为 Infra 等价路径，不要求 Agent 区分
- ADK 侧对 `limit/order` 做规范化与 clamp（因底层当前未显式 clamp）

2. 内部调用链（含选路）

1. 实体解析：同 `entity_status`
2. 属性映射：同 `entity_status`
3. 时间归一化：
   - `when` 或 `time_range` -> 转换为 `start_iso/end_iso`
   - 若归一化失败，ADK 先报错（避免底层“解析失败当 null”造成静默扩大范围）
4. 调用 `POST /memory/state/what-changed`
   - `subject_id`, `property`
   - `start_iso`, `end_iso`
   - `limit`（ADK clamp 建议 `1~50`）
   - `order`（ADK 归一化为 `asc/desc`）
5. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`

说明：

- `/memory/state/what-changed` 与 `/memory/state/changes` 当前使用同一底层 handler，返回结构同构
- ADK 以 `what-changed` 为默认路由，保留语义可读性

3. 输出映射规则（底层 -> LLM 可见层）

- `{"items": []}` -> `matched=false`, `message="未找到状态变化记录"`
- `{"items": [...]}（非空）` -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `entity`（可选，若做过 resolve）
  - `property`（`input` + `canonical`）
  - `time_range`（归一化后）
  - `items`
- 调试层附加：
  - `order`
  - `limit`
  - `api_route="/memory/state/what-changed"`

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 实体歧义 | 不继续查询 | `needs_disambiguation=true` | `resolution_meta.entity.candidates` | 与 `entity_status` 一致 |
| 属性歧义 | 不继续查询 | `needs_disambiguation=true` | `resolution_meta.property.candidates` | 与 `entity_status` 一致 |
| `when/time_range` 解析失败 | 底层会静默忽略边界（若直接透传） | `matched=false`, `message="时间范围格式无效"` | `error_type="invalid_input"` | ADK 必须前置拦截，避免误查全量历史 |
| 无命中变化 | 底层 `200 + items=[]` | `matched=false` | `error_type=null` | 不是错误 |
| `order` 非法值 | 底层可能按升序兜底 | ADK 归一化为默认 `desc` 并提示 | `resolution_meta.order_normalized=true` | 防止行为漂移 |
| 服务端 `5xx` | 服务器异常 | `matched=false`, `message="服务暂时不可用"` | `error_type="server_error"`, `retryable=true` | 可自动重试 |

5. 上下文预算估算（初版）

- 默认 `limit<=20`：`M`
- 大 `limit` 或字段较多时：`L`
- 默认策略：优先 `order=desc, limit=10~20`；需要完整审计再扩大

6. 测试要点（至少 3 条）

1. `status_changes` 默认调用 `/memory/state/what-changed`，且 `order/limit` 被 ADK clamp/归一化
2. 无命中返回 `matched=false`（不是错误），并保持 `items=[]` 语义
3. 时间范围解析失败由 ADK 前置拦截，不允许静默放大查询范围
4. 实体/属性歧义时返回候选并终止，不继续调用底层状态变化接口

#### 6.6.6 `state_time_since`（详细规范，覆盖 `/memory/state/time-since`）

1. ADK 工具签名（建议）

```python
async def state_time_since(
    entity: str | None = None,
    property: str | None = None,
    *,
    when: str | None = None,                    # 可选时间范围（如“今年内”）
    time_range: dict | None = None,
    entity_id: str | None = None,
    property_canonical: str | None = None,
) -> ToolResult:
    ...
```

设计原则：

- 专门用于回答“某状态多久没变了”，不与记忆类 `time_since` 混名
- 内部仍复用实体解析 + 属性映射 + 时间归一化辅助能力

2. 内部调用链（含选路）

1. 实体解析：同 `entity_status`
2. 属性映射：同 `entity_status`
3. 时间归一化：
   - `when/time_range` -> `start_iso/end_iso`
   - 解析失败则 ADK 前置报错（不依赖底层静默容错）
4. 调用 `POST /memory/state/time-since`
5. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`

说明：

- 底层 `/memory/state/time-since` 内部通过 `get_state_changes(... limit=1, order="desc")` 实现
- ADK 不需要重复调用 `/changes` 再自行计算 `seconds_ago`

3. 输出映射规则（底层 -> LLM 可见层）

- 成功 -> `matched=true`, `data={subject_id, property, last_changed_at, value, seconds_ago, ...}`
- `404 state_not_found` -> `matched=false`, `message="未找到状态变化记录"`
- LLM 可见层建议补充：
  - `entity`（若经过 resolve）
  - `property`（`input` + `canonical`）
  - `time_range`（若有）

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 实体/属性缺失 | 底层会 `400/422`（或更晚失败） | `matched=false`, `message="缺少必要参数"` | `error_type="invalid_input"` | ADK 前置拦截 |
| 实体歧义 | 不继续查询 | `needs_disambiguation=true` | `resolution_meta.entity.candidates` | — |
| 属性歧义 | 不继续查询 | `needs_disambiguation=true` | `resolution_meta.property.candidates` | — |
| 指定范围内无变更 | 底层 `404 state_not_found` | `matched=false`, `message="未找到状态变化记录"` | `error_type="not_found"` | 与 `status_changes` 的空数组语义不同 |
| `last_changed_at` 缺失 | 底层可能返回 `seconds_ago=null` | `matched=true`，并在 `message` 提醒时间信息不足 | `resolution_meta.state_time_missing=true` | 数据质量问题，不一定是查询失败 |
| 服务端 `5xx` | 服务器异常 | `matched=false`, `message="服务暂时不可用"` | `error_type="server_error"`, `retryable=true` | 可自动重试 |

5. 上下文预算估算（初版）

- 常规返回：`S`
- 调试层开启时：`S ~ M`
- 默认策略：直接使用，无需裁剪

6. 测试要点（至少 3 条）

1. 成功返回时 `seconds_ago` 字段被正确透传（不改名）
2. 无命中 `404 state_not_found` 被映射为 `matched=false`（与 `status_changes` 空数组区分）
3. 时间范围解析失败被 ADK 前置拦截，不放任底层静默忽略
4. 实体/属性歧义时不调用 `/memory/state/time-since`

#### 6.6.7 `state property vocab`（详细规范，ADK 启动缓存与属性映射辅助）

> 定位说明：这不是面向 Agent 的终态查询工具，而是 `entity_status / status_changes / state_time_since` 的共享基础组件。

1. 组件定位（裁定）

- 对应底层接口：`GET /memory/v1/state/properties`
- 对外角色：ADK 的“属性词表缓存 + canonical 映射辅助器”
- 不建议默认直接暴露给通用对话 Agent（可作为调试/管理工具）

2. ADK 辅助接口签名（建议）

```python
async def load_state_property_vocab(
    *,
    force_refresh: bool = False,
) -> StatePropertyVocab:
    ...

def map_state_property(
    property_text: str,
    *,
    vocab: StatePropertyVocab,
) -> PropertyResolutionResult:
    ...
```

建议的数据结构（概念）：

- `StatePropertyVocab`
  - `vocab_version`
  - `properties[]`（来自 Infra）
  - `by_name`（canonical name 索引）
  - `alias_index`（ADK 本地别名映射，非 Infra 返回）
- `PropertyResolutionResult`
  - `matched`
  - `needs_disambiguation`
  - `canonical`
  - `candidates[]`
  - `match_source`（`canonical_exact` / `alias_exact` / `normalized_match`）

3. 内部调用链（缓存与刷新）

1. ADK 启动时或首次使用时调用 `GET /memory/v1/state/properties`
2. 读取返回：
   - `vocab_version`
   - `properties[]`（`name/description/value_type/allowed_values/allow_raw_value`）
3. 构建本地索引：
   - canonical `name` 精确匹配索引
   - 规范化字符串索引（大小写/空格/下划线）
   - ADK 本地 alias 索引（配置文件或代码常量）
4. 缓存策略：
   - 进程内缓存（按 `tenant_id` 维度）
   - 支持 `force_refresh`
   - 当 `vocab_version` 变化时重建索引

4. 映射规则（属性文本 -> canonical）

- 优先级建议：
  1. canonical `name` 精确匹配
  2. alias 精确匹配（ADK 本地）
  3. 规范化后精确匹配（如大小写/空格差异）
  4. 失败时返回候选（不静默猜测）
- 映射成功时向调试层写入：
  - `resolution_meta.property = {input, canonical, match_source, vocab_version}`

5. 边界行为映射表

| 场景 | 底层行为 | ADK 统一语义 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| `/memory/v1/state/properties` 首次加载失败 | `5xx/网络错误` | `matched=false`（在调用该组件的工具中表现为属性映射不可用） | `error_type="server_error"`, `retryable=true` | 可短暂退避重试 |
| 词表为空 | 底层 `200 + properties=[]` | 映射失败（无候选） | `resolution_meta.property.vocab_empty=true` | ADK 不应直接猜 property |
| 属性文本无匹配 | 底层不会报错（因未调用状态查询） | `matched=false`, `message="无法识别状态属性"` | `resolution_meta.property.input` | 建议提示可用属性候选 |
| 属性文本多候选 | 本地映射歧义 | `needs_disambiguation=true`, `data.property_candidates=[...]` | `resolution_meta.property.candidates` | 由调用方决定追问 |
| 词表版本变化 | 底层 `vocab_version` 变更 | 自动刷新缓存后继续映射 | `resolution_meta.property.vocab_refreshed=true` | 防止旧缓存映射失真 |

6. 缓存与观测策略（执行约束）

- 默认启动预热一次（若失败允许懒加载重试）
- 记录：
  - `vocab_version`
  - `cache_hit/cache_miss`
  - `last_refresh_at`
  - `alias_map_version`（若存在）
- 不将完整词表内容送入 LLM 上下文；仅在需要解释时返回少量候选

7. 测试要点（至少 3 条）

1. 词表加载成功后，canonical 精确匹配与 alias 匹配都能稳定返回 `property_canonical`
2. 词表加载失败时，状态类工具返回结构化错误而不是静默透传无效 property
3. 多候选映射场景返回 `needs_disambiguation=true`，不继续调用状态查询接口
4. `vocab_version` 变化时触发刷新并更新 `resolution_meta.property.vocab_version`

#### 6.6.8 `topic_timeline`（详细规范，覆盖 `/memory/v1/topic-timeline`）

1. ADK 工具签名（建议）

```python
async def topic_timeline(
    topic: str | None = None,
    *,
    topic_id: str | None = None,
    topic_path: str | None = None,
    keywords: list[str] | None = None,
    time_range: dict | None = None,
    include: list[str] = [],               # 可选：["quotes", "entities"]
    limit: int = 10,
    session_id: str | None = None,         # 高级：传给 Infra retrieval run_id
) -> ToolResult:
    ...
```

设计原则：

- 默认走轻量时间线（不带 `quotes/entities`），证据/实体详情按需二次展开
- 使用 `include` 列表替代 `with_quotes/with_entities` 双 bool，提高 tool schema 一致性
- `topic/topic_id/topic_path/keywords` 允许多入口，但 ADK 应优先语义输入 `topic`

2. 内部调用链（含选路）

1. 话题参数准备：
   - 若提供 `topic` 且未提供 `topic_id/topic_path`，ADK 可做轻量归一化（或直接依赖 Infra 归一化）
   - 若 `keywords` 为空且 `topic` 存在，允许只传 `topic`
2. 时间范围归一化：
   - `time_range` -> `start/end`（ADK 先校验格式，避免静默扩大查询范围）
3. 调用 `POST /memory/v1/topic-timeline`
   - `with_quotes = "quotes" in include`
   - `with_entities = "entities" in include`
   - `limit` 建议 ADK clamp `1~20`（默认）
4. 选路与来源模式（由 Infra 内部完成）：
   - graph-first（`graph_topic_filter`）
   - 必要时 retrieval fallback（`retrieval_dialog_v2`）
5. 调试层来源标记：
   - 若 ADK 内部开启 debug 并拿到 `trace.source`，映射为 `graph_filter` / `retrieval_rag`
   - 默认不强制开启 debug（避免额外 payload）

说明：

- Infra 已内建 graph-first + retrieval fallback；ADK 不应重复实现 retrieval 逻辑
- 当归一化得到 `_uncategorized/...` 且非显式 `topic_id/topic_path` 时，Infra 会自动转 retrieval fallback

3. 输出映射规则（底层 -> LLM 可见层）

- `timeline=[]` -> `matched=false`, `message="未找到相关时间线记录"`
- `timeline` 非空 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `topic`（用户输入回显）
  - `topic_id/topic_path`（若 Infra 返回）
  - `status`
  - `timeline`
  - `total`
- 调试层补充：
  - `source_mode`
  - `fallback_used`
  - `trace_source`（若 debug）

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 缺少 `topic/topic_id/topic_path/keywords` | `400 missing_core_requirements`（JSON） | `matched=false`, `message="缺少话题或关键词"` | `error_type="invalid_input"` | ADK 可前置拦截 |
| `time_range` 解析失败 | 底层会按 `null` 处理（若直接透传） | `matched=false`, `message="时间范围格式无效"` | `error_type="invalid_input"` | ADK 应前置拦截，避免误查更大范围 |
| 高成本熔断 | `503` 纯文本 `temporarily unavailable` | `matched=false`, `message="服务暂时不可用"` | `error_type="rate_limit"`, `retryable=true` | ADK 统一封装纯文本错误 |
| 超时 | `504 timeline_timeout` | `matched=false`, `message="时间线查询超时"` | `error_type="timeout"`, `retryable=true` | 可退避重试 |
| `include` 含 `quotes/entities` | 逐事件 `explain` 展开，payload 增大 | `matched=true`（若有结果） | `resolution_meta.heavy_expand=true` | 默认关闭，按需开启 |
| Debug 关闭 | 无 `trace` | 不影响 | `source_mode="unknown"`（可选） | 仅在诊断模式采样开启 debug |

5. 上下文预算估算（初版）

- 默认轻量（无 `quotes/entities`，`limit<=10`）：`M`
- 含 `entities`：`M ~ L`
- 含 `quotes`（尤其 `limit` 较大）：`L ~ XL`
- 默认策略：首轮只拉时间线；证据追问时再调用 `explain` 或重开 `include=["quotes"]`

6. 测试要点（至少 3 条）

1. 默认 `include=[]` 时正确映射为 `with_quotes=false/with_entities=false`
2. `time_range` 非法输入被 ADK 前置拦截，不放任底层静默扩大范围
3. 空时间线返回 `matched=false`（不是错误）
4. retrieval fallback 超时（`504 timeline_timeout`）被统一映射为可重试超时错误
5. `include=["quotes"]` 时预算/调试层正确标记 `heavy_expand=true`

#### 6.6.9 `quotes`（详细规范，覆盖 `/memory/v1/quotes`）

1. ADK 工具签名（建议）

```python
async def quotes(
    entity: str | None = None,
    topic: str | None = None,
    *,
    entity_id: str | None = None,
    topic_id: str | None = None,
    topic_path: str | None = None,
    time_range: dict | None = None,
    limit: int = 5,
) -> ToolResult:
    ...
```

设计原则：

- 这是“原话引用”工具，默认小 `limit`（如 `3~5`），避免一次返回过长原文
- 支持实体路径、话题路径、实体+话题组合路径
- 实体歧义时采用统一 `needs_disambiguation` 机制，不依赖底层“候选+继续执行”的混合行为

2. 内部调用链（含选路）

1. 参数校验：
   - 至少有 `entity/entity_id/topic/topic_id/topic_path` 之一
2. 实体解析（若提供 `entity` 且未提供 `entity_id`）：
   - 调 `_resolve_if_needed(entity)`
   - 若歧义（`candidates` 非空） -> `needs_disambiguation=true`，终止（ADK 不继续查 quotes）
3. 话题归一化（若提供 `topic` 且未提供 `topic_id/topic_path`）：
   - 可由 ADK 预归一；也可依赖 Infra 归一化
4. 时间范围归一化：
   - ADK 前置校验，避免底层静默扩大范围
5. 调用 `POST /memory/v1/quotes`
   - `limit` 建议 clamp `1~10`（默认）
6. 选路与来源模式（由 Infra 内部完成）：
   - topic 路径 -> `graph_topic_filter`
   - topic 模糊且需 fallback -> `retrieval_dialog_v2`
   - entity-only -> `graph_entity_events`
7. 调试层记录：
   - `source_mode`
   - `fallback_used`

说明：

- 当 `entity + topic` 同时存在时，底层会先按 topic 找事件，再在 quote 收集阶段按 `entity_id` 过滤
- 底层会在事件筛选后再次按 quote 时间做 post-filter（时间范围二次过滤）

3. 输出映射规则（底层 -> LLM 可见层）

- `quotes=[]` -> `matched=false`, `message="未找到相关原话"`
- `quotes` 非空 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `entity`（若有）
  - `topic`（若有）
  - `quotes`
  - `total`
- 底层 `resolved_entity` 若存在，可映射到 `data.entity`

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 缺少实体/话题参数 | `400 missing_core_requirements`（JSON） | `matched=false`, `message="缺少实体或话题参数"` | `error_type="invalid_input"` | ADK 可前置拦截 |
| 实体歧义（底层会返回 `candidates` 且可能继续查） | 底层行为混合 | `needs_disambiguation=true`，ADK 终止不继续查 | `resolution_meta.entity.candidates` | ADK 应采用更严格策略，避免误用 top1 |
| 话题归一化落到 `_uncategorized` | 底层会走 retrieval fallback | `matched` 取决于结果 | `source_mode="retrieval_rag"`（debug 可见） | 正常行为，不算错误 |
| `time_range` 解析失败 | 底层会按 `null` 处理 | `matched=false`, `message="时间范围格式无效"` | `error_type="invalid_input"` | ADK 前置拦截 |
| 高成本熔断 | `503` 纯文本 | `matched=false`, `message="服务暂时不可用"` | `error_type="rate_limit"`, `retryable=true` | 统一错误语义 |
| 超时 | `504 quotes_timeout` | `matched=false`, `message="原话查询超时"` | `error_type="timeout"`, `retryable=true` | 可重试 |

5. 上下文预算估算（初版）

- 默认 `limit<=5`：`M ~ L`
- 长文本 quotes 或 `limit>10`：`L ~ XL`
- 默认策略：小 `limit`；需要更多原话时分页/二次调用

6. 测试要点（至少 3 条）

1. 实体歧义时 ADK 返回 `needs_disambiguation=true` 并终止，不沿用底层“继续查询”的混合行为
2. `entity-only` / `topic-only` / `entity+topic` 三条路径都能正确返回 `matched/quotes`
3. `time_range` 非法输入被 ADK 前置拦截
4. `quotes_timeout` 与高成本 `503` 被映射为不同错误类型（`timeout` vs `rate_limit`）

#### 6.6.10 `relations`（详细规范，覆盖 `/memory/v1/relations`）

1. ADK 工具签名（建议）

```python
async def relations(
    entity: str | None = None,
    *,
    entity_id: str | None = None,
    relation_type: str = "co_occurs_with",
    time_range: dict | None = None,
    limit: int = 20,
) -> ToolResult:
    ...
```

设计原则：

- v1 仅稳定支持 `co_occurs_with` 关系；ADK 应将 `relation_type` 收敛为枚举，避免把底层兼容分支暴露给 Agent
- `found` 在底层表示“实体已解析成功”，不是“有关系结果”；ADK 需要拆语义

2. 内部调用链（含选路）

1. 参数校验：
   - 必须有 `entity/entity_id`
2. 实体解析：
   - 若未传 `entity_id`，调用 `_resolve_if_needed(entity)`
   - 歧义 -> `needs_disambiguation=true`，终止
3. 关系类型归一化：
   - 仅允许 `co_occurs_with`
   - 其它值在 ADK 前置拦截（不依赖底层“空结果成功返回”）
4. 时间范围归一化：
   - ADK 前置校验
5. 调用 `POST /memory/v1/relations`
6. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`

说明（当前实现限制）：

- 底层 handler 当前未下推 `memory_domain`
- 底层 handler 当前不使用 `user_tokens` 过滤（仅做缺参默认补齐）
- ADK 文档需保留此限制，避免误以为已按用户域严格过滤

3. 输出映射规则（底层 -> LLM 可见层）

- `found=false` -> `matched=false`, `message="未找到实体"`
- `found=true` 且 `relations=[]` -> `matched=false`, `message="未找到关系"`
- `relations` 非空 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `entity`
  - `relations`
  - `total`

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| 缺少实体参数 | `400 missing_core_requirements`（JSON） | `matched=false`, `message="缺少实体参数"` | `error_type="invalid_input"` | ADK 可前置拦截 |
| 实体歧义 | 底层可能返回 `candidates` 且仍有 `entity_id` | `needs_disambiguation=true`，ADK 终止 | `resolution_meta.entity.candidates` | 与 `quotes` 一致，采用严格策略 |
| 非支持的 `relation_type` | 底层返回 `found=true` + 空结果 | `matched=false`, `message="暂不支持该关系类型"` | `error_type="invalid_input"` | ADK 前置拦截更清晰 |
| 无关系结果 | 底层 `found=true`, `relations=[]` | `matched=false` | `entity_resolved=true`（调试层） | 不等于实体不存在 |
| `time_range` 解析失败 | 底层会按 `null` 处理 | `matched=false`, `message="时间范围格式无效"` | `error_type="invalid_input"` | ADK 前置拦截 |
| 高成本熔断/超时 | `503` 纯文本 / `504 relations_timeout` | `matched=false` + 标准 message | `error_type="rate_limit"/"timeout"` | 统一错误语义 |

5. 上下文预算估算（初版）

- 默认 `limit<=20`：`M`
- 关系多且带大量 `evidence_event_ids`：`L`
- 默认策略：首次查询 `limit<=10~20`；需要展开证据时再结合 `explain`

6. 测试要点（至少 3 条）

1. `found=true + relations=[]` 被正确映射为 `matched=false`（但非实体未找到）
2. 非支持 `relation_type` 在 ADK 前置拦截，不走底层“空结果成功”
3. 实体歧义场景返回 `needs_disambiguation=true` 并终止
4. `relations_timeout` / 熔断 `503` 区分映射为 `timeout` / `rate_limit`

#### 6.6.11 `list_entities`（详细规范，覆盖 `/memory/v1/entities`）

1. ADK 工具签名（建议）

```python
async def list_entities(
    *,
    query: str | None = None,
    entity_type: str | None = None,
    mentioned_since: str | None = None,
    limit: int = 20,
    cursor: str | None = None,         # 高级：游标续页
    auto_page: bool = False,           # 可选：ADK 内部多页聚合（调试/面板场景）
) -> ToolResult:
    ...
```

设计原则：

- 默认作为“发现/浏览工具”，不作为通用问答主链路
- Agent 默认不应手写 cursor；由 ADK 隐藏分页细节
- 保留 `cursor` 高级参数，便于面板/管理型调用方做续页

2. 内部调用链（含选路）

1. 参数规范化：
   - `limit` clamp 建议 `1~50`（底层支持到 `100`）
   - `mentioned_since` 若提供，ADK 前置校验时间格式
   - `cursor` 作为 opaque token 透传（ADK 不解析内部格式）
2. 调用 `GET /memory/v1/entities`
3. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`
4. 可选多页聚合（`auto_page=true`）：
   - 仅管理/面板场景使用
   - 设置页数上限（如 `max_pages<=3`）避免 token 爆炸

说明：

- 底层会在 `user_tokens` 缺失时自动回退到 `u:{tenant_id}`
- 底层 `cursor` 非法值会静默回到 `0`（首页）；ADK 应避免把无效 cursor 静默透传

3. 输出映射规则（底层 -> LLM 可见层）

- `total=0` / `entities=[]` -> `matched=false`, `message="未找到实体候选"`
- 有结果 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `entities`
  - `total`
  - `has_more`
  - `next_cursor`（若有）

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| `mentioned_since` 格式无效 | 底层会静默按 `null` 处理 | `matched=false`, `message="时间格式无效"` | `error_type="invalid_input"` | ADK 前置拦截，避免误查更大范围 |
| `cursor` 非法 | 底层 `_decode_cursor` 会回到首页 | 正常返回（但语义可能错页） | `resolution_meta.cursor_invalid=true` | ADK 建议本地校验 cursor 格式 |
| 空结果 | `200 + entities=[]` | `matched=false` | — | 不是错误 |
| `limit` 过大 | 底层 clamp 到 `100` | 正常返回 | `resolution_meta.limit_clamped=true` | ADK 建议更严格默认（<=50） |
| 服务端 `5xx` | 服务器异常 | `matched=false`, `message="实体发现服务暂时不可用"` | `error_type="server_error"`, `retryable=true` | 可自动重试 |

5. 上下文预算估算（初版）

- 默认单页（`limit<=20`）：`M`
- 大页或多页聚合：`M ~ L`
- 默认策略：小页 + 不自动翻页；Agent 真需要浏览时再开启 `auto_page`

6. 测试要点（至少 3 条）

1. `cursor` 合法/非法两种输入的映射行为（尤其非法 cursor 不应静默误导）
2. 空结果返回 `matched=false` 且保留 `total/has_more` 语义
3. `mentioned_since` 非法输入被 ADK 前置拦截
4. `auto_page=true` 时页数上限生效，避免无限翻页

#### 6.6.12 `list_topics`（详细规范，覆盖 `/memory/v1/topics`）

1. ADK 工具签名（建议）

```python
async def list_topics(
    *,
    query: str | None = None,
    parent_path: str | None = None,
    min_events: int | None = None,
    limit: int = 20,
    cursor: str | None = None,         # 高级：游标续页
    auto_page: bool = False,
) -> ToolResult:
    ...
```

设计原则：

- 与 `list_entities` 对齐：默认发现/浏览用途，隐藏分页细节
- 可作为 `topic_timeline` 前的候选探索工具，但默认不加入通用对话 Agent 工具集

2. 内部调用链（含选路）

1. 参数规范化：
   - `limit` clamp 建议 `1~50`（底层支持到 `100`）
   - `min_events` clamp 建议 `>=0`
   - `cursor` 作为 opaque token 透传并本地校验
2. 调用 `GET /memory/v1/topics`
3. 来源模式标记（调试层）：
   - `source_mode = "graph_filter"`
4. 可选多页聚合（`auto_page=true`）：
   - 同 `list_entities`

说明（当前实现特征）：

- 响应中的 `display_name` 当前实现固定为 `null`（ADK 不应依赖）
- 响应包含 `status_thresholds`（ongoing/paused 天数阈值），可用于调试或前端展示，不必默认送入 LLM 上下文

3. 输出映射规则（底层 -> LLM 可见层）

- `topics=[]` -> `matched=false`, `message="未找到话题候选"`
- `topics` 非空 -> `matched=true`
- LLM 可见层建议 `data` 结构：
  - `topics`
  - `total`
  - `has_more`
  - `next_cursor`（若有）
- 调试层可附：
  - `status_thresholds`

4. 边界行为映射表

| 场景 | 底层行为 | LLM 可见层 | 调试层 | 备注 |
| --- | --- | --- | --- | --- |
| `cursor` 非法 | 底层 `_decode_cursor` 回首页 | 正常返回（可能错页） | `resolution_meta.cursor_invalid=true` | ADK 本地校验更稳妥 |
| `min_events` 过小/负值 | 底层行为依赖实现细节 | ADK 前置 clamp（如 `>=0`） | `resolution_meta.min_events_clamped=true` | 保持稳定性 |
| 空结果 | `200 + topics=[]` | `matched=false` | — | 不是错误 |
| `display_name=null` | 当前实现特征 | 不影响 `matched` | `resolution_meta.display_name_unavailable=true`（可选） | ADK 不应依赖此字段 |
| 服务端 `5xx` | 服务器异常 | `matched=false`, `message="话题发现服务暂时不可用"` | `error_type="server_error"`, `retryable=true` | 可自动重试 |

5. 上下文预算估算（初版）

- 默认单页（`limit<=20`）：`M`
- 多页聚合或话题名称较长时：`M ~ L`
- 默认策略：小页 + 不自动翻页

6. 测试要点（至少 3 条）

1. 空结果返回 `matched=false` 且保留分页字段语义
2. `cursor` 非法输入被 ADK 本地识别/处理，不静默误导页码
3. `display_name=null` 不影响工具输出稳定性（不依赖该字段）
4. `status_thresholds` 默认不送入 LLM，上调试层可见

### 6.7 全量 API 详细规范覆盖计划（本文件内持续扩展）

> 目的：明确本文件将覆盖全部相关 API 的执行规范，而非仅保留评估结论。  
> 状态说明：`已展开（详细规范）` / `评估索引已完成，待展开`。

| API | 对应 ADK tool name / 定位 | 当前状态 | 计划波次 |
| --- | --- | --- | --- |
| `/memory/v1/entities` | `list_entities` | 已展开（详细规范） | Wave 2 |
| `/memory/v1/topics` | `list_topics` | 已展开（详细规范） | Wave 2 |
| `/memory/v1/resolve-entity` | `_resolve_if_needed` / `find_entity` | 已展开（内部辅助步骤规范） | Wave 1 |
| `/memory/v1/state/properties` | `state property vocab`（ADK 启动缓存） | 已展开（缓存/映射辅助规范） | Wave 1 |
| `/memory/v1/topic-timeline` | `topic_timeline` | 已展开（详细规范） | Wave 2 |
| `/memory/v1/entity-profile` | `entity_profile` | 已展开（详细规范） | Wave 1 |
| `/memory/v1/quotes` | `quotes` | 已展开（详细规范） | Wave 2 |
| `/memory/v1/relations` | `relations` | 已展开（详细规范） | Wave 2 |
| `/memory/v1/time-since` | `time_since` | 已展开（详细规范） | Wave 1 |
| `/memory/v1/explain` | `explain`（只接受 `event_id`） | 已展开（原子性约束，见 §6.4） | Wave 1 |
| `/memory/state/current` | `entity_status`（无 `when`） | 已展开（详细规范） | Wave 1 |
| `/memory/state/at_time` | `entity_status`（有 `when`） | 已展开（详细规范） | Wave 1 |
| `/memory/state/changes` | `status_changes` | 已展开（详细规范） | Wave 1 |
| `/memory/state/what-changed` | `status_changes`（对外优先命名） | 已展开（详细规范） | Wave 1 |
| `/memory/state/time-since` | `state_time_since` | 已展开（详细规范） | Wave 1 |
| `/memory/state/pending/list` | `review_pending`（ops） | 评估索引已完成，待展开 | Wave 3 |
| `/memory/state/pending/approve` | `review_pending`（ops） | 评估索引已完成，待展开 | Wave 3 |
| `/memory/state/pending/reject` | `review_pending`（ops） | 评估索引已完成，待展开 | Wave 3 |

### 6.8 Layer 2: 语义路由 API 设计定位（Agentic API）

> 本节定义 Layer 2 的架构定位与设计约束。详细实现规范在 Layer 1 首批工具可测后单独出文档（Phase D）。

#### 6.8.1 产品形态

```
POST /memory/agentic/query
Body: {"query": "张三最近在忙什么？"}

返回（结构化数据，不是自然语言答案）：
{
  "query": "张三最近在忙什么？",
  "tool_used": "entity_profile",
  "tool_params": {"entity": "张三", "include": ["facts", "events"]},
  "matched": true,
  "needs_disambiguation": false,
  "message": null,
  "data": {
    "entity": {"id": "e-123", "name": "张三", "type": "PERSON"},
    "facts": [...],
    "recent_events": [...]
  }
}
```

#### 6.8.2 内部流程（极薄路由器）

```
用户输入（自然语言）
    |
    v
Step 1: LLM 意图识别 + 参数提取（1 次 LLM 调用）
    |  输入：用户 query + 工具 schema 列表
    |  输出：tool_name + tool_params
    |  约束：tool_choice="required"（强制选一个工具）
    v
Step 2: 调用 Layer 1 工具（纯函数调用，无 LLM）
    |  entity_profile(entity="张三", include=["facts","events"])
    v
Step 3: 返回结构化结果（不做答案生成）
    |  透传工具的 matched/data/needs_disambiguation
    |  附加 query/tool_used/tool_params 元信息
    v
调用方拿到结构化数据
```

#### 6.8.3 设计约束

| 约束 | 规则 | 理由 |
| --- | --- | --- |
| LLM 调用次数 | **1 次**（意图+参数提取合一） | 延迟和成本最小化 |
| 是否生成自然语言答案 | **不生成** | 调用方可能不是聊天场景；避免信息损耗 |
| 多步推理 | **首版不做**——只路由到单个工具 | 多步推理交给调用方 Agent 编排 |
| `needs_disambiguation` 处理 | **透传**——路由层不替用户做决定 | 调用方决定追问还是猜 |
| 工具 schema 加载 | 默认加载 5 个核心工具（参见 §6.2 分组策略） | 降低 LLM 选择压力 |

#### 6.8.4 与 Layer 1 的关系

- Layer 2 **完全依赖** Layer 1 工具层：它不直接调 Infra API，只调包装后的工具函数
- Layer 2 的路由 prompt 和工具 schema 直接由 Layer 1 的函数签名生成
- Layer 1 可以独立使用（SDK/MCP 场景），Layer 2 是可选的上层入口

#### 6.8.5 落地时机

- **前置条件**：Layer 1 首批工具（entity_profile / time_since / quotes / entity_status）已落地并通过工具级单测
- **首版范围**：单步路由（1 个 query -> 1 个工具调用 -> 1 个结构化返回）
- **后续扩展**：多步推理、上下文续查、歧义对话管理

---

## 7. 对 Infra API / 文档的针对性改造建议（不破坏当前边界）

### 7.1 P0（优先，低风险）

1. 持续维护 `开发者API 说明文档.md` 的 `5.22/5.23` 契约精度（已完成首轮补齐）
- 已完成：
  - `5.23` 状态接口返回体字段表补齐
  - `what-changed / time-since` 重复小节修复
- 后续重点：
  - 新增字段/行为变更时同步更新
  - 对 `5.22` 与 `5.23` 的错误语义标注保持一致

2. 在 ADK 层统一错误语义
- 对底层 `404`、`found=false`、`200+null`、`503纯文本` 做统一封装

3. 将“评估索引层”逐步升级为“全量详细规范”
- 按 `3.5` 模板为每个 API 补齐：
  - 工具签名
  - 调用链
  - 输出映射
  - 边界行为映射表
  - 上下文预算

### 7.2 P1（中期，收益高）

1. 增强 `/memory/v1/state/properties` 词表内容
- 增加 `aliases` / 中英文同义词字段（或配套词表文件）
- 直接提升状态类 Agent 的属性解析成功率

2. 为重型查询提供 SDK 轻量默认策略
- `topic-timeline`、`entity-profile`、`quotes`、`explain` 统一默认小 `limit`
- 需要时再拉详情，降低 token 与延迟开销

3. ADK 增加歧义决策规范
- `resolve-entity` 出现 `candidates` 时：
  - 优先上下文重试
  - 再追问用户
  - 不允许静默猜测

### 7.3 P2（可选，按需求推进）

1. 对状态接口增加语义友好的 alias 工具（SDK/MCP 层）
- 不改 Infra 路由，先通过 SDK/MCP 提供稳定“面向 Agent 的工具名”

2. 统一观测与诊断结构
- 将底层 `debug/trace` 收敛到门面层 `resolution_meta/debug`

---

## 8. Agent 开发与 ADK 改造的执行规范（Do / Don’t）

### 8.1 Do（必须做）

1. 所有实体型查询先做实体解析（`resolve-entity`）
2. 所有状态型查询先做属性映射（`state/properties`）
3. 时间表达统一在 ADK 层归一化（自然语言 -> ISO）
4. 对歧义场景显式返回候选或追问
5. 对重型接口采用“轻量默认、按需展开”的调用策略

### 8.2 Don’t（禁止做）

1. 不在 Agent prompt 中硬编码 UUID 作为主要查询方式
2. 不把复杂语义解析逻辑下沉回 `modules/memory/api/server.py`
3. 不在歧义解析失败时静默选择一个候选
4. 不让通用对话 Agent 直接调用 `pending/approve`、`pending/reject`

---

## 9. 验收标准（后续 ADK 改造完成时对照）

1. Agent 可以用语义输入完成以下问题，而无需用户提供 UUID
- “张三最近在忙什么？”
- “我们上次聊项目推进是什么时候？”
- “张三和李四是什么关系？”
- “张三现在的工作状态是什么？”
- “张三去年底的工作状态是什么？”

2. 歧义场景下有稳定行为
- 返回候选或触发追问，不出现静默误判

3. 错误表现稳定
- 对 `404 / 503 / 504 / invalid_time` 在 ADK 层有统一错误语义

4. 文档与实现一致
- `开发者API 说明文档.md`（5.22 / 5.23）与当前代码契约一致
- 本文档与 ADK 工具实现一致

---

## 10. 与现有文档的关系（避免冲突）

1. 本文档是“Agent 可用性 + ADK 改造遵循”
- 面向 ADK/SDK/MCP 开发与 API 产品化落地

2. `开发者API 说明文档.md`
- 仍是底层 HTTP API 契约说明的主文档（字段级真值表）

3. `语义记忆API架构决议与用户故事_v1.md`
- 仍是产品视角与架构分层决议文档

三者关系：

- 架构决议文档：回答“为什么这样分层”
- 开发者 API 文档：回答“底层接口如何调用”
- 本文档：回答“Agent/ADK 应如何正确使用这些接口”
