# 语义记忆 API 架构决议与新增能力用户故事

> 版本：v1.1 | 日期：2026-02-22 | 状态：已决议，Phase 0-3 已完成

---

## 1. 背景

### 1.1 当前位置

- **远程主线**（`origin/main`）：包含基础的记忆写入（ingest）、检索（retrieval）、图谱管理（graph/v0）和底层配置接口，共 67 个路由，**无语义记忆 API**。
- **当前工作分支**（`rewrite/memory-from-c9`）：在 `origin/main` 之上新增了 17 个面向产品的语义记忆路由（`/memory/v1/*` + `/memory/state/*`），并完成了 Phase 0-3 全部 Infra 增强。共 84 个路由，全测绿（492 passed, 6 skipped）。

### 1.2 决策起因

在审查 `feature/api-upgrade-long-memory-agent` 分支（c9 后续修改）的过程中，发现其引入了 `SemanticResolver`（多策略自然语言解析器），将"用文字描述查事件/实体"的智能逻辑嵌入 Infra 层的每个 API 中。经评估：

1. 这些解析逻辑本质上是在 Infra 层**硬编码了一个微型 Agent**（正则规则 + LLM 回退瀑布），违反了"每个 API 做好一件事"的原则。
2. 代码混乱（同一路由注册两次、6116 行 server.py、286 行单体函数），引入了 12 个失败测试。
3. 这些能力**天然适合由外层 Agentic ADK 实现**，而不是由 Infra API 内建。

---

## 2. 架构决议

### 2.1 核心原则

**Memory Infra 只做图书馆，不做图书管理员。**

- **Infra 层**：确定性、低延迟、可缓存的"原子操作"——存储、索引、检索、图遍历。输入精确 ID → 返回结构化结果。
- **ADK 层**：基于 LLM 的智能编排——理解自然语言意图 → 调用 Infra 工具 → 多步推理 → 组织回答。不确定性在这一层被封装。

### 2.2 分层架构

```
┌───────────────────────────────────────────────────────────┐
│  Agentic ADK（Agent Development Kit）                      │
│                                                            │
│  · LLM 理解用户意图与上下文                                 │
│  · 编排多步调用（resolve → query → explain → 组织回答）     │
│  · 处理歧义、代词、模糊引用                                 │
│  · 不确定性在此层消化                                       │
│                                                            │
│  工具集：search_memory / get_entity_profile / explain_event │
│         / get_relations / resolve_entity / topic_timeline   │
└─────────────────────────┬─────────────────────────────────┘
                          │ HTTP / 函数调用
┌─────────────────────────▼─────────────────────────────────┐
│  Memory Infra（MOYAN_AGENT_INFRA）                         │
│                                                            │
│  · 简洁 ID-Based API：给 ID → 返回结果                     │
│  · Graph RAG：给文本 → 向量 + 图混合检索 → 返回候选列表     │
│  · Ingest：对话 → 抽取事件/知识 → 建图                      │
│  · 所有操作：确定性、低延迟、可缓存、可测试                  │
└───────────────────────────────────────────────────────────┘
```

### 2.3 职责边界判定标准

以下表格用于判断一个新能力应该放在哪一层：

| 判定条件 | 放 Infra | 放 ADK |
|---|---|---|
| 输入是精确 ID 或结构化参数 | ✅ | |
| 输入是自然语言，需要语义理解 | | ✅ |
| 操作是确定性的（相同输入 = 相同输出） | ✅ | |
| 需要 LLM 做意图识别或候选推理 | | ✅ |
| 需要多步编排（先查 A，再根据 A 查 B） | | ✅ |
| 是写入链路的数据质量增强（归一化、去重） | ✅ | |

### 2.4 关于 SemanticResolver / SemanticService 的决议

