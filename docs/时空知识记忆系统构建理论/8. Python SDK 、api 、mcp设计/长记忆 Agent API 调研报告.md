# 长记忆 Agent API 调研报告

## 一、三大框架 API 对比总览

| 维度 | Letta (MemGPT) | MemOS | Zep | MOYAN Memory (现状) |
|------|---------------|-------|-----|--------------------|
| 定位 | Stateful Agent 平台 | Memory OS for LLMs | Context Engineering 平台 | 可检索记忆服务 |
| 记忆架构 | Core Memory + Archival Memory + Recall | MemCube（多知识库）+ 多模态 + Temporal Knowledge Graph | Memory 层 + Graph 层 (TKG) | 记忆层 + 图层（TKG） |
| Agent 生命周期 | ✅ 完整（Create/Update/Delete/Export） | ❌ 无 Agent 概念 | ❌ 无 Agent 概念 | ❌ 无 Agent 概念 |
| 会话管理 | ✅ Messages + Conversations | ✅ 按 user_id + mem_cube_id | ✅ Users + Sessions | ✅ session_id + user_tokens |
| 记忆类型 | Core (可编辑) + Archival (向量) | Text + Image + Tool + Persona | Facts + Entities + Messages | Episodic + Semantic |
| 时间推理 | ❌ 弱 | ❌ 弱 | ✅ 强（valid_at/invalid_at） | ✅ 有（timestamp + time_range） |
| 知识图谱 | ❌ 无 | ✅ 有（Neo4j/NebulaGraph） | ✅ 强（Temporal KG） | ✅ 强（TKG） |
| SDK | Python + TypeScript | Python | Python + TypeScript | Python（规划中） |

---

## 二、各框架 API 详解

### 2.1 Letta (MemGPT) - Stateful Agent 平台

**核心理念**：Agent 是一等公民，记忆是 Agent 的属性。

**API 结构**

- **`/v1/agents/`** – Agent CRUD
  - `POST   /v1/agents/`：创建 Agent
  - `GET    /v1/agents/`：列出 Agents
  - `GET    /v1/agents/{agent_id}`：获取 Agent
  - `PATCH  /v1/agents/{agent_id}`：更新 Agent
  - `DELETE /v1/agents/{agent_id}`：删除 Agent
  - `GET    /v1/agents/{agent_id}/export`：导出 Agent
  - `POST   /v1/agents/import`：导入 Agent

- **`/v1/agents/{agent_id}/messages/`** – 会话管理
  - `GET    .../messages`：列出消息
  - `POST   .../messages`：发送消息（触发 Agent 推理）
  - `POST   .../messages/stream`：流式响应
  - `POST   .../messages/async`：异步发送
  - `PATCH  .../reset-messages`：重置消息历史
  - `POST   .../compact`：压缩消息

- **`/v1/agents/{agent_id}/blocks/`** – Core Memory（可编辑记忆块）
  - `GET    .../blocks`：列出记忆块
  - `GET    .../blocks/{block_id}`：获取记忆块
  - `PATCH  .../blocks/{block_id}`：更新记忆块
  - `POST   .../blocks/attach`：附加记忆块
  - `POST   .../blocks/detach`：分离记忆块

- **`/v1/agents/{agent_id}/passages/`** – Archival Memory（向量存储）
  - `GET    .../passages`：列出 passages
  - `POST   .../passages`：创建 passage
  - `DELETE .../passages/{id}`：删除 passage
  - `POST   .../passages/search`：搜索 passages

- **`/v1/agents/{agent_id}/tools/`** – Tool 管理
  - `GET/POST/DELETE`：工具绑定与管理

- ` /v1/blocks/`：全局记忆块管理
- ` /v1/archives/`：全局 Archive 管理
- ` /v1/tools/`：全局工具管理
- ` /v1/templates/`：Agent 模板
- ` /v1/runs/`：运行记录
- ` /v1/steps/`：步骤追踪

**记忆模型**

Core Memory（在 context window 中，Agent 可直接读写）：

```json
{
  "block_id": "...",
  "label": "human",        # 或 "persona", "system" 等
  "value": "用户喜欢苹果，是一名工程师",
  "limit": 2000            # 字符限制
}
```

Archival Memory（向量存储，需要搜索召回）：

```json
{
  "passage_id": "...",
  "text": "2024年1月，用户提到他计划去日本旅行",
  "embedding": [...],
  "metadata": {...}
}
```

**关键特性**

- Agent State Checkpoint：每次推理后自动保存状态
- Memory Tools：Agent 自带 `core_memory_append`, `core_memory_replace`, `archival_memory_insert`, `archival_memory_search` 等工具
- Conversations：支持多轮对话管理

---

### 2.2 MemOS - Memory OS for LLMs

**核心理念**：操作系统级的记忆管理，MemCube 作为记忆隔离单元。

**API 结构**

