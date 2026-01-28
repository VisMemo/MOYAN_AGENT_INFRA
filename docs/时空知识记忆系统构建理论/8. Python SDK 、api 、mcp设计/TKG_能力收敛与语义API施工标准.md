# 基于真实实现的 API 能力收敛（最终版）

> 本文目标：基于 **当前仓库真实实现** 收敛“能做什么 / 不能做什么 / 先做什么”。  
> 核查日期：2026-01-27（以本地代码为准）。  
> 说明：本文只对 **MOYAN 端实现**做事实核查；不对竞品做二次校验。

---

## 1. 关键发现总结

### 1.1 State 与 TRANSITIONS_TO：未实现（短期不能做 what-changed）

| 组件 | Schema 状态 | 实现状态 | 核查结论 |
|------|------------|----------|----------|
| State 节点 | ✅ 模型已定义 | ❌ 抽取管线不产生 | 代码中仅见模型/测试，无抽取落点 |
| HAS_STATE 边 | ✅ 已注册 | ❌ 无抽取生成 | Neo4j upsert 支持写入该关系，但暂无 extractor 产出 |
| TRANSITIONS_TO 边 | ⚠️ 文档曾提 | ❌ 未注册到 Neo4j 存储层 | Neo4j upsert 关系映射中未包含该关系 |
| valid_from/valid_to 字段 | ✅ 模型有 | ❌ 无时间点查询逻辑 | 模型字段存在，但缺少 “按时间点查询状态” 的查询实现 |

结论：`/memory/what-changed` **不可立即实现**，需要先补 State 抽取器 + TRANSITIONS_TO 存储注册 + 时间点查询。

---

### 1.2 Knowledge 与 topic_id：部分可用（topic-timeline 可做）

| 功能 | 状态 | 详情 | 核查结论 |
|------|------|------|----------|
| Knowledge 抽取 | ✅ 已实现 | 抽取产出 `statement` + `source_turn_ids` 等 | 已在 dialog TKG graph 构建中落地 |
| topic_id | ✅ Event 级别有 | LLM 抽取时生成，用于分组相关事件 | extractor 与 graph 构建均有字段处理 |
| Knowledge → Event 关联边 | ✅ 已实现 | **DERIVED_FROM**（不是 DESCRIBES） | 代码中关系类型为 `DERIVED_FROM` |
| 冲突检测 | ⚠️ 部分 | 依赖 LLM merge/decide 逻辑，无确定性自动检测 | “是否冲突” 仍需新增能力来产品化 |

结论：`/memory/topic-timeline` 可以基于 `topic_id` 过滤事件实现（但需处理 topic_id 的模糊匹配/同义归一）。

---

### 1.3 `/retrieval/dialog/v2`：很强（适合作为上层语义 API 底座）

| 能力 | 状态 | 详情 |
|------|------|------|
| 多路召回 | ✅ | Event / Utterance / Knowledge / Entity / Time 等路由 |
| RRF 融合 | ✅ | 含 recency 与 multi-route 加权 |
| with_answer | ✅ | 内置 RAG，支持 BYOK |
| tkg_explain | ✅ | 返回关联实体/知识的图扩展 |

结论：新的语义化 API（如 explain/topic-timeline/relations 等）可以封装 `/retrieval/dialog/v2` 与 Neo4j 查询作为统一实现底座。

---

### 1.4 Neo4j 图查询：大部分已实现（可直接封装对外 API）

| 查询 | 状态 | 方法 |
|------|------|------|
| entity_timeline | ✅ | `query_entity_timeline()`：返回证据时间线 |
| event 列表 | ✅ | `query_events()`：支持 entity/place/source 等过滤 |
| first_meeting | ✅ | `query_first_meeting()`：两实体首次共同事件 |
| event_evidence | ✅ | `query_event_evidence()`：完整证据链 |
| time_slices_by_range | ✅ | `query_time_slices_by_range()` |
| co_occurs 构建 | ✅ | `build_cooccurs_from_timeslices()` |
| co_occurs 查询 | ⚠️ 间接 | 需通过 `expand_neighbors()` 扩散查询 |
| 模式分析 | ❌ | 理论文档有，但代码未实现 |

---

