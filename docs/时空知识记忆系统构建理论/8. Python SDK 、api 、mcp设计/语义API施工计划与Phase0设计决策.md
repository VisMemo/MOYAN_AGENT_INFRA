# 语义 API 施工计划与 Phase 0 设计决策（长期维护）

> 本文档是 **施工蓝图**：明确“做什么、怎么做、做到什么算完成”。
> 任何实现、PRD、SDK 或 Schema 变更必须以此为基线并持续维护。

---

## 0. 如何使用本蓝图（执行顺序）

1) **先做 Phase 0**：把词表/归一化/State 规范定死（否则后续接口不可稳定）。
2) **再做 Phase 0.5**：词表引导（基于真实数据扩展到可用规模）。
3) **再做 Phase 1/2**：补 Schema + 抽取线索。
4) **再做 Phase 3/4**：State 更新链 + 语义 API。
5) **最后做评估和 PRD**：用指标验证污染率与召回率，写 PRD。

---

## 1. 实现计划表（总览）

### Phase 0：标准确认（立即做，避免返工）

**产出物（必须落地成文件/规范）**
- `topic_path` 规范 + 词表（见 2.1） → `modules/memory/vocab/topic_path.yaml`
- `tags` 受控词表（见 2.1） → `modules/memory/vocab/tags.yaml`
- `State property` 清单（见 2.2） → `modules/memory/vocab/state_properties.yaml`
- `多主体状态`建模规则（见 2.2）
- 归一化规则引擎（见 2.1.6） → `modules/memory/vocab/normalization_rules.yaml`
- 多语言同义词表（见 2.1.7） → `modules/memory/vocab/synonyms.yaml`

**完成标准（DoD）**
- 至少 5 份词表文件（YAML/JSON），可被抽取器与 API 同时读取
- topic_id 归一化规则写成“可执行步骤”（见 2.1.3）
- State property 列表可直接用于抽取器规则/提示词

### Phase 0.5：词表引导（真实数据驱动扩展）

> 目的：解决“词表过小导致大量事件降级”的系统性风险。  
> 这是 **Go/No-Go 的前置阶段**：不完成就不要进入 Phase 1。

**任务清单**  
0) **Day 0 统计**：跑历史对话样本，统计实体属性分布（为 State MVP 选 Top 3 property）  
1) 用测试/真实对话数据跑抽取器，收集 LLM 生成的 `topic_id` 原始分布  
2) 统计 top 100 高频 topic_id  
3) 人工审核并映射为正式 `topic_path`  
4) 生成 `normalization_rules.yaml` 与 `synonyms.yaml`  
5) 扩展词表到 **>=50 topic_path、>=30 tags**  
6) 建立“动态词表发现”流程（聚类 → 审核 → 入库）  

**完成标准（DoD）**  
- topic_path 覆盖率 ≥ 60%（以 **Event Index** 为口径，`source=tkg_dialog_event_index_v1`）  
- _uncategorized 占比 ≤ 30%（同上口径）  
- 形成第一版“真实数据驱动词表”  
- 输出一份 **State property Top 3** 的统计报告（作为 Phase 3 MVP 依据）  

### Phase 1：Schema 与索引补齐（底层基础）

**任务清单**
- Event 增加字段：`topic_path / tags / keywords / time_bucket / tags_vocab_version`
- 强化 `topic_id` 的稳定写入（已有字段，确保归一化输出）
- Qdrant payload/filter 支持：topic/tags/keywords/time_bucket
- Neo4j 索引：`(State.subject_id, State.property)`；必要时 `topic_id/topic_path` 索引
- **新增 _uncategorized 兜底策略**（见 2.1.8）

**完成标准（DoD）**
- Schema 更新 + 迁移/兼容说明
- 索引脚本可在测试库执行

---

## 1.1 Phase 1 施工细则（可直接执行）

> 目标：把“topic/tags/time_bucket”变成**可过滤、可索引、可稳定写入**的结构化信号，为 Phase 4 的语义 API 提供硬过滤能力。

### 1.1.1 字段定义（必须一致）

**Event 新增字段（Graph 层）**  
- `topic_path`: `Optional[str]`  
- `tags`: `Optional[List[str]]`（受控词表）  
- `keywords`: `Optional[List[str]]`（自由词）  
- `time_bucket`: `Optional[List[str]]`（建议多粒度桶）  
- `tags_vocab_version`: `Optional[str]`  