- `POST /product/add`：添加记忆（需 `user_id`, `mem_cube_id`, `messages`, `async_mode`）
- `POST /product/search`：搜索记忆（需 `query`, `user_id`, `mem_cube_id`）
- `POST /product/delete`：删除记忆（v2.0 新增，需 `memory_id`, `user_id`, `mem_cube_id`）
- `POST /product/feedback`：记忆反馈（v2.0 新增，支持自然语言修正/补充记忆）
- `POST /product/chat`：带记忆对话（v2.0 新增，需 `query`, `user_id`, `mem_cube_id`, `stream`）

**知识库管理（v2.0 新增）**

- `POST /kb/add`：添加文档/URL
- `POST /kb/search`：知识库搜索

**记忆模型**

添加记忆示例：

```json
{
  "user_id": "8736b16e-...",
  "mem_cube_id": "b32d0977-...",
  "messages": [
    {"role": "user", "content": "I like strawberry"}
  ],
  "async_mode": "sync"  # sync / async
}
```

搜索响应示例：

```json
{
  "memories": [
    {
      "memory_id": "...",
      "content": "User likes strawberry",
      "score": 0.95,
      "source": "conversation",
      "timestamp": "2024-01-01T00:00:00Z"
    }
  ]
}
```

**关键特性**

- MemCube：可组合的记忆隔离单元，支持跨项目共享
- 多模态记忆：Text + Image + Tool traces
- 异步调度：Redis Streams + 毫秒级延迟
- 记忆反馈：自然语言修正/补充记忆

---

### 2.3 Zep - Context Engineering 平台

**核心理念**：Temporal Knowledge Graph，自动构建用户知识图谱。

**API 结构**

- **用户管理**
  - `POST   /api/v2/users`：创建用户
  - `GET    /api/v2/users/{userId}`：获取用户
  - `DELETE /api/v2/users/{userId}`：删除用户

- **会话管理**
  - `POST   /api/v2/sessions`：创建会话
  - `GET    /api/v2/sessions/{sessionId}`：获取会话
  - `DELETE /api/v2/sessions/{sessionId}`：删除会话

- **记忆操作（高级 API）**
  - `POST   /api/v2/sessions/{sessionId}/memory`：添加记忆（messages）
  - `GET    /api/v2/sessions/{sessionId}/memory`：获取记忆（含 context string）

- **图操作（低级 API）**
  - `POST   /api/v2/users/{userId}/graph/add`：添加数据到图（JSON/text）
  - `POST   /api/v2/users/{userId}/graph/search`：搜索图
  - `GET    /api/v2/users/{userId}/graph/nodes`：获取节点
  - `GET    /api/v2/users/{userId}/graph/edges`：获取边（facts）

- **Group（共享图谱）**
  - `POST   /api/v2/groups`：创建 Group
  - `POST   /api/v2/groups/{groupId}/graph/add`：添加到 Group 图

- **Facts 管理**
  - `GET    /api/v2/users/{userId}/facts`：获取用户 facts
  - `PUT    /api/v2/facts/{factId}/rate`：评分 fact

**记忆模型**

添加消息示例：

```json
{
  "messages": [
    {
      "role_type": "user",
      "role": "Emily",
      "content": "I just bought Adidas shoes"
    }
  ],
  "return_context": true  # 立即返回 context string
}
```

Memory Context 响应示例：

```json
{
  "context": "# User Memory\n\n## Facts\n- ...\n\n## Entities\n- ...",
  "facts": [...],
  "messages": [...]
}
```

**关键特性**

- Temporal Knowledge Graph：自动构建，带时间有效性
- Fact Invalidation：新信息会自动使旧 fact 失效
- Context String：自动组装的 prompt 注入内容
- Fact Rating：可评分过滤低质量 facts

---

## 三、MOYAN Memory 现状 vs 竞品差距分析

### 3.1 MOYAN 已有的优势

| 能力 | MOYAN 现状 | 评价 |
|------|-----------|------|
| 时空知识图谱 (TKG) | ✅ 完整 | 与 Zep 对标，优于 Letta/MemOS |
| 多路召回融合 | ✅ `/retrieval/dialog/v2` + `/dialog/v2` | 领先 |
| Graph 解释链 | ✅ `explain_event_evidence` | 独特优势 |
| 时间推理 | ✅ `time_slices`, `time_range` | 与 Zep 对标 |
| 实体-事件关联 | ✅ `entity_event_anchor` | 独特 |

### 3.2 MOYAN 缺失的关键能力

| 能力 | 竞品实现 | MOYAN 缺失 | 优先级 |
|------|---------|-----------|-------|
| Agent 生命周期管理 | Letta 完整 | ❌ 无 Agent 概念 | 🔴 高 |
| 可编辑记忆块 (Core Memory) | Letta Blocks | ❌ 只有写入，无直接编辑 | 🔴 高 |
| 记忆反馈/修正 | MemOS feedback API | ❌ 无 | 🟡 中 |
| 记忆精确删除 | MemOS/Zep 都有 | ⚠️ 有 `/delete` 但不够细粒度 | 🟡 中 |
| 多模态记忆 | MemOS (image/tool) | ⚠️ 有 modality 字段但实现有限 | 🟡 中 |
| Context String 自动组装 | Zep `memory.context` | ❌ 需要客户端自己拼 | 🟡 中 |
| Agent Tools (记忆操作) | Letta 内置 | ❌ 无 | 🟢 低 |
| 知识库管理 (KB) | MemOS MemCube | ⚠️ TKG 有 `source_id` 但无高层 API | 🟢 低 |