## 2. 基于真实实现的 API 优先级矩阵

| API | 底层依赖 | 实现难度 | 可行性 | 优先级 |
|-----|----------|----------|--------|--------|
| `/memory/explain` | `query_event_evidence()` 直接封装 | 🟢 极低 | ✅ 立即可做 | P0 |
| `/memory/topic-timeline` | `query_events()` + `topic_id` 过滤 | 🟢 低 | ✅ 立即可做 | P0 |
| `/memory/relations` | `query_first_meeting()` + `expand_neighbors()` | 🟢 低 | ✅ 立即可做 | P0 |
| `/memory/quotes` | `query_entity_evidences()` + Utterance 过滤 | 🟢 低 | ✅ 立即可做 | P1 |
| `/memory/entity-profile` | `resolve_entities()` + 聚合 Knowledge/Event | 🟡 中 | ✅ 可做 | P1 |
| `/memory/time-since` | `query_events()` + 时间计算 | 🟢 低 | ✅ 可做 | P1 |
| `/memory/what-changed` | ❌ State 未落地 | 🔴 高 | ❌ 需先补抽取/查询 | P2 |
| `/memory/patterns` | ❌ 模式分析未实现 | 🔴 高 | ❌ 需新开发 | P2 |
| `/memory/contradictions` | ⚠️ 依赖 LLM | 🟠 中高 | ⚠️ 需新开发 | P2 |

---

## 2.1 将 “TKG 能力字典” 收敛为开发者可用能力（Phase 1）

> 背景：TKG 节点/边类型可以发散出大量“可问的问题”，但开发者并不想学习 TKG。  
> 原则：**隐藏复杂度**，用“产品场景”封装语义化 API；Phase 1 优先交付“可直接用、可解释、可控”的查询能力。

### 2.1.1 面向 Agent/AI 伴侣的核心诉求（落到 API）

| 开发者诉求 | 对应问题（例） | Phase 1 推荐 API |
|-----------|----------------|------------------|
| 用户画像建设 | “这个用户什么偏好？有哪些稳定事实？” | `/memory/entity-profile` |
| 时间线连续性 | “日本旅行这件事后来怎么样了？” | `/memory/topic-timeline` |
| 事件-实体关联 | “小明最近出现过吗？和谁相关？” | `/memory/relations` + `/memory/quotes` |
| 可解释/可溯源 | “这个结论从哪来的？原话是什么？” | `/memory/explain` + `/memory/quotes` |
| 记忆可控 | “这条记忆错了/过时了，怎么纠正/失效？” | Phase 2：治理 API（feedback/invalidate/delete-by-id） |
| 时效性与变化检测 | “这个信息还有效吗？最近有什么变化？” | P2：`/memory/what-changed`（依赖 State/Transitions） |

### 2.1.2 按节点类型看：Phase 1 覆盖范围（哪些先做、哪些先放）

| TKG 节点类型（概念） | Phase 1 是否覆盖 | 通过哪些 API 暴露 | 备注 |
|---------------------|------------------|------------------|------|
| TimeSlice（时间切片） | ✅ | `/memory/topic-timeline`、`/memory/time-since` | 时间范围/排序/间隔计算 |
| SpatioTemporalRegion（时空区域） | ⚠️ 部分 | `/memory/topic-timeline`（可加 place filter） | 暂不做“轨迹/路径”承诺 |
| Entity（实体） | ✅ | `/memory/entity-profile`、`/memory/relations` | 画像/关系/首次出现 |
| Event（事件） | ✅ | `/memory/topic-timeline`、`/memory/explain` | 事件列表 + 证据链 |
| State（状态） | ❌ | - | 抽取不产出，Transitions 不可用（见 1.1） |
| Knowledge/Fact（知识） | ✅ | `/memory/entity-profile`、`/memory/explain` | Facts + provenance + evidence |
| Evidence（证据） | ✅ | `/memory/quotes`、`/memory/explain` | 原话/多证据聚合 |
| Hypothesis/PredictedEvent（预测） | ❌ | - | 后续可作为 `time_origin='predicted'` 扩展 |
| Pattern/Rule（模式） | ❌ | - | 模式分析未实现（见 1.4） |

