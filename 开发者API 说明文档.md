# MOYAN Memory Developer API Reference

> **Base URL**: `http://<host>:8000`  
> **Protocol**: HTTP/1.1 REST  
> **Content-Type**: `application/json`

本文档为 MOYAN Memory 模块的 HTTP 接口参考手册。

---

## 1. 认证与通用头 (Authentication & Headers)

所有接口均需要以下 Header：

| Header Key | Required | Description | Example |
| :--- | :--- | :--- | :--- |
| **X-Tenant-ID** | **YES** | 租户 ID（**硬隔离边界**）。开发模式下必填；生产模式下建议设为 `default` 或实际租户名。 | `moyan_dev` |
| **Content-Type** | **YES** | 固定值。 | `application/json` |
| **X-API-Token** | No* | 生产环境鉴权 Token（若开启 `auth.enabled` 则必填）。 | `sk-123456` |

---

## 2. 核心接口 (Core Endpoints)

### 2.1 搜索 / 检索 (Search)

执行混合检索（向量 + 关键词 + 图扩展 + 时效性重排）。

*   **Endpoint**: `/search`
*   **Method**: `POST`

#### Request Body Schema

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **query** | `string` | **Yes** | 自然语言查询语句。 |
| **topk** | `integer` | No | 返回结果数量。默认 `10`。 |
| **expand_graph** | `boolean` | No | 是否开启图邻域扩展。默认 `true`。 |
| **filters** | `Object` | No | 过滤条件对象（见下表）。 |

**filters 对象详情**:

| Filter Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **tenant_id** | `string` | **Yes** | 必须与 Header 中的 Tenant ID 一致。 |
| **user_id** | `List[str]` | No | 用户身份 Token 列表（支持多重身份）。例如 `["u:1001", "p:bot"]`。 |
| **user_match** | `string` | No | 用户匹配模式。`"any"` (命中其一) 或 `"all"` (命中全部)。默认 `"any"`。 |
| **memory_domain**| `string` | No | 业务域隔离。如 `"dialog"`, `"coding"`。 |
| **run_id** | `string` | No | 会话/任务 ID 隔离。 |
| **modality** | `List[str]` | No | 模态过滤。如 `["text"]`。 |
| **time_range** | `Object` | No | 时间范围。`{"gte": 1700000000, "lte": 1700000100}` (Unix Timestamp)。 |

#### Request Example

```bash
curl -X POST "http://localhost:8000/search" \
     -H "Content-Type: application/json" \
     -H "X-Tenant-ID: moyan_dev" \
     -d '{
           "query": "用户喜欢吃什么水果？",
           "topk": 5,
           "expand_graph": true,
           "filters": {
             "tenant_id": "moyan_dev",
             "user_id": ["u:user_123"],
             "user_match": "all",
             "memory_domain": "dialog"
           }
         }'
```

#### Response Example

```json
{
  "hits": [
    {
      "id": "mem_uuid_1",
      "score": 0.85,
      "payload": {
        "contents": ["用户说他最爱吃苹果。"],
        "metadata": { ... }
      },
      "vector": null
    }
  ],
  "neighbors": { ... }, // 图扩展结果
  "trace": { ... }      // 调试信息
}
```

---

### 2.2 写入 / 记忆存储 (Write)

批量写入记忆条目。系统会自动处理 ID 生成和 Upsert 逻辑。

*   **Endpoint**: `/write`
*   **Method**: `POST`

#### Request Body Schema

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **entries** | `List[Object]` | **Yes** | 记忆条目列表（见下方 `MemoryEntry` 定义）。 |
| **links** | `List[Object]` | No | 显式构建的边列表（用于手动关联）。 |
| **upsert** | `boolean` | No | 是否执行覆盖更新。默认 `true`。 |
| **return_id_map**| `boolean` | No | 是否返回 `逻辑ID -> 真实UUID` 的映射表。默认 `false`。 |

**MemoryEntry 对象详情 (在 entries 列表中)**:

| Entry Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **id** | `string` | No | 唯一 ID。不传由系统生成 UUID。支持临时 ID（需配合 `return_id_map`）。 |
| **kind** | `string` | **Yes** | 记忆类型。`"episodic"` (事件) 或 `"semantic"` (语义)。 |
| **modality** | `string` | **Yes** | 模态。`"text"`, `"image"`, `"audio"`. |
| **contents** | `List[str]` | **Yes** | 内容列表。`contents[0]` 为主内容。 |
| **metadata** | `Object` | **Yes** | 元数据（见下表）。 |