---

## 四、长记忆 Agent 开发所需 API 建议

```text
┌─────────────────────────────────────────────────────────┐
│                    Agent SDK 层（新增）                  │
│  - Agent CRUD / State / Checkpoint                      │
│  - Conversation Management                               │
│  - Memory Tools (供 Agent 调用)                         │
├─────────────────────────────────────────────────────────┤
│                    Memory 高层 API（增强）               │
│  - 记忆写入（现有 /ingest/dialog/v1）✅                 │
│  - 记忆检索（现有 /retrieval/dialog/v2）✅              │
│  - Context String 组装（新增）                          │
│  - 记忆反馈/修正（新增）                                 │
│  - 记忆精确删除（增强）                                  │
├─────────────────────────────────────────────────────────┤
│                    Memory 底层 API（现有）               │
│  - /write, /update, /delete ✅                           │
│  - /search ✅                                             │
│  - /graph/v0/*, /graph/v1/* ✅                           │
└─────────────────────────────────────────────────────────┘
```

### 4.2 建议新增的 API

#### 4.2.1 Agent 管理 API（参考 Letta）

- `POST   /agents`：创建 Agent
- `GET    /agents`：列出 Agents
- `GET    /agents/{agent_id}`：获取 Agent
- `PATCH  /agents/{agent_id}`：更新 Agent
- `DELETE /agents/{agent_id}`：删除 Agent

- `GET    /agents/{agent_id}/memory`：获取 Agent 记忆配置
- `PATCH  /agents/{agent_id}/memory`：更新记忆配置

- `POST   /agents/{agent_id}/messages`：发送消息（触发推理+记忆）
- `GET    /agents/{agent_id}/messages`：获取对话历史

#### 4.2.2 可编辑记忆块 API（参考 Letta Blocks）

- `POST   /memory/blocks`：创建记忆块
- `GET    /memory/blocks`：列出记忆块
- `GET    /memory/blocks/{block_id}`：获取记忆块
- `PATCH  /memory/blocks/{block_id}`：更新记忆块（直接编辑）
- `DELETE /memory/blocks/{block_id}`：删除记忆块

> **记忆块类型**：`persona`（Agent 人设）、`human`（用户画像）、`system`（系统知识）

#### 4.2.3 记忆反馈/修正 API（参考 MemOS）

```json
{
  "memory_id": "...",          # 或 event_id / entity_id
  "feedback_type": "correct",  # correct / supplement / invalidate
  "feedback_text": "用户说的是草莓，不是苹果",
  "user_tokens": ["u:1"]
}
```

#### 4.2.4 Context String API（参考 Zep）

请求示例：

```json
{
  "user_tokens": ["u:1"],
  "session_id": "...",
  "format": "llm_prompt",   # llm_prompt / json / markdown
  "include_facts": true,
  "include_entities": true,
  "include_timeline": false,
  "max_tokens": 2000
}
```

响应示例：

```json
{
  "context": "# User Memory\n\n## Facts\n- ...\n\n## Entities\n- ...",
  "token_count": 1234,
  "facts_count": 15,
  "entities_count": 8
}
```

### 4.3 现有 API 增强建议

| 现有 API | 增强建议 |
|----------|----------|
| `/retrieval/dialog/v2` | 增加 `return_context_string` 参数 |
| `/delete` | 支持按 `event_id`, `entity_id`, `fact_id` 精确删除 |
| `/ingest/dialog/v1` | 支持 `image_urls`, `tool_calls` 多模态字段 |
| `/graph/v0/upsert` | 暴露为公开 API（目前是内部） |

---

## 五、实现优先级建议

- **Phase 1：核心能力补齐（1-2 个月）**
  1. Context String API - 最高 ROI，立即可用
  2. 记忆精确删除增强 - 用户强需求
  3. 记忆反馈/修正 API - 差异化能力

- **Phase 2：Agent 能力（2-3 个月）**
  4. 可编辑记忆块（Blocks）- 对标 Letta
  5. Agent 基础 CRUD - 建立 Agent 概念
  6. Agent Memory Tools - 供 Agent 自主操作记忆

- **Phase 3：高级能力（3-6 个月）**
  7. 多模态记忆增强 - Image/Tool/Structured
  8. 知识库（KB）高层 API - 对标 MemOS MemCube
  9. Agent Templates - 模板化部署

---

## 六、参考资料

- Letta API Docs（https://docs.letta.com/api）
- MemOS GitHub（https://github.com/MemTensor/MemOS）
- Zep Docs（https://help.getzep.com/v2/concepts）
- MOYAN 开发者 API 说明文档（本地）
