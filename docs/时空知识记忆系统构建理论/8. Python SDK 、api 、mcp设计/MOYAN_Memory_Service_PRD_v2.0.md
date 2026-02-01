# 📋 MOYAN 语义 API v2.0 产品需求文档（PRD）

## 文档信息
- **版本**: v2.0
- **日期**: 2026-01-30
- **目标**: 修复 v1.0 的产品可用性问题，建立完整的用户发现 → 查询 → 深度探索链路
- **背景**: 基于 v1.0 实际接入与 Product Review 反馈，解决"用户不知道 ID"、"缺少发现入口"、"关系语义不清"等阻碍产品交付的核心问题。

## 修订记录
- 2026-01-31：补齐分页协议（cursor/next_cursor）、歧义触发规则、time-since AND 语义、topic_status 阈值固化、relation_source 字段、State API 完整结构与边界用例验收；并将 Phase 3 State 能力纳入语义 API 的产品链路（EntityProfile/State Query 的一致性要求）。

---

## 🎯 核心问题定义

### v1.0 的三大致命缺陷

| 问题 | 影响 | 优先级 |
|------|------|--------|
| **用户不知道 ID** | quotes/relations 等 API 需要 UUID，用户无法使用 | P0 |
| **缺少发现入口** | 用户不知道有哪些人物/话题，只能"猜" | P0 |
| **关系语义不清** | relations 返回"strength=3"，但不知道是什么关系 | P0 |

### 设计原则

1. **Name-First**：优先支持名字/话题名，ID 作为高级选项
2. **Discovery-Driven**：提供列表 API，让用户"发现"而非"猜测"
3. **Self-Explanatory**：返回体必须包含语义解释（relation_type / topic_status 等）
4. **Progressive Disclosure**：支持浅查询 + 深度查询（via 参数控制）

---

## ✅ 统一产品约定（跨 API，一次约束全局）

### 0) Name-First 的硬约束（避免“工程师自嗨”）
- **任何需要引用 Entity/Topic 的 API** 必须支持：
  - `entity`（名字）与 `entity_id` 二选一（优先推荐 `entity`）
  - `topic_path` / `topic_id` / `topic` / `keywords` 至少一种（优先级见下）
- **不得要求用户提前知道 UUID** 才能调用核心功能；ID 只能作为高级/性能优化路径。

### 1) Discovery-Driven 的硬约束（必须有“起手式”）
- v2.0 必须提供：
  - `GET /memory/v1/entities`：我有哪些人/地点/组织
  - `GET /memory/v1/topics`：我有哪些话题
- 语义 API 的 README/示例必须从“发现入口”开始，而不是从“填 UUID”开始。

### 2) 解析回显（Resolved Echo）规则（避免“你解析错人/错话题”）
- 任何做了名字解析/话题归一化的 API，返回体必须包含：
  - `resolved_entity?`：`{id,name,type?,confidence?}`
  - `resolved_topic?`：`{topic_path,topic_id?,confidence?,source?}`
- 当解析存在歧义时（多个候选），应返回 `candidates[]`（或 debug trace）以便客户端提示用户确认。

### 3) 关系语义规则（解决“strength=3 是什么关系”）
- v2.0 默认关系类型为：`relation_type="co_occurs_with"`
- `strength` 的默认定义（必须写入文档且返回体可解释）：
  - **= time_range 内**，两实体共同出现的 **distinct Event 数**
- 返回体必须同时提供：
  - `relation_type`
  - `relation_semantics`（人类可读，示例：“在 3 个事件中共同出现”）
- 注意：`co_occurs_with` ≠ 现实世界关系（朋友/亲属）；API 文档必须明确避免误用。

### 4) Progressive Disclosure 规则（浅查/深查一套参数）
- 所有“可能很重”的信息（quotes/entities/states/evidence_details）必须可按参数开启：
  - `with_quotes/include_quotes`（默认 false）
  - `with_entities`（默认 false）
  - `include_states`（默认 false）
- 默认返回轻量结构（可用于 UI 列表/Agent 轻推理），深度探索时显式打开开关。

### 5) 分页与统计字段规则（产品可用性，不是优化）
- 列表型返回（entities/topics/timeline/quotes/relations）必须提供：
  - `total`（可选：估算值，但要标注）
  - `has_more` 或 `next_cursor`
- 否则客户端无法做“查看更多/分页/滚动加载”，也无法做“覆盖率/健康度”统计。

### 6) 时间字段规则（避免口径混乱）
- 所有时间戳统一使用 ISO 8601（UTC）字符串。
- Topic/Event 的“时间”字段统一命名：
  - `when`（用于 Timeline/Quote 展示）
  - `first_mentioned` / `last_mentioned`（用于 entity/topic 统计）

---

## 📊 API 设计总览（v2.0）

### 新增 API（发现入口）

| API | 用途 | 优先级 |
|-----|------|--------|
| `GET /memory/v1/entities` | 人物/实体列表 | P0 |
| `GET /memory/v1/topics` | 话题列表 | P0 |
| `POST /memory/v1/resolve-entity` | 名字解析（可选） | P1 |

### 修改 API（兼容性升级）

