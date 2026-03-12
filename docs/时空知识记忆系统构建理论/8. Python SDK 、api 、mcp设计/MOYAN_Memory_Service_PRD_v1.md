# MOYAN 时空记忆服务 (MaaS) 产品需求文档 v1.0

| 文档状态 | 负责人 | 最后更新 | 版本 |
| :--- | :--- | :--- | :--- |
| **正式发布** | Linus Torvalds (模拟) | 2026-01-28 | v1.0 |

---

## 1. 执行摘要 (Executive Summary)

### 1.1 产品定位：Memory-as-a-Service (MaaS)
MOYAN 是面向 AI 应用开发者的 **时空记忆数据库**。
我们不仅存储数据，更对记忆进行“时空索引、版本控制与自动推理”。我们类比于 **Postgres + Git**，而非操作系统。

> **核心原则：**
> *   **做数据库，不做应用服务器**：我们只负责记忆的存取与推理，不管理 Agent 生命周期、不执行 Tool、不托管 Session。
> *   **产品化场景优先**：API 设计以“开发者要解决的问题”（如：时间线查询、溯源）为导向，而非暴露底层图谱节点。

### 1.2 核心价值主张
*   **结构化时间线 (Topic Timeline)**：自动将碎片化对话整理为连贯的主题发展史。
*   **可解释性 (Explainability)**：每条结论都能追溯到原始对话证据（Evidence Chain）。
*   **时空感知 (Spatio-Temporal)**：原生支持时间前向推理与空间关联，而非简单的语义相似度。

---

## 2. 功能范围 (Scope)

### ✅ Phase 1 核心能力 (In Scope)
本阶段专注于交付“即插即用”的 HTTP API，覆盖 90% 的记忆查询需求。

| 模块 | 功能点 | 描述 |
| :--- | :--- | :--- |
| **写入 (Ingest)** | `/ingest/dialog/v1` | 会话流式写入、自动抽取、自动建图。 |
| **溯源 (Why)** | `/memory/v1/explain` | 给定结论，返回完整的证据链与置信度。 |
| **时间线 (Timeline)** | `/memory/v1/topic-timeline` | 查询指定主题（Topic）随时间的演变过程。 |
| **关系 (Relations)** | `/memory/v1/relations` | 查询实体间的关系（含强度、首次相遇时间）。 |
| **画像 (Profile)** | `/memory/v1/entity-profile` | 聚合实体的属性、关系与近期动态。 |
| **原话 (Quotes)** | `/memory/v1/quotes` | 检索用户或特定角色的原始表述。 |
| **间隔 (Time-Since)** | `/memory/v1/time-since` | 查询某事发生距今的时间间隔。 |

### ❌ 不做 (Out of Scope)
以下功能明确排除在产品边界之外。如有需求，请由上层业务系统实现。

*   **Agent 管理**：不提供 `/agents` CRUD 接口。MOYAN 不知道 Agent 的存在，只认 `user_tokens`。
*   **Session 托管**：不存储完整对话历史用于 Context Window 填充（这是 Chat 系统的职责）。
*   **Prompt 模板**：不管理 Prompt Engineering。
*   **Tool 执行**：不负责调用外部工具。

---

## 3. 详细 API 设计 (Phase 1)

**公共约定：**
*   **鉴权**：所有接口必须包含 `Authorization` 头或 `user_tokens` 字段。
*   **隔离**：严格的数据隔离，基于 `tenant_id` + `user_id`。

### 3.1 记忆溯源 (Explain)
> **场景**：Agent 输出了一个结论，用户问“你为什么这么说？”

*   **Endpoint**: `POST /memory/v1/explain`
*   **Request**:
    ```json
    {
      "claim": "用户喜欢吃草莓",
      "user_tokens": ["u:123"],
      "depth": 1
    }
    ```
