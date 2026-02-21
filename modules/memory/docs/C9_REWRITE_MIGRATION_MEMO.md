# C9 重写迁移与产品能力施工文档

## 1. 文档定位

- 目的：作为 `c9` 基线后的“产品能力对照 + 算法施工说明”，用于重写时逐项回补。
- 基线提交：`c9aebe1b9222091d4224725b4e169e1f47755af1`
- 对照提交：`9559e5a3adb267b75235026cf47082e5e9717279`
- 提交范围：`833d4a40`、`06246568`、`c710073c`、`168b9935`、`9559e5a3`
- 作用域：`modules/memory`

## 2. c9 后新增产品能力（PM 视角）

### 2.1 P0 核心新增能力（对外可感知）

1. 事件解释入口（Explain）
- 新增接口：`POST /memory/explain`、`POST /memory/v1/explain`
- 能力：支持 `event_id` 或 `event_text`，返回事件及证据解释。
- 业务价值：把“只能按 ID 查”升级为“可用自然语言查事件并解释”。

2. 语义记忆短路径入口
- 新增接口：
  - `POST /memory/topic-timeline`
  - `POST /memory/time-since`
  - `POST /memory/relations`
  - `POST /memory/quotes`
  - `POST /memory/entity-profile`
- 与既有 `/memory/v1/*` 能力对齐，降低接入方调用复杂度。

3. 语义解析链路升级（Resolver）
- 新增策略：图检索优先（Graph-first）+ 语义候选回退（Semantic fallback）。
- 新增控制：`complex_search`，用于触发“图检索失败后回退”路径。
- 新增弹性：超时与熔断场景的结构化返回（便于上层兜底/重试）。

### 2.2 P1 能力增强（质量与稳定性）

4. 实体文本解析增强
- 从长文本提取候选实体名后再解析（可开关）。
- 增加代词保护（可开关），降低 `he/she/他们` 等误命中。

5. Topic 归一化与注册机制
- `normalize_topic_text`：统一中英文 topic 归一逻辑。
- `TopicRegistry`：在租户/域内做 topic 相似匹配复用，减少 topic 漂移。

6. 图谱查询支撑能力补齐
- 新增按 ID 批量查询：`list_events_by_ids`、`list_entities_by_ids`。
- 新增邻居扩展：`expand_neighbors`。
- 新增逻辑事件 ID 映射：`event_id_by_logical_id`。
- 新增 topic 概览/计数查询支撑。

### 2.3 P2 数据丰富化能力

7. 对话写入中的 mention 识别
- 新增从 turn 文本抽取 `mentions`，写入 `MENTIONS` 边。
- 将 mention 实体纳入事件 `entity_ids`，提升关系/画像能力上限。

8. 语义 API 上线开关
- 新增配置：`memory.api.semantic.enabled`（默认 `false`）。
- 价值：支持灰度、分租户上线、回滚安全。

## 3. 能力边界与接口对照

### 3.1 c9 已有能力（非新增）

- `GET /memory/v1/entities`
- `GET /memory/v1/topics`
- `POST /memory/v1/resolve-entity`
- `GET /memory/v1/state/properties`
- `POST /memory/v1/topic-timeline`
- `POST /memory/v1/entity-profile`
- `POST /memory/v1/quotes`
- `POST /memory/v1/relations`
- `POST /memory/v1/time-since`
- `/memory/state/*` 全套查询与待审核流

### 3.2 c9 后新增对外入口（新增）

- `POST /memory/explain`
- `POST /memory/v1/explain`
- `POST /memory/topic-timeline`
- `POST /memory/time-since`
- `POST /memory/relations`
- `POST /memory/quotes`
- `POST /memory/entity-profile`

## 4. 算法实现细则（施工版）

### 4.1 通用输入规范

1. 多租户隔离
- 所有查询必须带 `tenant_id`，且默认从请求头解析。