| API | 变更 | 优先级 |
|-----|------|--------|
| `POST /memory/v1/quotes` | 支持 `entity` 名字参数 | P0 |
| `POST /memory/v1/relations` | 增加 `relation_type` 字段 | P0 |
| `POST /memory/v1/entity-profile` | 增加 `include_quotes` 参数 | P1 |
| `POST /memory/v1/topic-timeline` | 增加 `with_quotes`/`with_entities` | P1 |
| `POST /memory/v1/time-since` | 话题/人物的最近提及时间与间隔 | P1 |

---

## 🔍 详细设计：发现入口 API

### 1. GET /memory/v1/entities - 人物/实体列表

**用户场景**：
> "我的记忆里有哪些人？"

**产品定位（入口 API）**：
- 这是 v2.0 的“起手式”，用于解决“用户不知道有哪些实体”的根问题。
- 典型用法：
  - UI 列表：最近提及的人/地点/组织
  - 输入联想：用户输入名字时的候选提示
  - 解析辅助：为 `/quotes` `/relations` `/entity-profile` 提供可视化候选

**请求参数**：
```typescript
interface EntitiesRequest {
  user_tokens: string[];           // 必填：用户隔离
  type?: "PERSON" | "PLACE" | "ORG";  // 可选：实体类型过滤
  query?: string;                   // 可选：模糊搜索
  mentioned_since?: string;         // 可选：最近提及时间过滤
  limit?: number;                   // 默认 20，最大 100
  cursor?: string;                  // 可选：分页游标（上一页返回 next_cursor）
}
```

**请求示例**：
```json
GET /memory/v1/entities?user_tokens=u:alice&type=PERSON&limit=10
```

**分页示例**：
```json
// Page 1
GET /memory/v1/entities?user_tokens=u:alice&type=PERSON&limit=10
→ {"entities":[...],"has_more":true,"next_cursor":"c:abc123"}

// Page 2
GET /memory/v1/entities?user_tokens=u:alice&type=PERSON&limit=10&cursor=c:abc123
→ {"entities":[...],"has_more":false}
```

**返回结构**：
```typescript
interface EntitiesResponse {
  entities: Entity[];
  total: number;     // 总数（用于分页）
  has_more: boolean;
  next_cursor?: string;  // 若 has_more=true 必返
}

interface Entity {
  id: string;                    // entity_id（供高级用户使用）
  name: string;                  // ✅ 主要展示名称
  type: "PERSON" | "PLACE" | "ORG";
  aliases?: string[];            // 别名列表
  first_mentioned: string;       // ISO 时间戳
  last_mentioned: string;
  mention_count: number;         // 提及次数
  relation_count?: number;       // 关系数量（可选）
}
```

**产品补充（排序与可解释性）**：
- 默认排序建议：`last_mentioned desc`（更符合“最近互动的人”直觉）
- 可选排序：`mention_count desc`（“最常提到的人”）
- `aliases` 用于解决“名字变化/昵称/拼写差异”，减少解析歧义。

**返回示例**：
```json
{
  "entities": [
    {
      "id": "02d71392-9b81-59f9-89f1-9902b650c410",
      "name": "Melanie",
      "type": "PERSON",
      "aliases": ["Mel"],
      "first_mentioned": "2023-05-08T14:13:00Z",
      "last_mentioned": "2023-08-25T13:59:00Z",
      "mention_count": 12,
      "relation_count": 1
    }
  ],
  "total": 2,
  "has_more": false
}
```

---

### 2. GET /memory/v1/topics - 话题列表

**用户场景**：
> "我的记忆里有哪些话题？"

**产品定位（入口 API）**：
- 用于解决“用户不知道有哪些话题/topic_path”的根问题。
- 典型流程：Topics 列表 → 点击某个 topic_path → `/topic-timeline` 深度探索。

**请求参数**：
```typescript
interface TopicsRequest {
  user_tokens: string[];
  query?: string;            // 可选：模糊搜索
  parent_path?: string;      // 可选：只返回子话题（如 "hobby" → ["hobby/art", "hobby/music"]）
  min_events?: number;       // 可选：最小事件数过滤
  limit?: number;
  cursor?: string;           // 可选：分页游标（上一页返回 next_cursor）
}
```

**请求示例**：
```json
GET /memory/v1/topics?user_tokens=u:alice&parent_path=hobby&limit=10
```

**分页示例**：
```json
// Page 1
GET /memory/v1/topics?user_tokens=u:alice&parent_path=hobby&limit=10
→ {"topics":[...],"has_more":true,"next_cursor":"c:topic_001","status_thresholds":{"ongoing_days":14,"paused_days":90}}

// Page 2
GET /memory/v1/topics?user_tokens=u:alice&parent_path=hobby&limit=10&cursor=c:topic_001
→ {"topics":[...],"has_more":false}
```

**返回结构**：
```typescript
interface TopicsResponse {
  topics: Topic[];
  total: number;
  has_more: boolean;
  next_cursor?: string;  // 若 has_more=true 必返
  status_thresholds?: { ongoing_days: number; paused_days: number }; // 可选：便于前端解释 status
}

interface Topic {
  topic_path: string;        // ✅ 主要展示路径
  display_name?: string;     // 可选：友好展示名（如 "艺术/绘画"）
  event_count: number;       // 事件数量
  first_mentioned: string;
  last_mentioned: string;
  status: "ongoing" | "paused" | "done";  // ✅ 话题状态
}
```