| 组件 | 决议 | 理由 |
|---|---|---|
| `SemanticResolver` | ❌ **不纳入 Infra** | 其核心逻辑（代词判断、候选抽取、LLM 回退）是 Agent 行为。由 ADK 层自然实现 |
| `SemanticService` | ❌ **不纳入 Infra** | 它是对 SemanticResolver + GraphService 的编排封装，属于 ADK 层职责 |
| `complex_search` 参数 | ❌ **不纳入 Infra** | 控制"是否走 LLM 回退"，是 Agent 策略参数，不应出现在 Infra API 契约中 |
| `TopicNormalizer` 增强 | ✅ **纳入 Infra** | 写入时的数据质量保障，确定性纯函数 |
| `TopicRegistry` | ✅ **纳入 Infra** | 写入时的 topic 去重，减少数据碎片 |
| `Mention（主链路消费 LLM participants/mentions）` | ✅ **纳入 Infra** | 写入链路增强，补全图建造工厂对 LLM 抽取结果的消费与建边 |
| `Explain 端点` | ✅ **纳入 Infra** | 给定 event_id 的纯图遍历，是 ADK 的必备工具 |

---

## 3. 新增 API 全景（相对 origin/main）

### 3.1 新增路由一览

当前分支相对 `origin/main` 新增了 **17 个路由**，分为两个族群：

#### 语义记忆查询族（/memory/v1/*）—— 10 个

| 路由 | 方法 | 产品定位 |
|---|---|---|
| `/memory/v1/entities` | GET | 列出租户下的实体列表 |
| `/memory/v1/topics` | GET | 列出租户下的话题列表 |
| `/memory/v1/resolve-entity` | POST | 根据实体名称模糊匹配，返回候选 entity_id |
| `/memory/v1/entity-profile` | POST | 根据实体 ID 获取画像（属性 + 事实 + 近期事件） |
| `/memory/v1/quotes` | POST | 根据实体/话题获取关联的原始对话原文 |
| `/memory/v1/relations` | POST | 根据实体 ID 获取关系图谱（邻居 + 首次见面） |
| `/memory/v1/topic-timeline` | POST | 根据话题 ID 获取事件时间线 |
| `/memory/v1/time-since` | POST | 根据话题/实体查询"距上次提及多久" |
| `/memory/v1/explain` | POST | 根据事件 ID 获取证据链（已实现） |
| `/memory/v1/state/properties` | GET | 列出可查询的状态属性 |

#### 状态管线族（/memory/state/*）—— 8 个

| 路由 | 方法 | 产品定位 |
|---|---|---|
| `/memory/state/current` | POST | 查询实体当前状态 |
| `/memory/state/at_time` | POST | 查询实体在指定时间的状态 |
| `/memory/state/changes` | POST | 查询实体状态变更历史 |
| `/memory/state/what-changed` | POST | 查询指定时间段内发生了什么变化 |
| `/memory/state/time-since` | POST | 查询距离上次状态变更多久 |
| `/memory/state/pending/list` | POST | 列出待审核的状态变更 |
| `/memory/state/pending/approve` | POST | 批准待审核的状态变更 |
| `/memory/state/pending/reject` | POST | 拒绝待审核的状态变更 |

---

## 4. 用户故事（按能力分组）

### 4.1 实体画像（entity-profile）

**作为** Agent 或前端开发者，
**我希望** 传入一个实体 ID 或名称，获取该实体的完整画像（基本信息、已知事实、近期相关事件），
**以便** 在对话中为用户提供个性化的记忆回顾，例如"关于张三，系统知道以下信息……"

**验收标准**：
- 传 `entity_id` 时直接返回画像
- 传 `entity`（文本名）时，通过 `resolve-entity` 做简单名称匹配找到 ID，再返回画像
- 未找到实体时返回稳定的空结构 `{entity: null, facts: [], recent_events: []}`
- 响应时间 ≤ 200ms（无 LLM 依赖）

---

### 4.2 关系图谱（relations）

**作为** Agent 或前端开发者，
**我希望** 传入一个实体 ID，获取它与其他实体之间的关系（类型、强度、首次见面事件），
**以便** 回答"张三和李四是什么关系？他们是怎么认识的？"这类问题。

