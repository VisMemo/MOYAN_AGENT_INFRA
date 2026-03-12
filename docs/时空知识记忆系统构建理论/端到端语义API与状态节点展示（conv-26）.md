# 端到端语义 API 与状态节点展示（Conv‑26）

> 目标读者：产品经理 / 业务负责人
>
> 这份文档基于 **已真实写入的 conv‑26 图谱**，展示“语义 API 的召回方式 + 返回结构 + 业务解读”。
>
> 数据来源：
> - 语义 API（topic‑timeline / relations / quotes / entity‑profile / time‑since）：`tenant_id = locomo_bench_phase5`
> - 状态链（state）：`tenant_id = locomo_bench`（同一对话集，但仅该租户有完整 State）
> - 用户隔离：`user_tokens = ["locomo_user_conv-26"]`
>
---

## 0) 测试与环境（已通过）

- 测试命令：`pytest modules/memory/tests -q`
- 结果：`475 passed, 5 skipped in 28.33s`
- 服务地址：`http://127.0.0.1:8000`
- 请求方式：`curl + X-Tenant-ID`

---

## 1) 数据语义概览（conv‑26 在讲什么）

**人物**：Caroline、Melanie（核心两人）

**主题/话题**：
- `hobby/art`（绘画、艺术展、玻璃窗）
- `relationship/family`（家庭、露营、生日）
- `work/career`（职业与规划）

**典型原话（来自 quotes API，真实对话）**：
- “Yep, Caroline. Taking care of ourselves is vital. I'm off to go swimming with the kids.”（Melanie）
- “Yeah, I painted that lake sunrise last year! It's special to me.”（Melanie）

这些原话与结构化事件共同支撑“可解释的时间线与关系网络”。

---

## 2) 端到端链路（真实召回流程）

```mermaid
graph TD
    A[对话写入 conv-26] --> B[抽取：Event/Entity/Knowledge/State]
    B --> C[归一化：topic_path/tags/keywords]
    C --> D[入图：TKG Neo4j + Qdrant]
    D --> E[语义 API]
    E --> F[产品输出：时间线/画像/关系/原话/状态]
```

---

## 3) 召回方式设计总览（名字/时间/主题）

| 召回方式 | API | 设计意图 | 实际示例 |
| --- | --- | --- | --- |
| 主题时间线 | `/memory/v1/topic-timeline` | 硬过滤话题 → 时间排序 | topic_path + time_range |
| 名字解析 | `/memory/v1/relations` / `/memory/v1/entity-profile` | 不需要 entity_id，只需名字 | entity="Caroline" |
| 时间范围 | `/memory/v1/relations` / `/memory/v1/topic-timeline` | 聚焦某一时间窗口 | time_range.start/end |
| 原话引用 | `/memory/v1/quotes` | 直接返回对话原文 | entity="Melanie" |
| 新鲜度 | `/memory/v1/time-since` | 话题/人物最后一次出现 | topic_path / entity |
| 状态链 | `/memory/state/*` | 状态随时间变化可追踪 | valid_from / valid_to |

---

## 4) 场景卡：主题时间线（topic‑timeline）

**业务问题**：
> “和艺术/绘画相关的事情，按时间线怎么演化？”

**请求体（真实）**
```json
POST /memory/v1/topic-timeline
{
  "topic_path": "hobby/art",
  "user_tokens": ["locomo_user_conv-26"],
  "limit": 3
}
```

**返回体（真实，已裁剪）**
```json
{
  "topic_path": "hobby/art",
  "status": "paused",
  "timeline": [
    {"when":"2023-05-25T13:16:00+00:00","summary":"Melanie is starting to realize that self-care is really important."},
    {"when":"2023-07-15T13:56:00+00:00","summary":"Melanie and her kids painted together last weekend."},
    {"when":"2023-07-17T14:42:00+00:00","summary":"Caroline is having an LGBTQ art show with her paintings next month."}
  ]
}
```