**产品补充（topic_status 的定义必须写清楚）**：
- v2.0 允许采用启发式状态（避免“看不懂 status”）：
  - `ongoing`：最近一次提及距今 <= 14 天（阈值可配置）
  - `paused`：14 < 距今 <= 90 天
  - `done`：显式“完成/结束”信号（如事件标签/规则判定）或产品侧手动标记
- **MVP 固化默认值**：`ongoing_days=14`、`paused_days=90`（先写死，减少环境差异导致的“产品不一致”）。
- 可选：Topics Response 返回 `status_thresholds`，便于前端解释“多久算 paused”。
- 备注：如果短期无法可靠产出 `done`，可以先只返回 `ongoing/paused`，但字段语义必须稳定。

**返回示例**：
```json
{
  "topics": [
    {
      "topic_path": "hobby/art",
      "display_name": "艺术/绘画",
      "event_count": 5,
      "first_mentioned": "2023-05-25T13:16:00Z",
      "last_mentioned": "2023-08-25T13:49:00Z",
      "status": "ongoing"
    }
  ],
  "total": 3,
  "has_more": false
}
```

---

### 3. POST /memory/v1/resolve-entity - 名字解析（可选）

**用户场景**：
> “我说的 Melanie 是哪一个 Melanie？” / “小明和阿明是同一个人吗？”

**产品定位（歧义消解组件）**：
- v2.0 主张“能隐式解析就隐式解析”（用户直接用名字调用 quotes/relations/profile）。
- 但在以下场景，客户端需要显式解析能力：
  - 输入框联想：用户输入“Mel…”需要候选列表
  - 同名实体：避免 API 默默选错人
  - 需要展示“解析置信度/候选项”给用户确认

**请求参数**：
```typescript
interface ResolveEntityRequest {
  user_tokens: string[];
  name: string;                       // 用户输入的名字/昵称/别名
  type?: "PERSON" | "PLACE" | "ORG";  // 可选：缩小范围
  limit?: number;                     // 默认 5
}
```

**返回结构**：
```typescript
interface ResolveEntityResponse {
  found: boolean;
  resolved_entity?: {
    id: string;
    name: string;
    type?: "PERSON" | "PLACE" | "ORG";
    confidence: number;               // 0-1
    match_source?: "exact" | "alias" | "fuzzy";
  };
  candidates?: Array<{
    id: string;
    name: string;
    type?: "PERSON" | "PLACE" | "ORG";
    confidence: number;
    match_source?: "exact" | "alias" | "fuzzy";
  }>;
}
```

**产品补充（与其他 API 的关系）**：
- `/quotes`、`/relations`、`/entity-profile` 在内部可以调用同一套解析逻辑；
  - 但它们必须把 `resolved_entity` 回显（Resolved Echo），避免“黑盒解析”。

**歧义触发规则（必须写死，便于 PM/QA 验收）**：
- `candidates[]` 必须按 `confidence desc` 排序。
- 返回 `candidates[]` 的条件（满足任一即触发）：
  - `top1.confidence < 0.7`
  - `top1.confidence - top2.confidence < 0.2`（且存在 top2）
  - 存在多个 `match_source="exact"` 或多个 `match_source="alias"`
- 未触发歧义时：
  - 可以只返回 `resolved_entity`（不返回 candidates）以简化客户端逻辑。

---

## 🔧 详细设计：修改现有 API

### 4. POST /memory/v1/quotes - 原话引用（支持名字）

**用户场景**：
> "Melanie 原话怎么说的？"

**v1.0 问题**：
- ❌ 只能用 entity_id（用户不知道）

**v2.0 修复**：
- ✅ 支持 `entity` 名字参数
- ✅ 返回 `resolved_entity` 确认解析结果

**产品定位（证据入口）**：
- 用于回答“原话怎么说的”，是可解释性（Evidence Chain）的 UI/Agent 入口。
- 典型链路：
  - `/topic-timeline(with_quotes=true)` → 点击某个事件 → 展开 quotes
  - `/entity-profile(include_quotes=true)` → 查看某人原话（可按 topic/time 过滤）

**请求参数**：
```typescript
interface QuotesRequest {
  // ✅ entity_id 和 entity 二选一
  entity_id?: string;        // 高级用户：直接指定 ID
  entity?: string;           // 普通用户：输入名字
  
  // 可选过滤
  topic_path?: string;       // 可选：只返回某话题的原话
  time_range?: {
    start?: string;
    end?: string;
  };
  
  user_tokens: string[];
  limit?: number;            // 默认 10
}
```

**请求示例（v2.0）**：
```json
POST /memory/v1/quotes
{
  "entity": "Melanie",       // ✅ 名字优先
  "topic_path": "hobby/art", // 可选：过滤话题
  "user_tokens": ["u:alice"],
  "limit": 5
}
```

**返回结构**：
```typescript
interface QuotesResponse {
  // ✅ 新增：确认解析结果
  resolved_entity?: {
    id: string;
    name: string;
    confidence: number;      // 0-1，名字匹配置信度
  };
  
  quotes: Quote[];
  total: number;
}

interface Quote {
  utterance_id: string;
  text: string;              // 原话文本
  when: string;              // ISO 时间戳
  speaker_id: string;
  speaker_name?: string;     // ✅ 新增：方便展示
  topic_path?: string;       // ✅ 新增：方便过滤
  event_id?: string;         // ✅ 新增：方便跳转
}
```