**验收标准**：
- 支持 `max_hops`（默认 2，最大 4）控制图谱探索深度
- 支持 `rel_whitelist` 过滤关系类型
- 传入 `other_entity_id` 时额外返回 `first_meeting`（两人首次共现的事件）
- 支持 `neighbor_cap_per_seed` 限制每个种子节点的邻居数量

---

### 4.3 原话摘录（quotes）

**作为** Agent 或前端开发者，
**我希望** 传入实体 ID 或话题 ID，获取与之相关的原始对话语录（含时间码），
**以便** 在记忆回顾中引用真实的对话内容，例如"张三在 1 月 15 日说过：'项目下周必须定稿'"。

**验收标准**：
- 返回的每条 quote 包含 `text`、`utterance_id`、`t_media_start`、`t_media_end`
- 支持 `limit` 参数控制返回条数
- 按时间倒序排列

---

### 4.4 话题时间线（topic-timeline）

**作为** Agent 或前端开发者，
**我希望** 传入一个话题 ID，获取该话题下所有事件的时间线，
**以便** 回答"'项目推进'这个话题最近有哪些进展？"

**验收标准**：
- 返回 `timeline[]`，每项包含 `event_id`、`summary`、`t_abs_start`、`importance`
- 支持 `time_range` 过滤时间区间
- 支持 `keywords` 进一步筛选
- 支持 `limit` 控制条数

---

### 4.5 距上次提及（time-since）

**作为** Agent 或前端开发者，
**我希望** 传入话题 ID 或实体 ID，查询"距离上次提到这个话题/这个人有多久了"，
**以便** 触发记忆唤起提醒，例如"你已经 30 天没有和张三联系了"。

**验收标准**：
- 返回 `days_ago`（整数天数）、`last_event`（最近一次相关事件摘要）、`mentions_count`
- 支持 `topic + entity` 联合约束（AND 语义，取交集）

---

### 4.6 事件证据链（explain）

**作为** Agent 或前端开发者，
**我希望** 传入一个事件 ID，获取系统是基于哪些原始对话和证据链得出这个事件的，
**以便** 向用户解释"为什么系统记住了这件事"，建立对 AI 记忆的信任。

**验收标准**：
- 输入：`event_id`（必填）、`debug`（可选，默认 false）
- 输出：稳定结构 `found` + `event_id` + `event/entities/places/timeslices/evidences/utterances/utterance_speakers/knowledge`
- 未命中事件时：返回 `200` + `found=false` + 空数组/空对象结构（而非 404）
- 响应时间 ≤ 300ms（纯图遍历，无 LLM 依赖）
- 这是 Agentic ADK 实现"记忆溯源"的**不可替代的原子工具**

---

### 4.7 实体解析（resolve-entity）

**作为** Agent 或前端开发者，
**我希望** 传入一个实体名称（文本），获取候选实体列表及其 ID，
**以便** 在不确定精确 ID 时，进行模糊匹配后选择最佳候选。

**验收标准**：
- 输入：`name`（必填）、`entity_type`（可选）、`limit`（可选，默认 5）
- 输出：候选列表 `[{id, name, type, score}]`
- 匹配策略：Neo4j 全文索引 + 精确 CONTAINS 双路

---

### 4.8 实体 / 话题列表（entities、topics）

**作为** Agent 或前端开发者，
**我希望** 列出租户下所有已知的实体或话题，
**以便** 做发现式浏览（"记忆中有哪些人/话题？"）。

**验收标准**：
- GET 请求，支持 `limit` 和 `offset` 分页
- 返回 `[{id, name, type, mention_count}]`

---

### 4.9 状态管线（state 族）

**作为** Agent 或前端开发者，
**我希望** 查询或管理实体的"动态状态"（如"张三当前住在北京"、"项目状态：进行中"），
**以便** 实现状态追踪、变更检测和审核流。

| 场景 | 对应接口 |
|---|---|
| "张三现在住在哪？" | `state/current` |
| "张三一个月前住在哪？" | `state/at_time` |
| "张三的住址变了几次？" | `state/changes` |
| "上周有什么变化？" | `state/what-changed` |
| "距上次状态变更多久？" | `state/time-since` |
| "有待确认的状态更新吗？" | `state/pending/list` |
| "确认/拒绝这条更新" | `state/pending/approve` / `reject` |