**字段格式规范**  
- `topic_path`: `domain/subdomain/region`（见 2.1.1）  
- `tags`: 受控词表，去重、小写化  
- `keywords`: 自由词，去重、去停用词  
- `time_bucket`: **数组**，固定包含以下三类（若可得）  
  - 年：`YYYY`  
  - 月：`YYYY-MM`  
  - 日：`YYYY-MM-DD`  
- `tags_vocab_version`: 如 `v1`、`v1.1`  

> 说明：多粒度桶比单桶更实用；如果只想存一个桶，则必须选择 **月桶**（`YYYY-MM`）。

### 1.1.2 必改文件清单（明确到路径）

| 目标 | 文件路径 | 修改要点 |
|------|---------|---------|
| Event Schema | `modules/memory/contracts/graph_models.py` | 给 `Event` 增加 `topic_path/tags/keywords/time_bucket/tags_vocab_version` 字段 |
| Vector payload | `modules/memory/application/graph_service.py::_prepare_tkg_vectors` | 将新字段写入 `MemoryEntry.metadata` |
| 搜索过滤 | `modules/memory/contracts/memory_models.py::SearchFilters` | 增加 `topic_path/tags/keywords/time_bucket` 过滤字段 |
| Qdrant 过滤映射 | `modules/memory/infra/qdrant_store.py` | 将新字段加入 payload filter 构建逻辑 |
| Neo4j 写入兼容 | `modules/memory/infra/neo4j_store.py` | 确认 Event 属性 `SET n += map` 可写入新字段（无需额外改动） |

### 1.1.3 数据写入规则（必须一致）

- Event 写入时：  
  - `topic_path` 必须来自归一化结果  
  - `tags` 只能来自受控词表（不允许自由扩展）  
  - `keywords` 可自由，但需去噪与去重  
  - `time_bucket` 由 `t_abs_start` 推导（若空则用 `t_abs_end`）  
  - 若抽取未提供 `topic_path/tags/keywords`，允许为 `null`（Phase 1 不强制回填）

### 1.1.4 兼容策略（不强制回填）

- Phase 1 **不做历史回填**，允许旧 Event 为 `null`  
- Phase 2 开始的新抽取必须写入完整字段  
- Phase 4 的语义 API 若缺 topic/tags → fallback 到语义候选召回  

### 1.1.5 索引策略（避免全图扫描）

- Neo4j：  
  - 必备索引：`(State.subject_id, State.property)`  
  - 可选索引：`Event.topic_path`、`Event.topic_id`  
- Qdrant：  
  - payload filter 支持 `topic_path/tags/keywords/time_bucket`  

### 1.1.6 验收清单（必须通过）

1) 新写入 Event 在 Neo4j 中可看到 `topic_path/tags/keywords/time_bucket`  
2) Qdrant payload 中可过滤到指定 `topic_path`  
3) SearchFilters 过滤生效（能过滤掉非同 topic 的 event）  
4) 回归：老数据无字段时不报错（兼容性通过）  

### Phase 2：抽取链路增强（结构化线索）

**任务清单**
- 抽取 prompt 增强：输出 `topic_id/topic_path/tags/keywords`
- 规则优先的 **topic 归一化流水线**（规则优先 + 语义补全）
- 低置信度处理：不写入 `primary_topic_id` 或写入候选列表
- **归一化异步策略**：允许“先写后洗”（避免同步 LLM 延迟）
- **动态词表发现**：基于真实数据聚类生成候选 topic
- **State 抽取失败降级**：抽取失败不阻塞 Event 写入，仅记录日志或进入重跑队列

**完成标准（DoD）**
- 抽取器能稳定输出 `topic_path + tags + keywords`
- 归一化模块有单测（同义词归一/冲突降级）
- State 抽取失败时 Event 仍可正常入库（无阻塞）

---

## 1.2 Phase 2 施工细则（可直接执行）

> 目标：让抽取链路产出“结构化线索”，保证 Phase 4 的语义 API 不再依赖纯语义召回。

### 1.2.1 抽取器输出结构（必须有）

**Event 抽取输出必须包含**：
- `topic_id`（原始 LLM 输出）  
- `topic_path`（归一化后路径）  
- `tags[]`（受控词表）  
- `keywords[]`（自由词）  
- `confidence`（对 topic 的置信度，可选）  

**最小示例（抽取器输出片段）**：

```json
{
  "summary": "讨论了日本旅行的行程安排",
  "topic_id": "日本旅行",
  "topic_path": "travel/japan",
  "tags": ["travel", "planning"],
  "keywords": ["日本", "旅行", "机票"],
  "confidence": 0.82
}
```

### 1.2.2 必改文件清单（明确到路径）