**产品补充（歧义处理与可展示性）**：
- 当仅提供 `entity` 且存在多个候选（同名/别名）：
  - 必须返回 `resolved_entity`（top1）
  - 建议返回 `candidates[]`（或在 debug trace 中返回候选列表），方便客户端提示用户确认
- Quote 必须带 `speaker_name/topic_path/event_id`，否则客户端很难“解释为什么召回/是谁说的/属于哪个话题”。

**返回示例**：
```json
{
  "resolved_entity": {
    "id": "02d71392-9b81-59f9-89f1-9902b650c410",
    "name": "Melanie",
    "confidence": 1.0
  },
  "quotes": [
    {
      "utterance_id": "46ee8232-a96c-5a50-845b-0eda4752eba2",
      "text": "I ran a charity race for mental health last Saturday...",
      "when": "2023-05-25T13:14:00Z",
      "speaker_id": "02d71392-9b81-59f9-89f1-9902b650c410",
      "speaker_name": "Melanie",
      "topic_path": "health/mental",
      "event_id": "evt_123"
    }
  ],
  "total": 12
}
```

---

### 5. POST /memory/v1/relations - 关系召回（明确语义）

**用户场景**：
> "Caroline 和谁关系最密切？这是什么关系？"

**v1.0 问题**：
- ❌ 返回 "strength=3"，不知道是什么关系
- ❌ 用户误以为是"朋友关系"，实际是"事件共现"

**v2.0 修复**：
- ✅ 增加 `relation_type` 字段
- ✅ 增加 `relation_semantics` 解释
- ✅ 支持未来扩展多种关系类型

**产品定位（从“人”出发的关联探索）**：
- 用于回答“这个人和谁一起出现过/经常和谁被提到”，是社交网络/关系图谱的轻量入口。
- v2.0 的默认关系为 `co_occurs_with`：从记忆事件共现推断“关联强度”，而不是宣称真实世界的人际关系。

**请求参数**：
```typescript
interface RelationsRequest {
  // ✅ entity_id 和 entity 二选一
  entity_id?: string;
  entity?: string;
  
  // 可选过滤
  relation_type?: "co_occurs_with" | "family" | "friend";  // 未来扩展
  time_range?: {
    start?: string;
    end?: string;
  };
  
  user_tokens: string[];
  limit?: number;
}
```

**返回结构**：
```typescript
interface RelationsResponse {
  resolved_entity?: {
    id: string;
    name: string;
  };
  
  relations: Relation[];
  total: number;
}

interface Relation {
  entity_id: string;
  name: string;
  
  // ✅ 核心新增：关系类型
  relation_type: "co_occurs_with" | "family" | "friend";
  relation_source: "inferred" | "user_declared" | "external";  // ✅ 新增：关系来源
  relation_semantics: string;  // 人类可读解释
  
  strength: number;            // 关系强度（默认=共现事件数，可>10）
  first_mentioned: string;
  last_mentioned: string;
  evidence_event_ids: string[];  // 证据事件
}
```

**产品补充（口径一致与避免误读）**：
- v2.0 默认 `relation_type="co_occurs_with"` 时：
  - `strength = 共同出现的 distinct Event 数`
  - `relation_semantics = "在 {strength} 个事件中共同出现"`
  - `relation_source = "inferred"`（从事件共现统计推断）
- 若未来引入 `family/friend` 等显式关系类型：
  - 必须说明其来源（用户显式声明/系统推断/外部数据），并提供 evidence 链。

**返回示例**：
```json
{
  "resolved_entity": {
    "id": "b905a13d-451b-5ac3-8877-c3c6f05d89b9",
    "name": "Caroline"
  },
  "relations": [
    {
      "entity_id": "02d71392-9b81-59f9-89f1-9902b650c410",
      "name": "Melanie",
      "relation_type": "co_occurs_with",
      "relation_source": "inferred",
      "relation_semantics": "在 3 个事件中共同出现",  // ✅ 明确语义
      "strength": 3,
      "first_mentioned": "2023-07-03T13:41:00Z",
      "last_mentioned": "2023-08-17T14:06:00Z",
      "evidence_event_ids": ["3bc0...", "f3bb...", "d6cb..."]
    }
  ],
  "total": 1
}
```

---

### 6. POST /memory/v1/entity-profile - 人物画像（深度查询）

**用户场景**：
> "给我 Melanie 的完整画像，包括原话"

**v1.0 问题**：
- ❌ 不包含 quotes，需要再调用一次 API

**v2.0 修复**：
- ✅ 增加 `include_quotes` 参数
- ✅ 一次返回完整画像

**产品定位（旗舰“1 次调用”）**：
- EntityProfile 是 v2.0 主入口之一：开发者不需要懂 TKG，就能拿到“这个人是谁/最近发生了什么/有哪些关系/有哪些证据”。
- 默认返回应尽量轻（facts+relations+recent_events），深度信息按开关开启（quotes/states）。