**metadata 对象详情**:

| Metadata Key | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **tenant_id** | `string` | **Yes** | 租户 ID。 |
| **user_id** | `List[str]` | No | 归属的用户 Token 列表。 |
| **memory_domain** | `string` | No | 业务域。 |
| **source** | `string` | No | 来源标识。如 `"manual"`, `"extraction"`. |
| **timestamp** | `float` | No | Unix 时间戳。默认当前时间。 |

#### Request Example

```bash
curl -X POST "http://localhost:8000/write" \
     -H "Content-Type: application/json" \
     -H "X-Tenant-ID: moyan_dev" \
     -d '{
           "upsert": true,
           "entries": [
             {
               "kind": "semantic",
               "modality": "text",
               "contents": ["用户是一个Python开发者"],
               "metadata": {
                 "tenant_id": "moyan_dev",
                 "user_id": ["u:user_123"],
                 "memory_domain": "profile",
                 "source": "manual"
               }
             }
           ]
         }'
```

---

### 2.3 更新 (Update)

部分更新已存在记忆的元数据或内容。

*   **Endpoint**: `/update`
*   **Method**: `POST`

#### Request Body Schema

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **id** | `string` | **Yes** | 目标记忆的 UUID。 |
| **patch** | `Object` | **Yes** | 需要更新的字段（Deep Merge）。如 `{"metadata": {"verified": true}}`。 |
| **reason** | `string` | No | 更新原因（用于审计）。 |

---

### 2.4 删除 (Delete)

*   **Endpoint**: `/delete`
*   **Method**: `POST`

#### Request Body Schema

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **id** | `string` | **Yes** | 目标记忆的 UUID。 |
| **soft** | `boolean` | No | 是否软删除（标记删除）。默认 `true`。 |

---

## 3. 图谱专用接口 (Graph-First APIs)

这些接口直接操作底层的 **Typed TKG Graph** (真相图)，用于需要精确 Schema 和证据链的场景。

### 3.1 结构化事件搜索 (Graph Search V1)

*   **Endpoint**: `/graph/v1/search`
*   **Method**: `POST`

#### Request Body Schema

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| **query** | `string` | **Yes** | 查询语句。使用图谱全文索引召回。 |
| **topk** | `integer` | No | 默认 `10`。 |
| **include_evidence**| `boolean` | No | 是否返回挂载的 Evidence 详情。默认 `true`。 |

#### Response Example

```json
{
  "items": [
    {
      "event_id": "evt_abc123",
      "summary": "Alice和Bob在会议室开会",
      "score": 1.25,
      "entities": [ ... ],
      "evidences": [ ... ], // 具体的 OCR/ASR 证据片段
      "utterances": [ ... ] // 具体的对话原句
    }
  ]
}
```

---

### 3.2 图节点写入 (Graph Upsert V0)

写入符合 TKG Schema 的强类型节点（Event, Entity, Evidence 等）。

*   **Endpoint**: `/graph/v0/upsert`
*   **Method**: `POST`

#### Request Body Example

```json
{
  "events": [
    {
      "id": "evt_01",
      "summary": "项目启动会",
      "t_abs_start": "2024-01-01T10:00:00Z"
    }
  ],
  "entities": [
    {
      "id": "ent_bob",
      "type": "PERSON",
      "name": "Bob"
    }
  ],
  "edges": [
    {
      "src_id": "evt_01",
      "dst_id": "ent_bob",
      "rel_type": "INVOLVES"
    }
  ]
}
```

---

## 4. 状态码 (Status Codes)

| Code | Description |
| :--- | :--- |
| **200** | 成功。 |
| **400** | 请求参数错误（如缺少 Tenant ID，JSON 格式错误）。 |
| **403** | 鉴权失败（Token 无效）。 |
| **409** | 冲突或安全策略拦截（如尝试删除被锁定的记忆）。 |
| **500** | 服务器内部错误（如数据库连接失败）。 |
| **504** | 超时（Qdrant 或 Neo4j 响应过慢）。 |