| 目标 | 文件路径 | 修改要点 |
|------|---------|---------|
| 抽取器输出 | `modules/memory/application/dialog_tkg_unified_extractor_v1.py` | 增加 topic/tags/keywords 输出字段 |
| 抽取器输出 | `modules/memory/application/event_extractor_dialog_tkg_v1.py` | 同步增加字段并透传 |
| 抽取 Prompt | `modules/memory/application/prompts/dialog_tkg_unified_extractor_system_prompt_v1.txt` | 增加 topic/tags/keywords 的 JSON 字段说明 |
| 图构建 | `modules/memory/domain/dialog_tkg_graph_v1.py` | 将抽取输出写入 Event 对象 |
| 归一化模块 | `modules/memory/application/*`（新增模块） | topic_path/tags 归一化逻辑封装 |

### 1.2.3 归一化处理（必经步骤）

**规则优先，语义补充**：
1) 词表规则匹配（travel/finance/health…）  
2) 地点强制映射（Japan → travel/japan）  
3) 语义补充（规则不足时才调用 LLM/embedding）  
4) 一致性过滤（关键词/实体/地点 ≥ 2/3）  

**输出约束**：  
- `topic_path` 必须来自归一化模块  
- `tags` 必须来自受控词表  
- `keywords` 可自由扩展但需去噪  

### 1.2.4 归一化执行策略（同步 vs 异步）

- **默认：异步归一化**（写入快、读取再洗）  
  - 同步路径只做规则匹配  
  - 未命中规则 → 进入异步队列进行语义补全  
- **适用场景**：实时对话必须先落库，归一化不阻塞写入  


### 1.2.5 低置信度策略

- `confidence < threshold`：只写入 `topic_id`，不写 `topic_path/tags`  
- 可选写入 `topic_ids[]` 作为候选，不进入 primary

### 1.2.6 单测与验收

**单测必须覆盖**：  
- 同义归一（日本旅行/去日本/东京之旅 → travel/japan）  
- 冲突降级（travel/japan vs entertainment/anime/japan）  
- 低置信度降级  

**验收清单（DoD）**  
1) 抽取输出包含 `topic_path/tags/keywords`  
2) 归一化模块可独立测试  
3) Event 中字段写入无丢失  

### Phase 3：State 增量更新链（确定性写入）

**任务清单**
- 新增 **State 更新服务**：读当前状态 → 比较 → 关闭旧状态 → 写新状态 → `TRANSITIONS_TO`
- `TRANSITIONS_TO` 关系注册到 Neo4j upsert
- **StateKey 锚点节点**（并发锁 + 唯一 current 指针）
- **幂等去重**：StateUpdate 去重节点或 update_id 唯一约束
- 可选：`CURRENT_STATE` 指针（加速读取）
- 低置信度：`PendingState` 或拒绝更新
- **阶段拆分建议**：
  - 3.1 基础设施（关系注册 + 查询接口）
  - 3.2 抽取能力（state_extractor + prompt）
  - 3.3 更新链（事务逻辑 + 乱序策略）
  - 3.4 状态压缩（Snapshot/Compaction）

**完成标准（DoD）**
- 同一 subject+property 只存在一个“当前有效状态”
- 变化发生时形成 `TRANSITIONS_TO` 链
- 乱序写入有可控策略（不破坏当前状态）

---

## 1.3 Phase 3 施工细则（可直接执行）

> 目标：让 State 具备“可追溯变化链”，且不会污染当前状态。

### 1.3.1 必改文件清单（明确到路径）

| 目标 | 文件路径 | 修改要点 |
|------|---------|---------|
| State 抽取 | `modules/memory/application/*` | 新增 State 抽取器或在现有抽取器中输出 state_candidates |
| Graph 写入 | `modules/memory/domain/dialog_tkg_graph_v1.py` | 将 state_candidates 转换为 State 节点 + 关系 |
| Graph Upsert | `modules/memory/infra/neo4j_store.py` | 注册 `TRANSITIONS_TO` 关系类型 |
| State 服务 | `modules/memory/application/graph_service.py` | 新增 State 更新链逻辑（事务式写入） |
| 幂等去重 | `modules/memory/infra/neo4j_store.py` | 新增 StateUpdate 或 update_id 去重逻辑 |
| StateKey | `modules/memory/infra/neo4j_store.py` | StateKey 节点 + 唯一约束 + CURRENT 指针 |

### 1.3.2 状态更新算法（必须一致）

**输入**：`subject_id, property, value, t, confidence`  

**流程**：  
1) 查询当前有效状态：`(subject_id, property, valid_to is null or > t)`  
2) 若 **value 相同**：更新 `last_seen_at`  
3) 若 **value 不同**：  
   - 关闭旧状态（`valid_to = t - ε`）  
   - 新建状态（`valid_from = t`）  
   - 写 `TRANSITIONS_TO`（old → new）  