**验收标准**：
- 低置信度的状态变更自动进入 pending 队列（阈值可配，默认 0.8）
- 时间乱序的变更自动标记为 `pending_out_of_order`
- 状态操作不依赖 LLM，是纯图谱元数据操作

---

### 4.10 Infra 增强能力：场景串联说明

> 以下 4 个能力不是独立的 HTTP API，而是 Infra 层内部的数据质量增强和查询支撑。它们共同服务于一个贯穿性的产品场景。

**场景**：用户"小王"三个月来和 AI 助手聊了几十次。某天他问：

> "我上个月跟张三讨论项目进度的时候，他好像说了一句很重要的话，你还记得吗？"

要回答这个问题，AI 需要完成一条完整的"记忆回溯链"。四个增强能力分别对应这条链上的四个环节——**缺了任何一个，链就断了**：

```
用户说了一段话（"今天跟张三讨论了项目推进"）
    |
    v
LLM 抽取 + 图建造消费：从 `participants/mentions` 识别并接通"张三"的图关联边  <-- 数据进得来
    |
    v
TopicNormalizer：把"项目推进"标准化为统一 ID      <-- 数据站得稳
    |
    v
TopicRegistry：和之前的"项目推进会"合并为同一话题  <-- 数据不碎片
    |
    v
    ...... 一个月后 ......
    |
    v
用户问："张三上次说的重要的话是什么？"
    |
    v
系统通过"张三" -> `INVOLVES` / `MENTIONS` 关联边 -> 找到"项目推进会"事件
系统通过"项目进度" -> Normalizer/Registry -> 同一个话题
    |
    v
Explain：从事件 -> 展开证据链 -> 给出原话和来源   <-- 答案说得清
```

---

### 4.11 事件证据链溯源（Explain 端点）

**用户场景**

AI 告诉小王："张三在 1 月 15 日的讨论中说过'这个时间表太紧了，至少需要延后两周'。" 小王追问："你确定是他说的？你怎么知道的？"

**没有 Explain 时**：AI 只能说"我记得有这件事"，但说不出"这个记忆是从哪段对话、哪句原话、通过什么推理得出的"。用户无法验证，**信任度打折**。

**有了 Explain 后**：系统返回完整证据链（结构化图遍历结果）：
- **原始语录**：小王在 1 月 15 日 14:32 说了"今天跟张三开了个项目推进会"（附时间码）
- **证据**：张三的发言被系统记录为"时间太紧，需要延后两周"
- **关联知识**：项目推进会 -> 相关的背景知识节点

**作为** Agent 或前端开发者，
**我希望** 传入事件 ID 后，获取系统得出该事件的完整证据链（原始语录 + 结构化证据 + 关联知识），
**以便** 向用户展示"AI 的记忆依据"，让用户可以验证和信任 AI 的记忆能力。

**产品价值**：这是 AI 记忆产品的**信任基石**。没有可解释性，AI 记忆就是一个用户无法验证的黑盒，信任会随使用时间递减。

**实现状态**：已完成（`POST /memory/v1/explain`）

---

### 4.12 话题归一化（TopicNormalizer 增强）

**用户场景**

小王第一次聊天提到了"项目推进会"，第二次说的是"项目进度"，第三次用英文说了"project progress"。

**没有 TopicNormalizer 增强时**：系统里有三个碎片化的话题节点。当用户查"项目进度"的时间线时，只能看到挂在"项目进度"这一个节点下的事件，**漏掉了另外两次聊天里的相关事件**。

**有了 TopicNormalizer 增强后**：三种不同的表达经过 `normalize_topic_text()` 归一化后，都被标准化为同一个 `topic_id`（deterministic key）。查一次就能拉出所有相关事件。

**作为** 记忆系统的数据质量保障机制，
**我需要** 在写入和查询时对话题文本做统一归一化（大小写统一、空格/标点标准化、中英文兼容），
**以便** 确保同一话题无论用户怎么表述，在图谱里始终指向同一个节点，查询时不会因措辞差异而漏召回。