**产品解读**：
- 系统基于 **topic_path** 做硬过滤，避免语义污染
- 返回的是“可讲故事的时间线”，能直接作为产品输出

---

## 5) 场景卡：家庭话题时间线（topic‑timeline + 时间范围）

**业务问题**：
> “家庭相关的话题最近发生了什么？”

**请求体（真实）**
```json
POST /memory/v1/topic-timeline
{
  "topic_path": "relationship/family",
  "user_tokens": ["locomo_user_conv-26"],
  "time_range": {"start": "2023-05-25T13:20:00Z"},
  "limit": 3
}
```

**返回体（真实，已裁剪）**
```json
{
  "timeline": [
    {"when":"2023-05-25T13:20:00+00:00","summary":"Melanie and her family are thinking about going camping next month."},
    {"when":"2023-07-06T20:28:00+00:00","summary":"Caroline had a picnic last week with her friends and family."},
    {"when":"2023-08-14T14:24:00+00:00","summary":"Melanie's daughter's birthday celebration at a concert"}
  ]
}
```

**产品解读**：
- 时间范围让“话题时间线”更像一个**时间窗口内的故事回放**

---

## 6) 场景卡：人物关系（relations）

**业务问题**：
> “Caroline 和谁关系最密切？（按时间窗口）”

**请求体（真实）**
```json
POST /memory/v1/relations
{
  "entity": "Caroline",
  "user_tokens": ["locomo_user_conv-26"],
  "time_range": {"start":"2023-07-01T00:00:00Z","end":"2023-08-31T23:59:59Z"},
  "limit": 5
}
```

**返回体（真实，已裁剪）**
```json
{
  "relations": [
    {
      "name": "Melanie",
      "strength": 3,
      "first_mentioned": "2023-07-03T13:41:00+00:00",
      "last_mentioned": "2023-08-17T14:06:00+00:00",
      "evidence_event_ids": ["3bc0...","f3bb...","d6cb..."]
    }
  ]
}
```

**产品解读**：
- **名字解析**（无需 entity_id）
- **时间过滤**（限定关系有效区间）
- 关系强度来自“共现事件”，可解释来源

**关系结构示意**
```mermaid
graph LR
  Caroline -- CO_OCCURS_WITH --> Melanie
```

---

## 7) 场景卡：原话引用（quotes）

**业务问题**：
> “Melanie 的原话是什么？”

**请求体（真实）**
```json
POST /memory/v1/quotes
{
  "entity": "Melanie",
  "user_tokens": ["locomo_user_conv-26"],
  "limit": 2
}
```

**返回体（真实，已裁剪）**
```json
{
  "entity_id": "02d71392-9b81-59f9-89f1-9902b650c410",
  "quotes": [
    {
      "text": "Yep, Caroline. Taking care of ourselves is vital. I'm off to go swimming with the kids. Talk to you soon!",
      "when": "2023-05-08T14:13:00+00:00",
      "event_id": "13b1af2f-6018-5621-b7c0-870f44b57b4e"
    },
    {
      "text": "Yeah, I painted that lake sunrise last year! It's special to me.",
      "when": "2023-05-08T14:09:00+00:00",
      "event_id": "9e4b1026-c140-57fb-bbca-b76f7df0d443"
    }
  ]
}
```

**产品解读**：
- 这是“可解释性核心能力”，直接回到**用户原话证据**

---

## 8) 场景卡：人物画像（entity‑profile）

**业务问题**：
> “给我 Melanie 的人物画像”

**请求体（真实）**
```json
POST /memory/v1/entity-profile
{
  "entity": "Melanie",
  "user_tokens": ["locomo_user_conv-26"],
  "facts_limit": 2,
  "relations_limit": 2,
  "events_limit": 2
}
```

**返回体（真实，已裁剪）**
```json
{
  "entity": {"name":"Melanie"},
  "facts": [
    {"summary":"Melanie started playing the clarinet when she was young."},
    {"summary":"Melanie's family is super important to her."}
  ],
  "relations": [{"name":"Caroline","weight":3.0}],
  "recent_events": [
    {"summary":"Melanie painted a lake sunrise last year."},
    {"summary":"Melanie is going swimming with her kids."}
  ]
}
```