**请求参数**：
```typescript
interface EntityProfileRequest {
  entity_id?: string;
  entity?: string;           // ✅ 支持名字
  
  // ✅ 深度查询控制
  include_quotes?: boolean;  // 默认 false
  include_relations?: boolean;  // 默认 true
  include_events?: boolean;  // 默认 true
  include_states?: boolean;  // 默认 false
  
  user_tokens: string[];
  facts_limit?: number;
  relations_limit?: number;
  events_limit?: number;
  quotes_limit?: number;     // ✅ 新增
}
```

**返回结构**：
```typescript
interface EntityProfileResponse {
  found: boolean;
  resolved_entity?: {
    id: string;
    name: string;
  };
  
  entity: Entity;
  facts: Fact[];
  relations: Relation[];
  recent_events: Event[];
  quotes?: Quote[];          // ✅ 新增（可选）
  states?: State[];          // ✅ 新增（可选）
}
```

**产品补充（一致性与 State 的默认语义）**：
- 一致性硬约束：Profile 内 `relations[]` 的字段/语义必须与 `/relations` 对齐（relation_type/semantics/strength），避免“同一个概念两套口径”导致不可信。
- `include_states=true` 的默认语义：
  - 默认只返回“当前状态”（valid_to 为空 / CURRENT 指针）
  - 历史变化只在显式接口（如 `/memory/state/changes`）或显式参数（如 `states_mode=history`）中返回

**返回示例**：
```json
{
  "found": true,
  "resolved_entity": {
    "id": "02d71392-9b81-59f9-89f1-9902b650c410",
    "name": "Melanie"
  },
  "entity": {
    "name": "Melanie",
    "type": "PERSON"
  },
  "facts": [...],
  "relations": [...],
  "recent_events": [...],
  "quotes": [
    {
      "text": "I ran a charity race...",
      "when": "2023-05-25T13:14:00Z"
    }
  ]
}
```

---

### 7. POST /memory/v1/topic-timeline - 话题时间线（深度查询）

**用户场景**：
> "艺术话题的时间线，包括原话和涉及人物"

**v1.0 问题**：
- ❌ 只返回事件摘要，无法追溯原话/人物

**v2.0 修复**：
- ✅ 增加 `with_quotes`/`with_entities` 参数
- ✅ 支持 `keywords-only` 查询（fallback retrieval）

**产品定位（话题连续性 / “后来怎么样了”）**：
- TopicTimeline 是 v2.0 的“时间线连续性”核心接口：把分散的对话记忆组织成可读的演进链。
- 关键价值：避免纯语义 RAG 的随机性，通过 topic_path/tags 等结构化字段做硬过滤，提升可控性与可解释性。

**请求参数**：
```typescript
interface TopicTimelineRequest {
  // 话题过滤（优先级：topic_path > topic_id > keywords）
  topic_path?: string;
  topic_id?: string;
  keywords?: string[];       // ✅ 支持纯 keywords 查询
  
  // ✅ 深度查询控制
  with_quotes?: boolean;     // 默认 false
  with_entities?: boolean;   // 默认 false
  
  // 时间/用户过滤
  time_range?: { start?: string; end?: string; };
  user_tokens: string[];
  limit?: number;
}
```

**返回结构**：
```typescript
interface TopicTimelineResponse {
  topic_path?: string;
  topic_id?: string;
  status: "ongoing" | "paused" | "done";
  
  timeline: TimelineEvent[];
  total: number;
}

interface TimelineEvent {
  event_id: string;
  when: string;
  summary: string;
  confidence: number;
  evidence_count: number;
  
  // ✅ 深度查询字段（可选）
  quotes?: Quote[];          // 若 with_quotes=true
  entities?: Entity[];       // 若 with_entities=true
}
```

**产品补充（话题定位的优先级必须写死）**：
- 话题定位优先级（强约束）：
  1) `topic_path`（最强，硬过滤）
  2) `topic_id`（次强，兼容旧数据）
  3) `keywords[]`（硬过滤但粒度更粗）
  4) fallback retrieval（最后兜底；必须在返回体中标注 source，避免“你怎么找出来的”不可解释）
- 深度字段遵循 Progressive Disclosure：
  - 默认只返回 timeline 轻量列表
  - `with_quotes=true` 才返回原话（证据）
  - `with_entities=true` 才返回涉及的人/物

**返回示例**：
```json
{
  "topic_path": "hobby/art",
  "status": "ongoing",
  "timeline": [
    {
      "event_id": "evt_123",
      "when": "2023-07-15T13:56:00Z",
      "summary": "Melanie and her kids painted together last weekend.",
      "confidence": 0.86,
      "evidence_count": 2,
      "quotes": [
        {
          "text": "We painted a lake sunrise together...",
          "speaker_name": "Melanie"
        }
      ],
      "entities": [
        {"name": "Melanie", "id": "..."}
      ]
    }
  ],
  "total": 5
}
```

---

### 8. POST /memory/v1/time-since - 最近提及时间（轻量）

**用户场景**：
> “我多久没提到日本旅行了？” / “Melanie 最近一次出现是什么时候？”

**产品定位（提醒/提示词组件）**：
- 这是一个轻量“新鲜度”接口，用于：
  - Agent 的 Prompt 决策：是否需要追问、是否需要提醒
  - 产品侧：提醒触发（例如“你已经 14 天没提到健身了”）