**禁止**：不查询旧状态直接写新状态（会导致多当前状态并存）。

**时间精度约定（必须明确）**  
- 统一使用 **秒级 epoch** 或 **ISO 秒级**（推荐 `YYYY-MM-DDTHH:MM:SSZ`）  
- 当只有日期时：  
  - `valid_from = YYYY-MM-DDT00:00:00Z`  
  - `valid_to = YYYY-MM-DDT23:59:59Z`  
- ε 默认 1 秒（避免闭区间重叠），与时间精度保持一致  

### 1.3.3 乱序事件处理伪代码（明确逻辑）

```python
def update_state_with_ordering(subject_id, prop, value, t, confidence):
    current = get_current_state(subject_id, prop)
    if current is None:
        return create_state(subject_id, prop, value, valid_from=t)

    if t >= current.valid_from:
        # 正常时序
        if value == current.value:
            return touch_state(current, last_seen_at=t)
        close_state(current, valid_to=t - epsilon)
        new_state = create_state(subject_id, prop, value, valid_from=t)
        create_transition(current, new_state)
        return new_state
    else:
        # 乱序时序：写历史，不动当前
        prev = find_state_at_time(subject_id, prop, t)
        if prev and prev.value == value:
            return touch_state(prev, last_seen_at=t)
        hist = create_state(subject_id, prop, value, valid_from=t, valid_to=prev.valid_from - epsilon)
        create_transition(prev, hist)
        return hist
```

### 1.3.4 乱序与低置信度处理

- **乱序事件**（t < 当前 valid_from）：  
  - 默认策略：写入历史状态但不覆盖当前状态  
  - 可选策略：触发“链重算”任务  

- **低置信度**：  
  - 不更新主链，仅写 `PendingState`  
  - 后续人工/规则确认再转正  

**乱序处理分档（明确阶段）**  
- **档 A（MVP）**：乱序仅写 `PendingHistoricalState`，不插链  
- **档 B（增强）**：局部插入历史链（仅调整相邻节点，不全链重算）  

### 1.3.5 验收清单（DoD）

1) 对同一 subject+property 连续写入不会产生多条“当前有效状态”  
2) 变化发生时写入 TRANSITIONS_TO，状态链可追踪  
3) 乱序写入不会破坏当前状态  
4) 低置信度不会污染主链  
5) 幂等重放（同 event_id）不会新增重复 State  
6) 并发写入同一链不会出现多 CURRENT  

### 1.3.6 状态压缩（Snapshot/Compaction）

> 目的：防止 TRANSITIONS_TO 链过长导致查询性能退化。  

**策略**：  
- 每 **N 次变更** 或 **每 M 天** 生成 Snapshot 节点  
- Snapshot 记录：`subject_id/property/value/valid_from/valid_to/last_seen_at`  
- 查询时优先从 Snapshot 作为起点，减少深遍历  

**建议参数**（可调整）：  
- N = 50  
- M = 30 天  

### 1.3.7 幂等与并发锁（必须落地）

- **幂等 update_id**：  
  `update_id = sha1(tenant_id|user_id|subject_id|property|value|t|source_event_id)`  
  - 先 `MERGE (u:StateUpdate {update_id})`  
  - 已存在则直接返回（避免重复写）  
- **StateKey 锁节点**：  
  - `(:StateKey {tenant_id, user_id, subject_id, property})` 唯一约束  
  - `(StateKey)-[:CURRENT]->(State)` 作为当前状态指针  
  - 更新链在同一事务内完成，确保 **单 current**  
  - 优先使用 **version 乐观锁**（不依赖 APOC lock）  

### Phase 4：语义 API（版本化）

**新增端点（版本化）**
- `POST /memory/v1/explain`
- `POST /memory/v1/topic-timeline`
- `POST /memory/v1/relations`
- `POST /memory/v1/quotes`
- `POST /memory/v1/entity-profile`
- `POST /memory/v1/time-since`
- `POST /memory/v1/temporal-stats`
- `POST /memory/v1/batch-feedback`
- `POST /memory/v1/prompt-compile`
- `POST /memory/v1/state-feedback`（或 batch-feedback 支持 target_type=state）

**通用规则（必须遵守）**
- **Hybrid 检索**：硬过滤优先 → 语义候选 → 图聚合
- 所有请求必须包含 `tenant_id/user_tokens` 或等价隔离信息
- 不暴露 TKG 内部 label/rel 给开发者