### 2.1.3 概念“边类型”与当前实现映射（避免口径漂移）

> 目的：外部讨论常用 “DESCRIBES/TRANSITIONS_TO” 这类概念边名，但我们当前实现里未必存在同名关系；需要明确映射，避免 PRD/实现对不上。

| 概念边类型（讨论口径） | 当前实现中的关系/做法 | 状态 |
|------------------------|------------------------|------|
| SUPPORTED_BY（结论 ← 证据） | `SUPPORTED_BY`（Knowledge → UtteranceEvidence 等） | ✅ 已实现 |
| DERIVED_FROM（推理 ← 来源） | `DERIVED_FROM`（Knowledge → Event） | ✅ 已实现 |
| TRANSITIONS_TO（状态转移） | 未注册关系写入 + 无抽取产出 | ❌ 未实现 |
| HAS_STATE（实体有状态） | Neo4j upsert 支持 `HAS_STATE`（Entity → State），但缺抽取 | ⚠️ 仅存储能力就绪 |
| DESCRIBES（知识描述实体） | 当前抽取链路主要是 Knowledge ↔ Event/Evidence；未见稳定 `DESCRIBES` 产出 | ⚠️ 需决定是否引入或以现有边替代 |
| EQUIV_PENDING（待确认等价） | `PendingEquiv` 节点 + admin 审批接口（最终落地为 `EQUIV`） | ✅ 已实现（治理向） |

### 2.1.4 Phase 1 非目标（避免重复设计/过早承诺）

- 不直接暴露 TKG 节点/边 CRUD 给一般开发者（避免学习成本与污染风险）。
- 不新增 `/memory/context` 这类“重复检索能力”的 API：如需 prompt 注入，优先做 **格式化/聚合层**（基于已有 `/retrieval/dialog/v2` 产物组装），避免两套召回逻辑。
- 不承诺 pattern/state/预测 等“算法型能力”在 Phase 1 可用；先把可解释的查询能力做成产品。

## 3. Phase 1 推荐实现清单（6 个 API）

### ✅ P0 - 立即可实现（底层完全就绪）

1. `/memory/explain` — 记忆溯源  
   - 底层：`query_event_evidence()` 直接封装  
   - 工作量：~2h（主要是 response schema 转换）

2. `/memory/topic-timeline` — 主题时间线  
   - 底层：`query_events()` + `topic_id` 过滤 + 时间排序  
   - 工作量：~4h（需要 topic 相似度/精确过滤策略）  
   - 注意：`topic_id` 为 LLM 生成字符串，需考虑模糊匹配与归一

3. `/memory/relations` — 关系查询  
   - 底层：`query_first_meeting()` + `expand_neighbors()` +（可选）CO_OCCURS  
   - 工作量：~4h（需聚合多种关系类型）

### ✅ P1 - 需少量开发（底层 80% 就绪）

4. `/memory/quotes` — 原话检索  
   - 底层：`query_entity_evidences()` 过滤 UtteranceEvidence  
   - 工作量：~3h（主要是 subtype/类型过滤与排序）

5. `/memory/entity-profile` — 实体画像  
   - 底层：`resolve_entities()` + `query_events()` + Knowledge 聚合  
   - 工作量：~6h（聚合多类信息、去重、排序）

6. `/memory/time-since` — 时间间隔查询  
   - 底层：`query_events()` + 时间排序 + 距今计算  
   - 工作量：~2h

---

## 3.1 方法论补充：避免语义召回污染的“Hybrid 检索范式”

> 目标：既避免**纯语义召回的随机性与污染**，又避免**全图遍历的不可扩展成本**。  
> 原则：**先硬过滤，后语义补全；先候选召回，后图聚合**。

### 3.1.1 “Topic Timeline” 的标准检索流程

1) **硬过滤优先（结构化信号）**  
   - 优先级：`topic_id` → `tags/topic_path` → `entity_id/place_id` → `time_range`  
   - 能用结构化字段筛选，就不要让语义模型决定“什么是相关”。

2) **语义召回仅作为候选生成**  
   - 只用于扩大候选集合（如 topK=50/100），**不直接作为最终 timeline**。  
   - 候选集合再进入图查询阶段。