- 设计目标：返回“最后一次出现的时间 + 简短摘要”，而不是返回整条时间线。

**请求参数**：
```typescript
interface TimeSinceRequest {
  // Name-First：至少提供 topic 或 entity
  topic?: string;
  topic_id?: string;
  topic_path?: string;
  entity?: string;
  entity_id?: string;

  user_tokens: string[];
  time_range?: { start?: string; end?: string };
  limit?: number; // 默认 50（用于内部候选事件查找），不建议前端暴露
}
```

**输入语义（必须写死）**：
- 至少提供一类过滤条件：
  - `entity/entity_id`（实体维度）或 `topic_path/topic_id/topic`（话题维度）
- 当同时提供 entity + topic 时：
  - 语义为 **AND（交集）**：只在“该实体涉及且命中该话题”的事件中找最后一次
- 话题定位优先级（与 TopicTimeline 对齐）：
  1) `topic_path`
  2) `topic_id`
  3) `topic`（走 TopicNormalizer）

**返回结构**：
```typescript
interface TimeSinceResponse {
  resolved_entity?: { id: string; name: string; confidence?: number };
  resolved_topic?: { topic_path?: string; topic_id?: string; confidence?: number; source?: string };

  last_mentioned?: string;  // ISO 时间戳（UTC）
  days_ago?: number;        // 浮点天数，便于 UI 展示
  summary?: string;         // 最后一条相关事件的摘要（可为空）
}
```

**产品补充（准确性边界）**：
- 当 topic 归一化落入 `_uncategorized/*` 时，应：
  - 要么改走 keywords/retrieval fallback 并在 `resolved_topic.source` 标记
  - 要么返回 `resolved_topic` 为空并提示“话题未能稳定归类”
- 当没有任何匹配事件时，返回空字段（不要抛 500）。

---

## 🧠 Phase 3：State 能力在 v2.0 中的产品封装（新增）

> 目的：避免把 v1.0 的“用户不知道 ID”问题复制到 State API 上；同时明确“关闭的状态是否会被召回”。

### 1) State 能力提供什么产品价值
- **时效性推理**：用户信息会变（喜欢苹果→喜欢草莓），State 链提供可查询的“变化历史”。
- **可控与可解释**：每次状态变化都能回溯到证据（event/utterance），并能清晰区分“当前/历史”。

### 2) State 的“可用性缺口”（v2.0 必须补齐）
- Name-First：支持 `subject`（名字）替代 `subject_id`，至少支持 `"user"|"me"|实体名字`。
- Discovery：提供 `GET /memory/v1/state/properties`，返回可用 `property` 列表及含义。

### 3) 查询语义（必须写清楚，避免 PM/QA 误解）
- `current`：只返回当前状态（valid_to 为空 / CURRENT 指针）
- `at_time`：按时间点回放历史状态（允许返回已关闭状态）
- `changes/what-changed`：返回变化序列（包含 valid_from/valid_to，用于展示“什么时候开始/结束”）
- **语义 API 不应绕过关闭状态**：
  - Profile 默认只返回 current
  - 历史只能在显式接口/显式参数里返回

### 4) 推荐的对外接口形态（示例）
```typescript
interface StateQueryBase {
  subject?: string;      // Name-First
  subject_id?: string;   // Advanced
  property: string;      // 来自 /state/properties
}
```

### 5) State API 设计（v2.0 产品面）

#### 5.1 GET /memory/v1/state/properties - 可用状态属性列表（发现入口）

**用户场景**：
> “系统支持查哪些状态？mood / job_status / relationship_status 有哪些取值？”

**请求参数**：
```typescript
interface StatePropertiesRequest {
  user_tokens: string[];     // 与其他语义 API 一致：用户隔离
  limit?: number;            // 默认 50
}
```

**返回结构**：
```typescript
interface StatePropertiesResponse {
  vocab_version?: string;
  properties: Array<{
    name: string;                 // e.g. "mood"
    description: string;          // 人类可读说明
    value_type: "enum" | "string" | "number" | "boolean";
    allowed_values?: string[];    // 当 value_type=enum
    allow_raw_value?: boolean;    // 当 enum 时允许 _other + raw_value
  }>;
}
```

**返回示例**：
```json
{
  "vocab_version": "v1",
  "properties": [
    {
      "name": "mood",
      "description": "情绪状态（可追踪变化）",
      "value_type": "enum",
      "allowed_values": ["happy", "sad", "angry", "neutral", "anxious", "_other"],
      "allow_raw_value": true
    },
    {
      "name": "job_status",
      "description": "工作状态",
      "value_type": "enum",
      "allowed_values": ["employed", "unemployed", "job_seeking", "retired", "_other"],
      "allow_raw_value": true
    }
  ]
}
```

#### 5.2 POST /memory/v1/state/current - 当前状态（Name-First）

**用户场景**：
> “我现在的情绪是什么？” / “Melanie 当前的工作状态是什么？”

**请求参数**：
```typescript
interface StateCurrentRequest extends StateQueryBase {
  user_tokens: string[];     // 与其他语义 API 一致：用户隔离
}
```