*   **Response**:
    ```json
    {
      "is_supported": true,
      "confidence": 0.95,
      "evidence": [
        {
          "type": "quote",
          "content": "下次给我买点草莓吧",
          "timestamp": "2024-01-20T10:00:00Z",
          "source_event_id": "evt_123"
        }
      ]
    }
    ```

### 3.2 主题时间线 (Topic Timeline)
> **场景**：生成“与用户关于[日本旅行]的往来历史摘要”。

*   **Endpoint**: `POST /memory/v1/topic-timeline`
*   **Request**:
    ```json
    {
      "topic": "日本旅行", // 将自动归一化为 topic_path: travel/japan
      "user_tokens": ["u:123"],
      "time_range": {"start": "2024-01-01"}
    }
    ```
*   **Response**:
    ```json
    {
      "topic_path": "travel/japan",
      "status": "ongoing",
      "timeline": [
        {
          "date": "2024-01-15",
          "summary": "首次提到想去日本看樱花",
          "event_ids": ["evt_001"]
        },
        {
          "date": "2024-02-10",
          "summary": "确认了行程表",
          "event_ids": ["evt_009"]
        }
      ]
    }
    ```

### 3.3 实体关系 (Relations)
> **场景**：查询“小明和小红是什么关系？”

*   **Endpoint**: `POST /memory/v1/relations`
*   **Request**:
    ```json
    {
      "subject": "小明",
      "object": "小红", // 可选，若空则返回所有关系
      "user_tokens": ["u:123"]
    }
    ```
*   **Response**:
    ```json
    {
      "relations": [
        {
          "type": "同事",
          "strength": 0.8,
          "first_met": "2023-11-01",
          "evidence_cnt": 5
        }
      ]
    }
    ```

### 3.4 实体画像 (Entity Profile)
> **场景**：侧边栏展示当前聊到的实体的背景信息。

*   **Endpoint**: `POST /memory/v1/entity-profile`
*   **Request**:
    ```json
    {
      "entity": "Elon Musk",
      "user_tokens": ["u:123"]
    }
    ```
*   **Response**:
    ```json
    {
      "name": "Elon Musk",
      "facts": ["SpaceX CEO", "Tesla CEO"],
      "recent_mentions": [
        {"date": "2024-03-01", "summary": "发布了星舰新计划"}
      ]
    }
    ```

---

## 4. 实施路线图 (Roadmap)

### Phase 0: 标准化 (已完成)
*   [x] 确立 `topic_path` 归一化词表 (`modules/memory/vocab/*.yaml`)。
*   [x] 确立 `tags` 受控词表。
*   [x] **验收标准**：所有入库 Event 必须经过归一化管线，`_uncategorized` 比例 < 30%。

### Phase 1: 产品化 API (当前阶段)
*   [ ] 封装并发布上述 6 个 HTTP API。
*   [ ] 实现 SDK (`omem`) 对应方法。
*   [ ] **验收标准**：通过 E2E 测试，延时 P99 < 500ms。

### Phase 2: 状态与演变 (下个阶段)
*   [ ] 实现 `State` 节点的事务性更新 (`TRANSITIONS_TO`)。
*   [ ] 发布 `/memory/v2/what-changed` 接口。
*   [ ] **验收标准**：并发更新下状态链不中断、无分叉。

---

## 5. 附录：核心概念映射

为了让开发者易于理解，我们对内部 TKG 概念进行了产品化映射：

| 用户看到的 (API 参数) | 系统内部的 (TKG Schema) | 说明 |
| :--- | :--- | :--- |
| **Topic** | `Event.topic_path` | 归一化后的主题路径 (e.g., `travel/japan`) |
| **Memory** | `Event` + `Knowledge` | 记忆的基本单元 |
| **Quote** | `UtteranceEvidence` | 原始对话片段 |
| **Relation** | `CO_OCCURS` / `SemanticEdge` | 实体间的关联边 |
| **Timeline** | `TimeSlice` 序列 | 按时间排序的事件集合 |