**完成标准（DoD）**
- Pydantic 请求/响应 schema 完整
- 最小单测覆盖（缺参/权限/空结果）
- SDK 提供同名方法

---

## 1.4 Phase 4 施工细则（可直接执行）

> 目标：交付“开发者可直接调用”的语义化 API，隐藏 TKG 复杂度。
> 核心原则：**硬过滤优先 → 语义候选补全 → 图聚合输出**。

### 1.4.1 端点清单与职责（不可混用）

| API | 核心能力 | 禁止事项 |
|-----|----------|----------|
| `/memory/v1/explain` | 结论溯源 + 证据链 | 不能做全文召回 |
| `/memory/v1/topic-timeline` | 主题时间线 | 不能直接输出语义召回结果 |
| `/memory/v1/relations` | 实体关系 | 不能无限图扩散 |
| `/memory/v1/quotes` | 原话检索 | 不能只输出 summary |
| `/memory/v1/entity-profile` | 实体画像 | 不能只拼接 facts |
| `/memory/v1/time-since` | 时间间隔 | 不能忽略 time_range |
| `/memory/v1/temporal-stats` | 时间频率/周期统计 | 不能只返回最后一次时间 |
| `/memory/v1/batch-feedback` | 记忆纠错/修正 | 不能无证据直接覆写 |
| `/memory/v1/prompt-compile` | Prompt 组装 | 不能输出未压缩原始 JSON |
| `/memory/v1/state-feedback` | State 纠错/失效 | 不能删除历史节点 |

### 1.4.2 统一请求字段（规范）

所有 API 必须支持以下通用字段：
- `user_tokens` / `tenant_id`
- `session_id`（可选）
- `time_range`（可选）
- `limit`（可选，默认 20）

### 1.4.3 `/memory/v1/topic-timeline` 施工流程

**输入**：`topic` / `topic_id` / `time_range`

**执行**：
1) 若 `topic_id` 有值 → 直接硬过滤
2) 否则按 `topic` 走候选召回（retrieval/dialog/v2）
3) 候选 event_ids → 图查询（时间排序 + evidence 聚合）

**输出最小字段**：
- `topic` / `topic_id`
- `timeline[]`（when/summary/confidence/evidence_count）
- `status`（ongoing/paused/done）

### 1.4.4 `/memory/v1/relations` 施工流程

**输入**：`entity` / `entity_id` / `time_range`

**执行**：
1) resolve entity_id
2) 有界扩散（max_hops=1~2，rel_whitelist）
3) 关系聚合（共现次数 + 时间衰减）

**输出最小字段**：
- `relations[]`（type/strength/first_mentioned/evidence_summary）

### 1.4.5 `/memory/v1/quotes` 施工流程

**输入**：`entity` / `topic` / `time_range`

**执行**：
1) resolve entity/topic
2) 过滤 UtteranceEvidence
3) 时间倒序输出

**输出最小字段**：
- `quotes[]`（text/speaker/when/context_event）

### 1.4.6 `/memory/v1/entity-profile` 施工流程

**输入**：`entity`

**执行**：
1) resolve entity_id
2) 拉取 facts + relations + recent_events
3) 归一化输出

**输出最小字段**：
- `entity`（name/type/aliases）
- `facts[]`
- `relations[]`
- `recent_events[]`

### 1.4.7 `/memory/v1/time-since` 施工流程

**输入**：`topic` / `entity`

**执行**：
1) resolve topic/entity
2) 查询最近一次事件
3) 计算距今时间

**输出最小字段**：  
- `last_mentioned` / `days_ago`  

> 说明：`time-since` 将逐步升级为 `temporal-stats`，保留向后兼容。  

### 1.4.8 `/memory/v1/temporal-stats` 施工流程

**输入**：`topic` / `entity` / `time_range`

**输出**：  
- `last_mentioned`  
- `frequency`（频率）  
- `periodicity`（周期性）  

### 1.4.9 `/memory/v1/batch-feedback` 施工流程

**输入**：
- `target_id`（event/fact/entity）  
- `feedback_type`（correct/supplement/invalidate）  
- `feedback_text`（自然语言纠正）  

**输出**：  
- `status` + `patched_ids[]`  

### 1.4.9.1 `/memory/v1/state-feedback` 施工流程

**输入**：
- `state_id` 或 `(subject_id, property, valid_from)`  
- `feedback_type`（invalidate/correct/supplement）  
- `feedback_text`  

**输出**：
- `status` + `patched_state_ids[]`  

> 说明：**不删除 State 节点**，仅标记 `status=invalidated` 并追加证据链。  