2. 用户与域隔离
- `user_tokens` 为空时，归一到 `["u:{tenant_id}"]`。
- `memory_domain` 为空时，归一为 `"dialog"`。

3. 优先级规则
- 显式 ID 永远优先于文本解析。
- 图检索命中优先于语义回退候选。

### 4.2 事件解析算法（resolve_event_id）

输入：
- `event_id`、`event_text`、`complex_search`、`topk`

步骤：
1. 若传 `event_id`，直接返回 `mode=provided`。
2. 若无 `event_text`，返回 `mode=missing`。
3. 若 `complex_search=true`：
- 先做熔断检查；若开路，返回 `circuit_breaker_open`。
- 调 `search_events_v1`（带超时控制）。
- 若命中候选，调用 `list_events_by_ids` 将 `logical_event_id` 统一映射为真实 `event_id`。
- 若未命中，调用 `semantic_event_candidates` 回退，再做一次 ID 映射。
4. 若 `complex_search=false`：
- 仅执行 `search_events_v1`，不走语义回退。

输出：
- `resolved_id`
- `resolution`：含 `mode`、`candidates`、`error`、`fallback_from` 等。

### 4.3 实体解析算法（resolve_entity_id）

输入：
- `entity_id`、`entity_text`、`complex_search`、`topk`

步骤：
1. 若传 `entity_id`，直接返回。
2. 若无 `entity_text`，返回 missing。
3. 若开启 `MEMORY_ENTITY_TEXT_EXTRACT_ENABLED`：
- 对长文本做候选名抽取（中英文规则）。
- 逐候选调用 `resolve_entities`，命中即返回 `entities_resolve_extracted`。
4. 若开启 `MEMORY_ENTITY_PRONOUN_GUARD` 且文本为代词，跳过直接实体解析。
5. 普通路径：`resolve_entities(name=entity_text)`，命中即返回 `entities_resolve`。
6. 若未命中且 `complex_search=false`，返回空候选。
7. 若 `complex_search=true`：
- 先做 `semantic_event_candidates` 得事件候选。
- `list_events_by_ids` 汇总 `entity_ids` 频次。
- `list_entities_by_ids` 回填实体名。
- 按“出现频次降序 + entity_id 升序”选 TopK。

输出：
- `resolved_id`
- `resolution`（含 `event_candidates`、`candidates`、`extracted_candidates`）。

### 4.4 Topic 归一化算法（normalize_topic_text）

输入：
- `topic_text`

步骤：
1. 空值直接返回空归一结果。
2. 若含非 ASCII：保留原字符，空白归一后转 `/` 路径。
3. 若 ASCII：仅保留字母数字和 ` /-_.`，统一小写后转路径。
4. 通过 `[\s/._-]+` 分词，去重保序，最多保留 8 个 token。
5. 产出：
- `topic_id=topic_path`
- `topic_path`
- `tags`、`keywords`（同源 token）

实现要求：
- 使用 LRU 缓存（`maxsize=1024`）降低重复归一成本。

### 4.5 Topic Registry 匹配算法

输入：
- `(tenant_id, memory_domain, topic_text)`

步骤：
1. 先调用 `normalize_topic_text` 得 query tags。
2. 在同 scope 的注册桶内做 Jaccard 相似度比较：
- `score = |A∩B| / |A∪B|`
3. 选择最高分 entry，且分数必须 `>= min_similarity`（默认 0.7）。
4. 命中则返回已注册 `topic_id/topic_path`；否则返回空。

### 4.6 Explain 接口施工算法

接口：
- `POST /memory/explain`、`POST /memory/v1/explain`

流程：
1. 开关校验：`memory.api.semantic.enabled=true`。
2. 解析租户与用户上下文。
3. 调 `resolve_event_id` 解析目标事件。
4. 未解析到事件则返回 `event_not_resolved`。
5. 命中后调 `graph_svc.explain_event_evidence(event_id)`。
6. 根据请求参数截断证据：
- `max_evidence`
- `include_knowledge`
7. 输出 `event_id + event + evidences + utterances + knowledge + resolution_meta`。