3) **图侧精确聚合（有界查询）**  
   - 对候选 `event_ids` 做 `IN` 查询，结合 time slice 排序/分桶。  
   - 可选解释链：`tkg_explain` 做 1-2 hop 扩散（有上限）。

**结论**：`Topic Timeline` 的准确性 = **硬过滤**（结构化字段）+ **候选召回**（语义）+ **图聚合**（时间/证据）。

### 3.1.2 “实体关系/原话” 类 API 的标准检索流程

- **relations**：`entity_id` 作为种子 → 有界扩散（1-2 hop + rel 白名单）→ 统计共现  
- **quotes**：`entity_id` → UtteranceEvidence 过滤 → 时间倒序  

**关键**：图扩散必须有 `max_hops / rel_whitelist / neighbor_cap`，避免大图退化。

---

## 3.2 方法论补充：事件抽象阶段必须产出“可过滤标签”

> 如果事件抽象只产出“summary + embedding”，检索就只能依赖语义召回，污染不可控。  
> **事件抽象阶段必须额外产出“可过滤线索”**，用于硬过滤和归一化。

### 3.2.1 推荐字段（Event 层）

- `topic_id` / `topic_path`（建议层级化：例如 `travel/japan`）  
- `tags`（受控词表，支撑精确过滤）  
- `keywords`（自由词，用于轻量词法 gating）  
- `entity_ids` / `place_ids`（把“日本”变成实体/地点 ID）  
- `time_bucket`（年/月/周桶，辅助时间维度过滤）  

### 3.2.2 归一化策略（避免 topic_id 漂移）

- **同义归一**：`日本旅行 / 去日本 / 东京之旅` → 统一 `travel/japan`  
- **类别优先**：先归到大类（travel），再细分（japan）  
- **长期稳定**：topic_id 必须跨会话保持一致，否则 timeline 会碎片化

### 3.2.3 归一化流水线（可执行标准）

**输入**：Event.summary + Evidence/Utterance + Entities/Places + time_range  
**输出**：`primary_topic_id` + `topic_ids[]` + `tags[]` + `keywords[]`

1) **预处理**  
   - 统一大小写、去噪标点、分词  
   - 识别核心实体/地点（如 Japan/Tokyo）  

2) **候选主题生成（规则优先，语义补充）**  
   - 规则词典：`旅行/机票/酒店/行程` → travel  
   - 地点强制：若出现 Place=Japan，优先映射 `travel/japan`（结合 travel 词）  
   - 语义补全：仅在规则不足时调用 LLM/embedding，产出候选 topic 列表  

3) **层级化归一（topic_path）**  
   - 固定格式：`<domain>/<subdomain>/<region>`（例如 `travel/japan`）  
   - 规则映射到 path：  
     - 日本旅行 → `travel/japan`  
     - 日本动漫 → `entertainment/anime/japan`  
     - 日本股市 → `finance/stock/japan`  

4) **过滤与去噪**  
   - 必须满足：候选 topic 与关键词/实体至少 **2/3 信号一致**  
   - 不一致时：仅保留最强候选作为 `primary_topic_id`，其他放弃  

5) **最终写入**  
   - `primary_topic_id`：单值（用于稳定检索与 timeline）  
   - `topic_ids`：可多值（用于召回补充）  
   - `tags`：受控词表（支持硬过滤）  
   - `keywords`：自由词（用于轻量 gating）  

### 3.2.4 多主题与冲突处理

- **主/次主题**：始终写入一个 `primary_topic_id`，其余放入 `topic_ids`  
- **冲突处理**：若两个候选 topic 同分且语义冲突（如 `travel/japan` vs `entertainment/anime/japan`），默认拒绝并降级为 `topic_ids` 只保留与 Place/Entity 一致者  
- **跨域混合事件**：例如“在日本看动漫”  
  - primary：`entertainment/anime/japan`  
  - secondary：`travel/japan`  

### 3.2.5 词表与版本化（避免线上漂移）

- **受控词表版本化**：`tags_vocab_version` 写入 Event.metadata  
- **兼容原则**：词表只增不删，旧 topic_id 不改名，仅标记 deprecated  
- **变更规则**：新增 topic/path 必须提供 **映射表**，保证老数据可迁移  

---