**返回结构**：
```typescript
interface StateCurrentResponse {
  resolved_subject?: { id: string; name: string; confidence?: number };
  item: {
    subject_id: string;
    property: string;
    value: string;
    raw_value?: string;
    valid_from: string;
    valid_to?: string | null;
    confidence?: number;
    source_event_id?: string;
    source_turn_ids?: string[];
    is_current: boolean; // 必须为 true
  };
}
```

#### 5.3 POST /memory/v1/state/at-time - 时间点回放（历史状态）

**用户场景**：
> “我在 2026-01-15 的心情是什么？” / “Melanie 上周提到换工作之前，她的 job_status 是什么？”

**请求参数**：
```typescript
interface StateAtTimeRequest extends StateQueryBase {
  user_tokens: string[];
  at_iso: string; // 时间点（ISO 8601, UTC）
}
```

**返回结构**：
```typescript
interface StateAtTimeResponse {
  found: boolean;
  resolved_subject?: { id: string; name: string; confidence?: number };
  item?: {
    subject_id: string;
    property: string;
    value: string;
    raw_value?: string;
    valid_from: string;
    valid_to?: string | null;
    confidence?: number;
    source_event_id?: string;
    is_current: boolean;
  };
}
```

**产品补充（与 current 的区别必须清楚）**：
- `current` 只回答“此刻”的状态（不会返回已关闭状态）
- `at-time` 用于“回放历史”（允许返回已关闭状态）

#### 5.4 POST /memory/v1/state/what-changed - 变化摘要（可用于“最近变化了什么”）

**用户场景**：
> “我这周的情绪变化有哪些？” / “relationship_status 最近一次是什么时候变的？”

**请求参数**：
```typescript
interface StateWhatChangedRequest extends StateQueryBase {
  user_tokens: string[];
  start_iso?: string;
  end_iso?: string;
  limit?: number;
  order?: "asc" | "desc";
}
```

**返回结构**：
```typescript
interface StateWhatChangedResponse {
  resolved_subject?: { id: string; name: string; confidence?: number };
  items: Array<{
    subject_id: string;
    property: string;
    value: string;
    raw_value?: string;
    valid_from: string;
    valid_to?: string | null;
    confidence?: number;
    source_event_id?: string;
    is_current: boolean;
  }>;
}
```

---

## 🔗 完整用户场景示例

### 场景 1：从"探索"到"深度查询"

```mermaid
graph TD
    A[用户打开记忆系统] --> B[GET /entities]
    B --> C[看到 Melanie]
    C --> D[POST /entity-profile<br>entity=Melanie<br>include_quotes=true]
    D --> E[展示：事实+关系+原话]
    E --> F[点击关系 Caroline]
    F --> G[POST /relations<br>entity=Caroline]
```

**API 调用链**：
```json
// Step 1: 发现人物
GET /memory/v1/entities?user_tokens=u:alice
→ [{"name": "Melanie"}, {"name": "Caroline"}]

// Step 2: 查看 Melanie 画像
POST /memory/v1/entity-profile
{"entity": "Melanie", "include_quotes": true}
→ {"facts": [...], "quotes": [...], "relations": [...]}

// Step 3: 查看 Caroline 关系
POST /memory/v1/relations
{"entity": "Caroline"}
→ {"relations": [{"name": "Melanie", "relation_type": "co_occurs_with"}]}
```

---

### 场景 2：从"话题"到"原话"

```mermaid
graph TD
    A[用户搜索 painting] --> B[GET /topics?query=painting]
    B --> C[看到 hobby/art]
    C --> D[POST /topic-timeline<br>topic_path=hobby/art<br>with_quotes=true]
    D --> E[展示：时间线+原话]
```

**API 调用链**：
```json
// Step 1: 发现话题
GET /memory/v1/topics?query=painting
→ [{"topic_path": "hobby/art", "event_count": 5}]

// Step 2: 深度查询时间线
POST /memory/v1/topic-timeline
{"topic_path": "hobby/art", "with_quotes": true, "with_entities": true}
→ {"timeline": [{"summary": "...", "quotes": [...], "entities": [...]}]}
```

---

## 🧪 产品验收用例（端到端 QA）

> 目标：让 PM/QA 能用一组固定数据，验证“发现 → 查询 → 深度探索 → 可解释/可控”的闭环；并能快速发现“用户不知道 ID / 关系语义不清 / 深度字段缺失”等回归问题。

### A. 发现入口
- `GET /memory/v1/entities`
  - 期望：返回 `total/has_more`；每个 entity 有 `name/type/aliases/first_mentioned/last_mentioned/mention_count`
- `GET /memory/v1/topics`
  - 期望：返回 `topic_path/event_count/first_mentioned/last_mentioned/status`

### B. 解析与歧义消解
- `POST /memory/v1/resolve-entity`（输入同名/昵称）
  - 期望：返回 `resolved_entity` + `candidates[]`（或至少有 confidence，便于 UI 提示）

### C. 语义查询（浅查）
- `POST /memory/v1/topic-timeline`（topic_path 精准）
  - 期望：`status/timeline/total`；timeline 按时间有序
- `POST /memory/v1/relations`（entity 名字）
  - 期望：返回 `relation_type/relation_semantics/strength`；且 `strength` 口径与 semantics 一致