### 1.4.10 `/memory/v1/prompt-compile` 施工流程

**输入**：  
- `responses[]`（来自 explain/profile/timeline 等）  
- `format`（markdown/xml/plain）  
- `max_tokens`  

**输出**：  
- `prompt`（压缩后的上下文字符串）  
- `token_count`  

### 1.4.11 验收清单（DoD）

1) 所有 API 支持 `time_range` / `session_id` 过滤
2) `/topic-timeline` 输出不含明显无关事件
3) `/relations` 扩散不超过 2 hop
4) `/quotes` 返回原话证据
5) SDK 同步提供方法
6) batch-feedback 可纠错并切断旧证据链  
7) prompt-compile 输出不超 token 上限  
8) state-feedback 支持失效/纠错且不删除历史节点  

### Phase 5：准确性评估（防污染）

- 指标分层：Recall@K / MRR；Precision@N / 污染率 / 证据覆盖率
- A/B：纯语义 vs 语义+topic_id/tag vs 语义+entity/place
- 输出：基准报告 + 污染率阈值（上线门槛）

---

## 1.5 Phase 5 施工细则（评估与上线门槛）

> 目标：量化语义污染与召回质量，避免“看起来能用但实际上误导”。
> 评估结果是 Phase 4 上线的硬门槛。

### 1.5.1 评估数据集准备（必须）

- 选取 50~100 个真实会话样本（覆盖生活/工作/兴趣等不同主题）  
- 每个样本人工标注：  
  - 正确的 topic timeline（时间线）  
  - 关键实体关系  
  - 原话 evidence  

### 1.5.2 指标定义（必须量化）

**召回层**  
- Recall@K  
- MRR  

**输出层**  
- Precision@N  
- 污染率（非相关事件占比）  
- 证据覆盖率（输出项是否包含 evidence/quote）  

### 1.5.3 A/B 实验设计（必须跑）

- A：纯语义召回  
- B：语义 + topic_id/tag 过滤  
- C：语义 + entity/place 过滤  
- D：语义 + topic_id/tag + entity/place（最终方案）  

### 1.5.4 上线门槛（必须定）

- 污染率 ≤ 15%  
- Precision@N ≥ 0.8  
- Evidence coverage ≥ 0.7  

### 1.5.5 词表健康度指标（新增）

- `topic_path_coverage` ≥ 0.60（口径：Event Index / `source=tkg_dialog_event_index_v1`）  
- `tags_coverage` ≥ 0.70（同上口径）  
- `state_value_coverage` ≥ 0.80  
- `_uncategorized_ratio` ≤ 0.30（同上口径）  

> 阈值可调整，但必须先有基线报告。

### 1.5.6 评估产出（必须归档）

- `reports/semantic_api_eval_baseline.md`  
- `reports/semantic_api_ablation.csv`  

### Phase 6：文档与对外说明

- 更新：`开发者API 说明文档.md`
- 更新：`SDK使用说明.md`
- 产出：PRD（基于实际 Schema + API）
- 补充：Prompt Compiler SDK 与 Feedback API 文档

---

## 1.6 Phase 6 施工细则（文档与对外说明）

> 目标：确保对外文档与实现一致，避免“接口做了但没人会用”。
> 文档必须可直接复制粘贴调用。

### 1.6.1 文档更新清单（必须同步）

- `开发者API 说明文档.md`：补全 `/memory/v1/*` 端点的请求/响应/错误码  
- `SDK使用说明.md`：增加 SDK 调用示例  
- 新增 PRD：写明目标用户、使用场景、验收指标  

### 1.6.2 文档最低要求（DoD）

1) 每个 API 至少 1 个完整 curl 示例  
2) Response 字段逐项解释  
3) 错误码表完整  
4) SDK 调用示例可运行  

### 1.6.3 版本记录（Changelog）

建议在本文档末尾维护更新记录：  
- 日期 / 版本 / 变更内容 / 负责人  

---

## 2. Phase 0 设计决策（必须先定）

### 2.1 Topic/Tag 规范（避免语义污染）

#### 2.1.1 topic_path 规范

- 格式：`<domain>/<subdomain>/<region>`
- 示例：
  - `travel/japan`
  - `finance/stock/japan`
  - `entertainment/anime/japan`
> 词表文件：`modules/memory/vocab/topic_path.yaml`

#### 2.1.2 tags 受控词表（硬过滤用）

- tags 必须稳定、小而精，避免无限扩张
- tags 不替代语义检索，只用于 **过滤/收敛**
> 词表文件：`modules/memory/vocab/tags.yaml`

#### 2.1.3 归一化流水线（可执行）