## 3.3 方法论补充：State 的“更新链”必须是事务式写入

> State 不是静态事实，而是“随时间变化的实体属性”。  
> 正确做法：**旧状态关闭 + 新状态创建 + TRANSITIONS_TO 链接**。

### 3.3.1 State 的定义边界（必须先定清楚）

**最小定义**：  
`State = (subject_id, property, value, valid_from, valid_to, confidence, provenance)`  

**解释**：  
- **subject_id** 必须是单一实体（人/物/组织）  
- **property** 是状态维度（情绪/职业/位置/关系状态等）  
- **value** 是该维度的取值  

因此：  
- **一个实体可以有多条 State 链**（不同 property 彼此独立）  
- 例如：`mood/工作状态/居住地` 是三条状态链  

### 3.3.2 多主体状态：用“关系状态”而不是 State

**跨主体的状态**（如“恋爱关系/合作关系”）不是单一实体属性，应建模为：  

- **方案 A（推荐）**：关系边 + 时间属性  
  - `(小明)-[RELATIONSHIP {type:"恋爱", valid_from, valid_to}]->(小红)`  
- **方案 B（可选）**：虚拟主体  
  - `subject_id = pair:小明-小红`，property=relationship，value=恋爱  

**原则**：  
多主体状态 **不要** 强塞进单实体 State；否则查询逻辑会混乱。

### 3.3.3 最小更新逻辑（伪流程）

1) 定位当前有效状态：`(subject, property, valid_to is null or > t)`  
2) 若新值 == 旧值：仅更新 `last_seen_at/valid_to`  
3) 若新值 != 旧值：  
   - 关闭旧状态：`valid_to = t - ε`  
   - 创建新状态：`valid_from = t`  
   - 写入 `TRANSITIONS_TO` 边（old → new）

### 3.3.4 为什么必须这样做

- 否则“多个当前状态并存”，导致查询结果矛盾。  
- 没有 `TRANSITIONS_TO`，无法回答“状态如何变化”的问题。  
- State 才能承载“时效性/变化检测”这类高级能力。

### 3.3.5 抽取与更新分离（LLM 只负责候选）

**LLM 抽取阶段**（启发式）：  
- 从对话/音视频证据中抽取 `subject_id/property/value/confidence`  
- 允许误差，但必须带 `confidence/provenance`

**系统更新阶段**（确定性）：  
- 读取旧状态 → 比较 value → 关闭旧状态/创建新状态/写 TRANSITIONS_TO  
- **不依赖 LLM**，避免状态链被“语义漂移”污染

**低置信度处理**：  
- 可以先写入 `PendingState` 或跳过更新，避免误伤状态链

---

## 3.4 准确性评估建议（防止语义污染）

> 评估必须拆成“候选召回层”和“最终时间线层”，否则无法判断污染来源。

### 3.4.1 候选召回层（Retrieval）

- **Recall@K**：真实相关事件是否进入候选集合  
- **MRR**：相关事件排序是否靠前

### 3.4.2 时间线输出层（Timeline）

- **Precision@N**：前 N 条里真正相关的比例  
- **污染率**：非相关事件占比  
- **证据覆盖率**：每条是否能关联 evidence/quote  

### 3.4.3 对照实验

- A：纯语义召回  
- B：语义 + topic_id/tag gating  
- C：语义 + entity/place gating  
- 目标：显著降低污染率，且可控的 recall 损失  

---

## 3.5 终审补充（必须纳入施工）

> 来自终审评估的“必改项”，否则系统会退化或不可用。

1) **Phase 0.5 词表引导**  
   - 用真实数据统计 topic 分布，词表扩展到 >=50 topic_path / >=30 tags  
   - _uncategorized 占比需 <30%，否则禁止进入 Phase 1  

2) **_uncategorized 兜底机制**  
   - 任何无法归一化的事件必须落入 `_uncategorized/*`  
   - 避免 topic_path 为空导致系统退化为纯语义召回  

3) **State 兜底机制（_other + raw_value）**  
   - 状态值不在 allowed_values 时写 `_other` + `raw_value`  
   - 保证状态链不中断  