**产品价值**：直接影响 `topic-timeline` 和 `time-since` 两个核心接口的**召回完整度**。用户如果发现"明明聊过项目推进但系统说没聊过"，会认为 AI 的记忆力不行。

**实现状态**：已完成（`normalize_topic_text()` + `TopicNormalization` dataclass，LRU 缓存）

---

### 4.13 话题注册表（TopicRegistry）

**用户场景**

小王用了三个月，累计聊天 50 次，围绕"项目推进"这个话题有 10 种不同的说法："项目推进会"、"项目推进情况"、"推进进度"、"进展讨论"……

**没有 TopicRegistry 时**：即使 TopicNormalizer 能做基础归一化，但"项目推进"和"推进进度"归一后的结果可能仍然不同（因为词序不同）。随着时间推移，同一话题碎片成 5-10 个节点，**时间线被割裂成多段**，每段只有几条事件。

**有了 TopicRegistry 后**：系统在第一次写入"项目推进"时注册了一个 canonical key。后续第五次聊天提到"推进进度"时，系统先查注册表，发现已有同主题的注册项，就**复用已有的 `topic_id`**，不新建节点。50 次聊天的相关事件全部挂在同一条时间线上。

**作为** 记忆系统的数据一致性保障机制，
**我需要** 在写入时维护一个按租户/域分桶的话题注册表，确保跨会话的相同话题始终归到同一个 `topic_id`，
**以便** 用户在长期使用后，时间线不会因为措辞漂移而碎片化，保持"越用越好用"的体验趋势。

**产品价值**：这是"长期使用体验"的守护者。短期内碎片不明显，但 3 个月后如果同一话题被拆成 10 段，用户查时间线只能看到 1/10 的内容，会彻底丧失对记忆完整性的信心。

**当前实现策略**：
- 确定性 key 优先（基于 SHA1 哈希），规避相似度匹配初期的误判风险
- 进程内字典，持久化（Redis/Neo4j）留到下一迭代
- Jaccard / 语义相似合并刻意延后，等可观测数据充分后再启用

**实现状态**：已完成（确定性 key 版本，无相似合并）

---

### 4.14 对话提及/参与者建边（消费 LLM `participants/mentions`）

**用户场景**

小王说了一句："今天跟张三聊了聊项目的事。"系统从中抽取出了"项目推进"这个事件，但**没有把"张三"这个名字关联到事件上**。

一个月后，小王问："张三最近在忙什么？"系统查"张三"相关的事件——结果为空。不是因为没聊过，而是因为**写入时没有建立"张三"与该事件之间的关联**。

**没有这一步时**：问题并不一定出在 LLM 没抽到。Stage 3 的统一抽取器已经会输出 `events[].participants` 和 `knowledge[].mentions`，但如果图建造工厂不消费这些字段，它们就只停留在 JSON 里，无法变成图谱里的实体关系边。结果仍然是 `entity-profile`、`relations`、`quotes` 三个接口覆盖率受限。

**有了这一步后**：系统在主链路中直接消费 LLM 抽取结果，并在图谱里补全关系边：
- 消费 `events[].participants`，建立 `Event --[INVOLVES]--> Entity`
- 消费 `knowledge[].mentions`，建立 `Knowledge --[MENTIONS]--> Entity`

从此，"张三最近在忙什么"这类查询不再依赖额外规则扫描，而是直接复用 LLM 已抽取出的结构化结果（覆盖率上限提升，链路更干净）。

**作为** 记忆系统的图谱覆盖率增强机制，
**我需要** 在图建造主链路中消费 LLM 已输出的 `participants/mentions` 字段，并建立实体与知识/事件的关联边，
**以便** 提升 `entity-profile` / `relations` / `quotes` 接口的覆盖率上限——让 AI 不仅记住"发生了什么事"，还记住"跟谁有关"。