**输入**：Event.summary + Evidence/Utterance + Entities/Places + time_range

**输出**：`primary_topic_id` + `topic_ids[]` + `tags[]` + `keywords[]`

**步骤**
1) 预处理：清洗/分词/去噪
2) 规则优先：词典匹配 + 地点强制（例如 Place=Japan → travel/japan）
3) 语义补全：仅在规则不足时调用 LLM/embedding 得到候选
4) 过滤：候选必须满足 “关键词/实体/地点” 至少 2/3 一致
5) 写入：
   - `primary_topic_id`：单值（稳定检索）
   - `topic_ids`：多值（候选补全）
   - `tags`：受控词表
   - `keywords`：自由词

#### 2.1.4 冲突与多主题处理

- 同时出现 `travel/japan` 与 `entertainment/anime/japan`：
  - 若上下文明显是“动漫”，primary 选择 `entertainment/anime/japan`
  - 另一个放入 `topic_ids`
- 无法判断：降级，只保留与实体/地点一致的主题

#### 2.1.5 词表版本化

- `tags_vocab_version` 写入 Event.metadata
- 词表只增不删；旧 topic_id 不改名，仅标记 deprecated
- 新增 topic 必须提供“映射表”（旧值 → 新值）

#### 2.1.6 归一化规则引擎（数据结构示例）

词表文件：`modules/memory/vocab/normalization_rules.yaml`

```yaml
rules:
  - name: "地点强制映射"
    priority: 100
    match:
      places: ["Japan", "日本", "Tokyo", "东京"]
      keywords_any: ["旅行", "travel", "机票", "酒店"]
    output:
      topic_path: "travel/japan"
      tags: ["travel", "japan"]

  - name: "动漫内容识别"
    priority: 90
    match:
      keywords_any: ["动漫", "anime", "番剧", "声优"]
    output:
      topic_path: "entertainment/anime"
      tags: ["entertainment", "anime"]
```

#### 2.1.7 多语言归一化策略（必须明确）

- **语言优先级**：中文/英文统一映射到同一 `topic_path`
- **实体优先**：优先使用实体/地点 ID 作为归一化依据，避免多语言文本差异  
- **同义词表**：维护 `synonyms.yaml`（中/英/日常口语）  
> 词表文件：`modules/memory/vocab/synonyms.yaml`

#### 2.1.8 _uncategorized 兜底机制（必须有）

> 目的：避免“词表未覆盖 → topic_path 为空 → 退化为纯语义召回”。  
> 原则：**所有事件必须落入一个可过滤的 topic_path**。

- 新增保底路径（示例）：
  - `_uncategorized/general`
  - `_uncategorized/learning`
  - `_uncategorized/lifestyle`
  - `_uncategorized/work`
  - `_uncategorized/high_entropy`
- 当归一化失败时，**不写 null**，而写入 `_uncategorized/*`  
- 定期分析 `_uncategorized/*` 下的高频主题，升级为正式 topic_path  

> 词表文件：`modules/memory/vocab/topic_path.yaml`

#### 2.1.9 动态词表发现（Phase 0.5/2 必做）

> 目的：词表不是“拍脑袋”，必须来自真实对话分布。  
> 方式：**聚类发现 → 人工审核 → 入库为 topic_path/tags/synonyms**。

**流程**  
1) 收集 `topic_id/keywords/entities` 原始分布  
2) 聚类归并（topic embedding + 关键词共现）  
3) 审核/命名 → 写入 `topic_path.yaml`  
4) 同步更新 `normalization_rules.yaml` 与 `synonyms.yaml`  


### 2.2 State 规范（多链并行）

#### 2.2.1 State 定义

`State = (subject_id, property, value, valid_from, valid_to, confidence)`

- **subject_id**：单一实体
- **property**：状态维度（mood/job/location/health…）
- **value**：该维度取值

**原则**：
- 同一实体多 property → 多条状态链并行
- 不同 property 互不覆盖
- **MVP property 选择**：以 Phase 0.5 统计的 Top 3 为准（频率高 × 变化明确）

#### 2.2.2 多主体状态

- 多主体状态不要写入单一 State
- 推荐建模：关系边 + 时间属性
  - `(A)-[RELATIONSHIP {type:"恋爱", valid_from, valid_to}]->(B)`

#### 2.2.3 State property 词表示例

词表文件：`modules/memory/vocab/state_properties.yaml`