4) **新增接口（产品必需）**  
   - `/memory/v1/batch-feedback`：纠错/修正记忆  
   - `/memory/v1/prompt-compile`：上下文编译器，输出可直接注入的 prompt  
   - `/memory/v1/temporal-stats`：频率/周期/最近时间统计（替代 time-since）  

5) **State 压缩（Snapshot/Compaction）**  
   - 防止 TRANSITIONS_TO 链过长导致查询性能下降  

## 4. Phase 2 待开发（需基础设施补全）

| API | 需要先做什么 |
|-----|-------------|
| `/memory/what-changed` | 1) 开发 State 抽取器<br>2) 注册 `TRANSITIONS_TO` 关系写入<br>3) 实现时间点状态查询（Cypher + GraphService） |
| `/memory/patterns` | 1) 实现 `mine_frequent_subgraphs`（或等价）<br>2) 周期检测算法 |
| `/memory/contradictions` | 1) 语义冲突检测逻辑<br>2) 可能需要 LLM 调用与可解释证据链 |

---

## 5. 收敛后的 API 设计（Phase 1）

### 5.1 `/memory/explain`（封装 `query_event_evidence()`）

Request:

```yaml
claim: "用户喜欢草莓"  # 或 event_id
user_tokens: ["u:1"]
max_evidence: 5
```

Response:

```yaml
claim: "用户喜欢草莓"
is_supported: true
confidence: 0.91
evidence_chain:
  - type: "user_statement"
    when: "2025-01-20 14:30"
    quote: "我现在更喜欢草莓了"
    speaker: "用户"
  - type: "inferred"
    when: "2025-01-25"
    detail: "讨论下午茶时主动提草莓蛋糕"
related_entities: ["草莓", "用户"]
```

### 5.2 `/memory/topic-timeline`（封装 `query_events()` + topic_id 过滤）

Request:

```yaml
topic: "日本旅行"
user_tokens: ["u:1"]
limit: 20
```

Response:

```yaml
topic: "日本旅行"
timeline:
  - when: "2025-01-15"
    summary: "首次提到想去日本"
    confidence: 0.92
  - when: "2025-02-20"
    summary: "开始查机票"
    confidence: 0.88
status: "ongoing"
last_update: "2025-02-20"
```

### 5.3 `/memory/relations`（封装 `query_first_meeting()` + `expand_neighbors()`）

Request:

```yaml
entity_a: "小明"
entity_b: "小红"  # 可选
user_tokens: ["u:1"]
```

Response:

```yaml
relations:
  - type: "同事"
    strength: 0.85
    first_mentioned: "2024-12-01"
    evidence_summary: "多次在工作对话中同时出现"
  - type: "朋友"
    strength: 0.72
    first_mentioned: "2025-01-10"
first_meeting:
  when: "2024-12-01"
  context: "讨论项目时首次提到"
```

### 5.4 `/memory/quotes`（封装 `query_entity_evidences()` + Utterance 过滤）

Request:

```yaml
topic: "草莓"  # 或 entity
user_tokens: ["u:1"]
limit: 10
```

Response:

```yaml
quotes:
  - text: "我现在更喜欢草莓了，苹果吃腻了"
    speaker: "用户"
    when: "2025-01-20 14:30"
    context_event: "讨论水果偏好"
```

### 5.5 `/memory/entity-profile`（聚合多源信息）

Request:

```yaml
entity: "小明"
user_tokens: ["u:1"]
```

Response:

```yaml
entity:
  name: "小明"
  type: "PERSON"
  aliases: ["阿明", "小明同学"]
facts:
  - "是一名工程师"
  - "喜欢打篮球"
relations:
  - target: "小红"
    type: "同事"
recent_events:
  - when: "2025-01-25"
    summary: "提到换工作的想法"
mentions_count: 15
first_mentioned: "2024-10-01"
```

### 5.6 `/memory/time-since`（时间间隔查询）

Request:

```yaml
topic: "健身"
user_tokens: ["u:1"]
```

Response:

```yaml
topic: "健身"
last_mentioned: "2025-01-22"
days_ago: 5
mention_count: 8
summary: "上次提到是周三去健身房"
```

---

## 6. 实施建议

### 6.1 Phase 1 工时估算