**产品解读**：
- 输出可直接用于**用户画像卡片**展示（事实+关系+近况）

---

## 9) 场景卡：新鲜度/时间间隔（time‑since）

**业务问题**：
> “我多久没提到 art 话题了？” / “Melanie 最近一次出现是什么时候？”

**请求体（真实）**
```json
POST /memory/v1/time-since
{
  "topic_path": "hobby/art",
  "user_tokens": ["locomo_user_conv-26"]
}
```

**返回体（真实，已裁剪）**
```json
{
  "topic_path": "hobby/art",
  "last_mentioned": "2023-08-25T13:49:00+00:00",
  "days_ago": 889.76,
  "summary": "Caroline made a stained glass window."
}
```

**产品解读**：
- 适合做“提醒/沉默期触发”类策略

---

## 10) 场景卡：状态变化链（State）

> 说明：该状态链来自 `locomo_bench` 租户（conv‑26 同源数据）。

### 10.1 当前状态（current）
```json
POST /memory/state/current
{
  "subject_id":"f17ac011-db16-539d-9081-dfe7a619768c",
  "property":"mood"
}
```
**返回（裁剪）**
```json
{"value":"_other","raw_value":"so much joy","valid_from":"2023-08-25T13:59:00+00:00","valid_to":null}
```

### 10.2 时间点状态（at_time）
```json
POST /memory/state/at_time
{
  "subject_id":"f17ac011-db16-539d-9081-dfe7a619768c",
  "property":"mood",
  "t_iso":"2023-08-25T13:57:30Z"
}
```
**返回（裁剪）**
```json
{"raw_value":"so happy","valid_from":"2023-08-25T13:57:00+00:00","valid_to":"2023-08-25T13:58:59.999000+00:00"}
```

### 10.3 状态变化链（changes）
**返回（裁剪）**
```json
[
  {"raw_value":"calming","valid_from":"2023-08-25T13:39:00+00:00","valid_to":"2023-08-25T13:56:59.999000+00:00"},
  {"raw_value":"so happy","valid_from":"2023-08-25T13:57:00+00:00","valid_to":"2023-08-25T13:58:59.999000+00:00"},
  {"raw_value":"so much joy","valid_from":"2023-08-25T13:59:00+00:00","valid_to":null}
]
```

### ✅ 关闭/更新标记解释
- `valid_to != null` ⇒ 该状态已关闭
- `valid_to == null` ⇒ 当前状态（不会被关闭状态覆盖）

### ✅ 会不会绕过关闭状态？
- `current` 只返回 **未关闭**状态
- `at_time / changes` **不会绕过关闭状态**，会返回历史链条

**状态链示意**
```mermaid
stateDiagram-v2
  [*] --> calming
  calming --> happy
  happy --> joy
  joy --> [*]
```

---

## 11) Pending 状态（低置信度兜底）

**业务问题**：
> “低置信度状态如何处理？”

**请求体（真实）**
```json
POST /memory/state/pending/list
{
  "status":"pending",
  "limit": 5
}
```

**返回（真实）**
```json
{
  "property":"job_status",
  "raw_value":"swamped with the kids & work",
  "pending_reason":"low_confidence"
}
```

**产品解读**：
- 低置信度不会污染主状态链，而是进入 PendingState，便于人工确认

---

## 12) 结论（面向产品）

1) **话题时间线**已可直接支撑“时间线回放”产品能力
2) **人物关系/画像**具备可解释输出（关系强度 + 证据事件）
3) **原话引用**让记忆具备“可追溯证据链”
4) **状态链**具备关闭/更新标记，不会被历史状态污染
5) **PendingState** 机制体现“可控记忆”设计哲学

---

## 13) 下一步建议（演示强化）
- 为每个场景附上 UI 卡片样式（时间线卡 / 画像卡 / 关系图）
- 将这份文档衍生成对外 Demo 页面素材