```yaml
properties:
  - name: mood
    description: "情绪状态"
    value_type: enum
    allowed_values: ["happy", "sad", "angry", "neutral", "anxious", "_other"]
    allow_raw_value: true

  - name: stress_level
    description: "压力水平"
    value_type: enum
    allowed_values: ["low", "medium", "high", "_other"]
    allow_raw_value: true

  - name: energy_level
    description: "精力状态"
    value_type: enum
    allowed_values: ["low", "normal", "high", "_other"]
    allow_raw_value: true

  - name: sleep_quality
    description: "睡眠质量"
    value_type: enum
    allowed_values: ["good", "ok", "poor", "_other"]
    allow_raw_value: true

  - name: location
    description: "当前位置"
    value_type: string

  - name: job_status
    description: "工作状态"
    value_type: enum
    allowed_values: ["employed", "unemployed", "job_seeking", "retired", "_other"]
    allow_raw_value: true

  - name: relationship_status
    description: "关系状态"
    value_type: enum
    allowed_values: ["single", "partnered", "married", "divorced", "_other"]
    allow_raw_value: true

  - name: health
    description: "健康状况"
    value_type: enum
    allowed_values: ["healthy", "sick", "recovering", "_other"]
    allow_raw_value: true
```

**State 兜底机制（必须有）**  
- 当 value 不在 allowed_values 内：  
  - `value = "_other"`  
  - `raw_value = <原始值>`  
- 这样保证状态链不中断，同时保留原始语义  

---

## 3. 语义 API 施工蓝图（可直接落地）

### 3.1 统一检索策略（全 API 通用）

**规则**：
1) **硬过滤优先**：topic_id/tags/entity/place/time_range
2) **语义召回仅做候选**：topK=50/100
3) **图聚合输出**：对候选 event_ids 做有界查询

**禁止**：直接把语义召回结果当最终 timeline/relations 输出。

---

### 3.2 `/memory/v1/topic-timeline`

**输入**：`topic` / `topic_id` / `time_range` / `session_id`

**流程**：
1) 若 `topic_id` 有值 → 硬过滤
2) 否则按 `topic` 走候选召回（retrieval/dialog/v2）
3) 候选集 → 图查询（事件时间排序 + evidence）

**输出**：时间线 + 状态标签（ongoing/paused/done） + evidence_count

---

### 3.3 `/memory/v1/relations`

**输入**：`entity` / `entity_id` / `time_range`

**流程**：
1) resolve entity_id
2) 有界扩散（1-2 hop + 白名单关系）
3) 聚合共现次数 + 时间衰减

**输出**：关系列表（type/strength/first_mentioned/evidence）

---

### 3.4 `/memory/v1/quotes`

**输入**：`entity`/`topic`/`time_range`

**流程**：
1) resolve entity_id 或 topic_id
2) 过滤 UtteranceEvidence
3) 时间倒序输出

**输出**：原话列表（text/speaker/when/context_event）

---

### 3.5 `/memory/v1/entity-profile`

**输入**：`entity` / `entity_id`

**流程**：
1) resolve entity_id
2) 拉取 facts/relations/recent_events
3) 输出画像 + 证据锚点

**输出**：profile + facts + relations + recent_events

---

### 3.6 `/memory/v1/time-since`

**输入**：`topic`/`entity`/`time_range`

**流程**：
1) resolve topic/entity
2) 查询最近一次事件
3) 计算距今时间

**输出**：last_mentioned + days_ago + summary

---

## 4. State 更新链（施工操作规程）

**输入**：`subject_id, property, value, t, confidence`

**写入规则**：
1) 查当前有效 State（subject+property，valid_to is null 或 > t）
2) 若 value 相同 → 更新 last_seen_at
3) 若 value 不同 → 关闭旧状态 + 创建新状态 + TRANSITIONS_TO
4) 低置信度 → 不更新主链（写 PendingState 或跳过）

**禁止**：无旧状态查询就直接写新状态（会造成多当前状态并存）。

---

## 5. 准确性评估（上线门槛）

- 候选层：Recall@K / MRR
- 输出层：Precision@N / 污染率 / 证据覆盖率
- 上线阈值：污染率必须低于设定阈值（待定）

---

## 6. 维护规则

- 本文档必须随实现迭代更新
- 每次变更追加 `Changelog`

## 7. Changelog（持续维护）

| 日期 | 版本 | 变更内容 | 负责人 |
|------|------|----------|--------|
| 2026-01-29 | v0.3 | 补充 StateKey/幂等/乱序分档/时间精度/State 反馈与降级策略 | - |
| 2026-01-28 | v0.2 | 词表扩展、Phase0.5、反馈/编译/统计 API、State 兜底与压缩 | - |
| YYYY-MM-DD | v0.1 | 初始化蓝图 | - |