| API | 估算工时 | 依赖 |
|-----|---------|------|
| `/memory/explain` | 2h | 无 |
| `/memory/topic-timeline` | 4h | 无 |
| `/memory/relations` | 4h | 无 |
| `/memory/quotes` | 3h | 无 |
| `/memory/entity-profile` | 6h | 无 |
| `/memory/time-since` | 2h | 无 |
| 总计 | ~21h | - |

### 6.2 Phase 2 前置工作

| 工作项 | 估算工时 | 产出 |
|--------|---------|------|
| State 抽取器开发 | 16h | LLM prompt + 抽取逻辑 |
| `TRANSITIONS_TO` 边注册 | 2h | `neo4j_store` 关系映射补齐 |
| 时间点状态查询 | 8h | Neo4j Cypher + GraphService |
| Phase 2 基础设施总计 | ~26h | - |

---

### 6.3 Phase 1 落地需要补齐的最小工程项（Schema + 底层 API 暴露）

> 目标：先把“现有能力”以**稳定、易用、可测试**的方式暴露出来；不要在 Phase 1 引入新算法。

1) **对外语义化 HTTP 端点（新增）**  
- 新增：`POST /memory/explain`、`POST /memory/topic-timeline`、`POST /memory/relations`、`POST /memory/quotes`、`POST /memory/entity-profile`、`POST /memory/time-since`  
- 约束：请求只暴露 `user_tokens/session_id/query/topic/entity/...` 等“场景字段”，不要暴露 Neo4j label/rel 等内部细节。

2) **请求/响应 Schema（新增，作为公共契约）**  
- 为上述 6 个端点定义 Pydantic models（请求/响应/错误），并明确：  
  - 必选字段、默认值、分页/limit 行为  
  - 时间字段格式（ISO8601）与时区约定  
  - `evidence` 结构（quote/when/speaker/source_event_id 等）最小集

3) **底层能力复用策略（不重复造轮子）**  
- 优先直接封装图查询：`query_event_evidence/query_events/query_first_meeting/query_entity_evidences/query_entity_timeline` 等。  
- 需要“混合检索 + 融合”时，优先复用 `POST /retrieval/dialog/v2` 的多路召回产物，再做聚合/格式化输出（而不是另起一套召回逻辑）。

4) **权限与隔离（必做）**  
- tenant/user/session 三键隔离与校验必须与现有接口一致（避免跨用户泄漏）。

5) **可观测性与回归测试（必做）**  
- 每个新端点：结构化日志 + 最小单测（happy path + 权限/缺参 + 空结果）。  
- 覆盖“可解释链”的核心字段不为空（避免上线后返回空壳）。

6) **SDK 暴露（可选但强建议）**  
- 在 Python SDK（`omem` 客户端）新增同名方法，保证开发者用 SDK 一行调用到语义化能力（降低采纳门槛）。

## 7. 事实核查（代码定位）

> 用于证明本文关于“已实现/未实现”的判断来自真实代码，而不是凭空推断。

- **Neo4j 查询能力（已实现）**：`modules/memory/infra/neo4j_store.py`（`query_events/query_first_meeting/query_event_evidence/query_entity_timeline/query_time_slices_by_range/build_cooccurs_from_timeslices/expand_neighbors`）
- **实体解析（已实现）**：`modules/memory/application/graph_service.py`（`resolve_entities`）
- **Knowledge 抽取字段（statement/source_turn_ids）与 DERIVED_FROM 边（已实现）**：`modules/memory/domain/dialog_tkg_graph_v1.py`
- **topic_id 字段与抽取处理（已实现）**：`modules/memory/application/dialog_tkg_unified_extractor_v1.py`、`modules/memory/application/event_extractor_dialog_tkg_v1.py`、`modules/memory/application/prompts/dialog_tkg_unified_extractor_system_prompt_v1.txt`
- **State 模型/字段（存在但无抽取落地）**：`modules/memory/contracts/graph_models.py`（`State.valid_from/valid_to`）与单元测试
- **HAS_STATE/DERIVED_FROM 关系写入支持（已注册）**：`modules/memory/infra/neo4j_store.py`（upsert 关系映射 `rel_label`）
- **TRANSITIONS_TO（未注册）**：全仓库未找到该关系写入映射或抽取落点