- `POST /memory/v1/time-since`（topic/entity）
  - 期望：返回 `last_mentioned/days_ago/summary`

### D. 深度探索（证据/人物/状态）
- `POST /memory/v1/topic-timeline` + `with_quotes=true` + `with_entities=true`
  - 期望：每个 timeline event 可返回 `quotes[]/entities[]`（若开关开启）
- `POST /memory/v1/quotes`（entity + topic_path/time_range）
  - 期望：返回 `resolved_entity`；quote item 包含 `speaker_name/topic_path/event_id/when`
- `POST /memory/v1/entity-profile`（include_quotes/include_states）
  - 期望：Profile 内 relations 结构与 `/relations` 对齐；states 默认只返回 current（历史走 state 接口）

### E. State（时效性推理）
- `GET /memory/v1/state/properties`
  - 期望：能发现可用 property（mood/job_status/relationship_status 等）与取值范围
- `POST /memory/v1/state/current` / `POST /memory/v1/state/at-time` / `POST /memory/v1/state/what-changed`
  - 期望：current 不返回已关闭状态；at-time 能回放历史；what-changed 返回变化序列（包含 valid_from/valid_to）

### F. 边界情况验收（消除特殊情况）
- **空结果**：
  - 新用户调用 `GET /memory/v1/entities` 返回 `total=0, entities=[]`
  - 新用户调用 `GET /memory/v1/topics` 返回 `total=0, topics=[]`
- **同名歧义**：
  - `POST /memory/v1/quotes {"entity":"小明"}` 若存在 2 个 “小明”，必须返回 `candidates[]`（并满足歧义触发规则）
- **话题未归类**：
  - `POST /memory/v1/topic-timeline {"topic":"随便聊聊"}` 若归一化落入 `_uncategorized/*`：
    - 要么返回 `resolved_topic` 标记 fallback source
    - 要么明确返回“未能稳定归类”（不可默默给出随机 timeline）

---

## ⚖️ 兼容性与迁移策略

### 向后兼容

| API | v1.0 行为 | v2.0 兼容性 |
|-----|----------|-----------|
| quotes | 只支持 entity_id | ✅ 继续支持，新增 entity 参数 |
| relations | 返回无 relation_type | ✅ 新增字段，老客户端忽略即可 |
| entity-profile | 无 include_quotes | ✅ 默认 false，不影响老客户端 |

### 迁移建议

```json
// v1.0 代码（继续可用）
POST /memory/v1/quotes
{"entity_id": "02d71392-...", "user_tokens": [...]}

// v2.0 推荐写法
POST /memory/v1/quotes
{"entity": "Melanie", "user_tokens": [...]}
```

---

## 📝 实施优先级

| 任务 | 优先级 | 工时 | 依赖 | 验收标准 |
|------|--------|------|------|----------|
| **GET /entities** | P0 | 1天 | 无 | 返回人物列表，支持分页 |
| **GET /topics** | P0 | 1天 | 无 | 返回话题列表，带状态 |
| **POST /resolve-entity** | P1 | 0.5天 | 无 | 返回候选列表 + confidence |
| **quotes 支持 entity** | P0 | 0.5天 | 名字解析逻辑 | 名字匹配成功率 ≥ 95% |
| **relations 增加 type** | P0 | 0.5天 | 无 | 返回 relation_semantics |
| **entity-profile 深度** | P1 | 0.5天 | quotes 修复 | include_quotes 可用 |
| **topic-timeline 深度** | P1 | 1天 | quotes 修复 | with_quotes 可用 |
| **time-since** | P1 | 0.5天 | topics/resolve | 返回 last_mentioned + days_ago |
| **state（Name-First + properties discovery）** | P1 | 1天 | resolve/entities | 无需提前知道 subject_id；property 可发现 |
| **文档更新** | P0 | 1天 | 全部 | API 文档完整 |

**总工时**: 约 6-7 天

---

## ✅ 验收标准

### 功能验收

- [ ] 用户可以"不知道 ID"的情况下使用所有 API
- [ ] 用户可以"发现"人物/话题（via 列表 API）
- [ ] 用户可以理解"关系语义"（relation_type）
- [ ] 用户可以"一次查询"获取完整画像（include_quotes）
- [ ] 用户可以使用 time-since 构建提醒/新鲜度策略（topic/entity 均可）
- [ ] State 查询具备产品可用性：支持 Name-First，且可发现可用 properties

### 性能验收

- [ ] entities/topics 列表查询 < 500ms
- [ ] 名字解析成功率 ≥ 95%
- [ ] 深度查询（with_quotes）< 2s

### 文档验收

- [ ] 所有 API 有请求/响应示例
- [ ] 所有字段有语义解释
- [ ] 所有场景有用户故事

---

## 🎯 总结

**核心改进**：
1. ✅ **Name-First**：所有 API 优先支持名字，ID 作为高级选项
2. ✅ **Discovery-Driven**：新增 entities/topics 列表，让用户"发现"
3. ✅ **Self-Explanatory**：relation_type / topic_status 等语义字段
4. ✅ **Progressive Disclosure**：via 参数控制深度（include_quotes / with_entities）

**预期效果**：
- 用户可以"零学习成本"使用 API
- 产品 Demo 时不再需要"提前准备 ID"
- 开发者文档更友好