### 4.7 Topic Timeline 接口施工算法

接口：
- `POST /memory/topic-timeline`、`POST /memory/v1/topic-timeline`

核心分支：
1. 优先用显式 `topic_id/topic_path`。
2. 仅给 `topic_text/topic` 时：
- 先归一化 topic
- 再尝试 registry 命中
3. 未给 topic 但给 `event_text/event_id` 时：
- 先解析事件，再从事件提取 topic 反查时间线
4. `complex_search=true` 时允许语义候选回退。

输出：
- `topic/topic_id/topic_path`
- `timeline[]`
- `total`
- `resolution`（可选）

### 4.8 Time Since 接口施工算法

接口：
- `POST /memory/time-since`、`POST /memory/v1/time-since`

流程：
1. 支持 topic、entity、topic+entity 联合约束。
2. topic 路径同 4.7；entity 路径同 4.3。
3. 获取候选事件集合后：
- 若 topic+entity 同时存在，取交集（AND 语义）。
4. 选最近事件时间，与当前 UTC 计算 `days_ago`。

输出：
- `days_ago`
- `last_event`
- `mentions_count`
- `resolved_entity/resolved_topic`

### 4.9 Relations / Quotes / Entity Profile 算法

1. `relations`
- 先解析主实体。
- 可选解析对端实体，补充 `first_meeting`。
- 调 `expand_neighbors` 获取多跳邻居。

2. `quotes`
- 支持实体视角、topic 视角、混合视角。
- 对事件集逐个 `explain_event_evidence` 提取原话，按时间排序截断。

3. `entity-profile`
- 解析实体 -> 拉 `entity_detail`、`entity_facts`、近期事件。
- 可选拼接关系与原话。
- 返回统一画像结构（命中/未命中都给稳定 schema）。

### 4.10 Mention 抽取施工算法（写入链路）

输入：
- turn 文本、speaker、role

步骤：
1. 可选从 `"Name: utterance"` 结构抽 speaker 与 clean text。
2. `MENTION_ENTITY_ENABLED=true` 时做 mention 抽取：
- 英文：大写专名词模式
- 中文：常见姓氏 + 1~2 字姓名模式
- 过滤停用词、过滤 speaker 自指
3. 为 mention 生成稳定实体 ID（与租户/域/user_tokens 绑定）。
4. 写入 `UtteranceEvidence -[MENTIONS]-> Entity` 边。
5. 将 mention 实体并入事件 `entity_ids`。

## 5. 重写时的兼容性红线

1. 路由唯一性
- 同一 method + path 必须只有一个 handler，禁止重复注册。

2. 开关语义
- 语义开关仅控制语义执行，不应影响无关接口在 `/api/list` 的可见性。

3. scope 覆盖
- 必须保持 `/memory/v1/`、`/memory/state/` 前缀级覆盖，避免漏配。

4. 服务签名兼容
- `GraphService` 新增参数必须是可选参数。
- 对旧 stub/store 需有兼容适配，避免单测/集成断裂。

## 6. 回补实施顺序与验收

1. Phase A（P0）
- Explain 接口 + Resolver 事件链路 + `/memory/*` 短路径
- 验收：`test_semantic_api_endpoints.py`、`test_semantic_resolver.py`

2. Phase B（P1）
- 实体解析增强 + TopicNormalizer + TopicRegistry + 图谱支撑查询
- 验收：`test_topic_normalizer.py`、图检索相关单测

3. Phase C（P2）
- mention 抽取与写入链路
- 验收：session write / dialog graph 相关单测

4. Phase D（全量）
- `python -m pytest modules/memory/tests -q --disable-warnings`
- 要求：无重复路由、scope 覆盖完整、全测通过。