**产品价值**：直接决定了"AI 能记住多少人"。这是图谱实体覆盖率的天花板。关键价值不在于新增一条规则旁路，而在于把 LLM 已经抽取出来的 `participants/mentions` 真正接入图谱主链路。

**当前实现策略**：
- **主链路消费** `events[].participants` 与 `knowledge[].mentions`，不新增规则型旁路
- 在图建造阶段统一做名称清洗、去重、实体复用/创建，避免重复建边
- `Event -[INVOLVES]-> Entity` 与 `Knowledge -[MENTIONS]-> Entity` 均写入图结构，供后续查询与 explain 使用
- 与既有 speaker 派生 `INVOLVES` 做去重，减少重复边
- 保持 Infra 边界清晰：复杂歧义消解/自然语言推断仍留给 ADK 层

**实现状态**：已完成（主链路已接通）

## 5. Agentic ADK 的 Infra 依赖清单

当 ADK 层需要实现"用自然语言查记忆"时，它需要调用以下 Infra 工具：

```
用户："帮我看看张三最近在忙什么"

Agent 推理过程：
  Step 1: resolve-entity(name="张三")     → entity_id="e-abc-123"
  Step 2: entity-profile(entity_id=...)   → 画像 + 近期事件列表
  Step 3: 组织自然语言回答

用户："我们上次聊项目推进是什么时候？"

Agent 推理过程：
  Step 1: retrieval(query="项目推进")      → 候选事件列表
  Step 2: time-since(topic_id=...)        → days_ago=15
  Step 3: explain(event_id=...)           → 证据链（可选）
  Step 4: 组织自然语言回答

用户："张三和李四是什么关系？"

Agent 推理过程：
  Step 1: resolve-entity(name="张三")     → entity_id_a
  Step 2: resolve-entity(name="李四")     → entity_id_b
  Step 3: relations(entity_id=a, other_entity_id=b)  → 关系 + first_meeting
  Step 4: 组织自然语言回答
```

**ADK 不需要任何 Infra 内部没有的能力**——所有子步骤都由已有 API 覆盖，Agent 只负责理解意图和编排调用顺序。

---

## 6. 能力路线图（Infra 侧）

| 阶段 | 内容 | 产品价值 | 状态 |
|---|---|---|---|
| Phase 0 | GraphService / Neo4jStore 底层方法补齐 | 支撑后续所有能力 | ✅ 已完成 |
| Phase 1 | `POST /memory/v1/explain` 端点 | ADK "记忆溯源"必备工具（见 4.11） | ✅ 已完成 |
| Phase 1 | TopicNormalizer 增强（`normalize_topic_text`） | 话题查询召回率提升（见 4.12） | ✅ 已完成 |
| Phase 2 | TopicRegistry（确定性 key 优先，无相似合并） | 写入时防碎片（见 4.13） | ✅ 已完成 |
| Phase 3 | Mention / participants 建边（主链路消费 LLM 输出） | 图谱实体覆盖天花板（见 4.14） | ✅ 已完成（主链路已接通） |

---

## 7. 不纳入 Infra 的能力（ADK 层实现）

以下能力曾在 `feature/api-upgrade-long-memory-agent` 分支中作为 Infra 代码实现，经架构决议后移交 ADK 层：

| 能力 | 原实现方式 | ADK 接管后的实现方式 |
|---|---|---|
| 用自然语言查事件 | `SemanticResolver.resolve_event_id`（正则 + 图检索 + LLM 回退瀑布） | Agent 调用 `retrieval` API 做语义检索，自行从候选中选择最佳 |
| 用自然语言查实体 | `SemanticResolver.resolve_entity_id`（代词保护 + 文本抽取 + 频次排序） | Agent 调用 `resolve-entity` API，LLM 天然能区分代词和实体名 |
| 多步推理组合查询 | 5 个 API 各自内建 Resolver 逻辑 | Agent 按意图编排多次 API 调用，灵活组合 |
| `complex_search` 回退控制 | API 层面的 flag 参数 | Agent 自行决定是否需要更深层的检索策略 |

**ADK 层的详细设计和实施规划为独立项目，不在本文档范围内。**
