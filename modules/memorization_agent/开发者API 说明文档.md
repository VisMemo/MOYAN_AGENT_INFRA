# Memorization Agent 开发者 API 说明（v0）

> **Ops Base URL**：`http://<host>:8081`  
> **SaaS Base URL**：`http://<host>:8082`  
> **Memory Base URL（被依赖服务）**：`http://<host>:8000`  
> **协议**：HTTP/1.1 REST（JSON；上传接口使用 `multipart/form-data`）  
> **当前版本状态**：`v0`，适合内网联调、测试与受控集成，不建议直接视为稳定公网 API 契约

本文件面向“准备接入或测试 `modules.memorization_agent` 的开发者”。目标不是讲架构故事，而是把下面几件事讲清楚：

- 当前到底有哪些 service 与 API。
- 每套接口现在处于什么成熟度。
- 哪些适合内网测试，哪些只是调试入口，哪些可以作为后续对外接口雏形。
- 默认端口、启动命令、联调脚本、烟测脚本分别是什么。

一句话先说结论：

- `memorization_agent` 现在已经不是“只有实验脚本”。
- 但它的主定位仍然是“**内网 ingestion / control-plane**”，不是最终对外的公共检索服务。
- 真正建议对外公开给业务方使用的检索面，仍然应该优先由 `Memory` 服务承担；`memorization_agent` 负责“把视频/音频加工成 Memory 可写入的结构化结果”。

---

## 目录

1. [概览](#1-概览)
2. [服务与成熟度矩阵](#2-服务与成熟度矩阵)
3. [默认端口、启动方式与依赖](#3-默认端口启动方式与依赖)
4. [快速开始（最小闭环）](#4-快速开始最小闭环)
5. [核心概念与输入输出契约](#5-核心概念与输入输出契约)
6. [Ops Server API（内网/调试主入口）](#6-ops-server-api内网调试主入口)
7. [SaaS API（多租户 v0 接口）](#7-saas-api多租户-v0-接口)
8. [测试、联调与集成脚本](#8-测试联调与集成脚本)
9. [推荐接入边界](#9-推荐接入边界)
10. [当前限制与已知边界](#10-当前限制与已知边界)

---

## 1. 概览

### 1.1 你到底在调用什么

`Memorization Agent` 是一个“**多模态记忆加工服务**”。

它的核心职责不是回答问题，而是把原始媒体加工成可写入 `Memory` 的结构化结果：

`媒体文件 -> Probe -> Slice -> Vision/Audio -> Fusion -> VideoGraph -> Memory / Graph 写入`

默认流水线定义可见：
- `application/pipeline_runner.py::default_dag`

当前默认 DAG 为：

```text
probe
-> slice
-> vision + audio
-> fusion
-> semantic_enhance
-> build_graph
-> write_memory
-> report
```

### 1.2 和 Memory 服务的边界

边界一定要先说清楚，否则最容易误用：

- `memorization_agent`：
  - 负责 ingest、编排、算子执行、建图、写入。
  - 适合“我有视频/音频，想跑处理任务”。
- `memory`：
  - 负责长期存储、向量检索、图查询、对外检索接口。
  - 适合“我想查这段记忆里发生了什么”。

所以：

- `memorization_agent` 是“加工机”。
- `memory` 是“存储与检索服务”。

---

## 2. 服务与成熟度矩阵

| 面向对象 | 入口 | 默认端口 | 当前角色 | 当前成熟度 | 是否建议直接公网暴露 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 单机开发/实验 | `scripts/e2e_minimal_demo.py` 等 CLI | 无 | 本地单次跑通流水线 | 稳定的开发脚本 | 否 |
| 内网触发/调试 | `api/server.py` | `8081` | Ops server，提供 `/ingest`、状态、metrics、调试媒体端点 | 可用的内网 v0 service | 否 |
| 多租户受控集成 | `api/saas_server.py` | `8082` | SaaS 风格 API：上传、建任务、查任务、身份管理、图代理查询 | 可用的 v0 / 预对外接口 | 不建议直接裸公网暴露 |
| 记忆查询公共面 | `modules/memory/api/server.py` | `8000` | 真正的检索与图查询服务 | 另见 Memory 文档 | 是，优先公开这一层 |

### 2.1 当前建议怎么理解“成熟度”

- **稳定的开发脚本**：
  - 适合本地实验、回归测试、E2E 验证。
  - 入口清晰，行为基本稳定，但不是长运行 service。
- **可用的内网 v0 service**：
  - 已经可以让测试、CI、预发环境直接调。
  - 但仍偏工程内部使用，接口边界以当前实现为准，未来还有收口空间。
- **可用的 v0 / 预对外接口**：
  - 已经有多租户鉴权、上传、job lifecycle、graph proxy。
  - 但版本仍是 `v0`，更适合受控环境接入，不建议当成不可变的公网承诺。

---

## 3. 默认端口、启动方式与依赖

### 3.1 默认端口

| 服务 | 启动文件 | 默认端口 | 说明 |
| :--- | :--- | :--- | :--- |
| Memorization Ops | `modules/memorization_agent/api/server.py` | `8081` | 内网 ingest / metrics / 调试 |
| Memorization SaaS | `modules/memorization_agent/api/saas_server.py` | `8082` | 多租户 v0 API |
| Memory | `modules/memory/api/server.py` | `8000` | 写入、检索、Graph 查询 |

### 3.2 启动命令

#### Ops server

```bash
uv run python modules/memorization_agent/api/server.py
```

#### SaaS server

```bash
uv run python modules/memorization_agent/api/saas_server.py
```

如需改端口：

```bash
PORT=18082 uv run python modules/memorization_agent/api/saas_server.py
```

#### Memory 服务

请参考仓库根目录的 Memory 文档与现有启动方式；`memorization_agent` 的大多数联调都依赖它。

### 3.3 常用环境变量

| 环境变量 | 用途 |
| :--- | :--- |
| `MEMA_CONFIG` | 指定 memorization 配置文件 |
| `MEMA_MEMORY_API_URL` | 指向 Memory 服务地址 |
| `MEMORY_API_TOKEN` | 如果 Memory 开启鉴权，写入/查询时使用 |
| `MEMA_SAAS_DB` | SaaS 模式下的 SQLite DB 路径，用于 job/api_key/person registry 持久化 |
| `MEMA_UPLOAD_DIR` | SaaS 上传文件落盘目录 |
| `PORT` | SaaS server 端口 |
| `MEMA_MAX_UPLOAD_BYTES` | SaaS 上传大小上限，默认约 200MB |
| `MEMA_DEMO_STRICT` | Ops demo 严格模式，强制语义与 diarization 就绪 |

---

## 4. 快速开始（最小闭环）

### 4.1 方式一：本地脚本直接跑通

这是最简单的单机验证方式，不经过 HTTP。

```bash
uv run python -m modules.memorization_agent.scripts.mema_validate_config \
  --config modules/memorization_agent/config/profile.dev.yaml

uv run python -m modules.memorization_agent.scripts.e2e_minimal_demo \
  /path/to/video.mp4 \
  --config modules/memorization_agent/config/profile.dev.yaml \
  --summary-out .artifacts/mema_summary.json
```

适用场景：

- 本地确认一条视频能不能跑完整流水线。
- 快速检查 summary 中的 `vg_nodes` / `vg_edges`。

### 4.2 方式二：通过 Ops `/ingest` 做内网烟测

先启动：

```bash
uv run python modules/memorization_agent/api/server.py
```

然后提交：

```bash
curl -X POST http://127.0.0.1:8081/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "path": "/path/to/demo.mp4",
    "tenant_id": "t1",
    "memory_domain": "demo",
    "user_ids": ["u1"]
  }'
```

轮询状态：

```bash
curl http://127.0.0.1:8081/ingest/<task_id>/status
```

然后去 Memory 验证：

```bash
curl -H "X-Tenant-ID: t1" \
  http://127.0.0.1:8000/graph/v0/segments?limit=3
```

### 4.3 方式三：通过 SaaS API 走上传 + Job

先启动：

```bash
uv run python modules/memorization_agent/api/saas_server.py
```

上传：

```bash
curl -X POST http://127.0.0.1:8082/v1/uploads/video \
  -H "x-api-key: <your-api-key>" \
  -F "file=@/path/to/demo.mp4"
```

建 job：

```bash
curl -X POST http://127.0.0.1:8082/v1/jobs/ingest \
  -H "x-api-key: <your-api-key>" \
  -H "Content-Type: application/json" \
  -d '{
    "upload_id": "<upload_id>",
    "user_ids": ["u1"],
    "memory_domain": "demo"
  }'
```

查状态：

```bash
curl -H "x-api-key: <your-api-key>" \
  http://127.0.0.1:8082/v1/jobs/<job_id>
```

---

## 5. 核心概念与输入输出契约

### 5.1 核心输入字段

| 字段 | 含义 | 主要出现位置 |
| :--- | :--- | :--- |
| `path` | 本机可读视频路径 | Ops `/ingest` |
| `video_path` | 服务器本地路径 | SaaS `/v1/jobs/ingest` |
| `upload_id` | 先上传后获得的媒体 ID | SaaS `/v1/jobs/ingest` |
| `tenant_id` | 租户边界 | Ops request / SaaS auth |
| `user_ids` | 用户/主体作用域 | Ops、SaaS |
| `memory_domain` | 记忆域 | Ops、SaaS |
| `run_id` | 单次处理会话 ID | Ops 显式支持；SaaS 当前不要依赖它作为公开请求字段 |
| `trace_id` | 链路追踪 ID | Ops 显式支持 |

### 5.2 核心输出对象

| 对象 | 含义 |
| :--- | :--- |
| `task_id` | Ops server 中一次 ingest 任务的 ID |
| `job_id` | SaaS server 中一次任务的 ID |
| `routing_ctx` | 由路径和显式参数构建出的运行上下文 |
| `summary` | Pipeline 运行摘要，包含各 step 状态和延迟 |
| `result` | 完整处理结果；Ops 简版状态接口不会完整回显它 |

### 5.3 路由与作用域

`memorization_agent` 写入时依赖一组“作用域键”：

- `tenant_id`
- `user_id[]`
- `memory_domain`
- `run_id`

这些键会进入 `routing_ctx`，并通过 headers 传到 Memory 写入层。

### 5.4 当前最重要的边界条件

- Ops `/ingest` 只接受**本机文件路径**，不接受远程 URL。
- SaaS 模式下的上传与任务只是“把媒体送进 pipeline”，真正图查询仍依赖 Memory。
- 如果 Memory 服务不可达，很多 E2E 测试只能跑到部分阶段，不能形成完整闭环。

---

## 6. Ops Server API（内网/调试主入口）

### 6.1 服务定位

Ops server 的官方定位就是：

- 内网用途
- 适合 webhook / 测试触发
- 长任务后台执行
- 任务状态仅存于进程内内存

因此它适合：

- 本地/预发环境联调
- CI/烟测
- 内网工具或 demo 入口

不适合：

- 直接公网开放
- 依赖它做长期任务历史追踪
- 把它当成稳定公共产品 API

### 6.2 端点总览

| Method | Path | 当前程度 | 用途 |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | 稳定 | 健康检查 |
| `GET` | `/metrics_prom` | 稳定 | Prometheus 指标 |
| `GET` | `/config/co_occurs` | 内网可用 | 查看运行态 co-occurs 配置 |
| `POST` | `/config/co_occurs` | 内网可用 | 热更新 co-occurs 配置 |
| `POST` | `/ingest` | 内网主入口 | 提交视频处理任务 |
| `GET` | `/ingest/{task_id}` | 内网主入口 | 查询完整任务状态 |
| `GET` | `/ingest/{task_id}/status` | 内网主入口 | 查询轻量状态与步骤摘要 |
| `GET` | `/media/faces/{evidence_id}.jpg` | Debug only | 取 face 证据图 |
| `GET` | `/media/voices/{evidence_id}.wav` | Debug only | 取 voice 证据音频 |
| `GET` | `/media/segments/{segment_id}.mp4` | Debug only | 导出片段视频 |

### 6.3 `POST /ingest`

#### 请求体

```json
{
  "path": "/path/to/demo.mp4",
  "tenant_id": "t1",
  "run_id": "demo-run-001",
  "trace_id": "trace-001",
  "user_ids": ["u1"],
  "memory_domain": "demo"
}
```

#### 字段说明

| 字段 | 必需 | 说明 |
| :--- | :--- | :--- |
| `path` | 是 | 本机文件路径 |
| `tenant_id` | 是 | 当前实现中缺失会直接报错 |
| `run_id` | 否 | 如不传则自动生成，并常与 `task_id` 对齐 |
| `trace_id` | 否 | 链路追踪 |
| `user_ids` | 否 | 作用域用户列表 |
| `memory_domain` | 否 | 记忆域 |

#### 成功返回

```json
{
  "task_id": "task-123",
  "status": "queued"
}
```

#### 常见失败

| HTTP | detail | 说明 |
| :--- | :--- | :--- |
| `400` | `missing_tenant_id` | 未传租户 |
| `400` | `path_not_found` | 路径不存在 |
| `400` | `MEMA_MEMORY_API_URL_required` | 未配置 Memory 地址 |
| `400` | `llm_semantic_required` | 开了 demo strict，但语义增强没开 |
| `400` | `diarization_required` | 开了 demo strict，但 diarization 没开 |

### 6.4 `GET /ingest/{task_id}`

这是完整状态接口，适合调试。

可能返回：

- `queued`
- `running`
- `succeeded`
- `failed`

返回中通常包括：

- `path`
- `routing_ctx`
- `queued_at / started_at / finished_at`
- `result` 或 `error`

### 6.5 `GET /ingest/{task_id}/status`

这是轻量状态接口，适合前端轮询或烟测。

特点：

- 不回显完整 `result`
- 会给出 `progress`
- 在成功/失败后附带步骤级摘要

`progress` 中常见字段：

- `routing_ctx`
- `steps_total`
- `steps`
- `run_latency_ms`
- `build_graph`
- `fusion`
- `write_memory`

### 6.6 Debug 媒体端点

这三类端点属于“调试方便接口”，不建议当成正式公共资源服务：

- `/media/faces/{evidence_id}.jpg`
- `/media/voices/{evidence_id}.wav`
- `/media/segments/{segment_id}.mp4`

适用：

- QA 回看证据
- Demo 可视化
- 人工排障

不适用：

- 公网素材分发
- 长期稳定静态资源契约

---

## 7. SaaS API（多租户 v0 接口）

### 7.1 服务定位

SaaS API 比 Ops 更接近“真正服务化”的形态：

- 有 `x-api-key` 租户鉴权
- 有上传接口
- 有 job lifecycle
- 有 person naming / identity pending / graph query proxy

但它当前仍应理解为：

- `v0`
- 受控环境可用
- 为后续对外化做准备

### 7.2 认证方式

当前主要使用：

```http
x-api-key: <tenant-api-key>
```

如果要做持久化 API key / job / person registry，建议配置：

```bash
export MEMA_SAAS_DB=/abs/path/to/mema_saas.db
```

### 7.3 端点分层

#### 公开集成主路径

| Method | Path | 当前程度 | 用途 |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | 稳定 | 健康检查 |
| `POST` | `/v1/uploads/video` | v0 可用 | 上传视频 |
| `POST` | `/v1/jobs/ingest` | v0 可用 | 创建 ingest job |
| `GET` | `/v1/jobs/{job_id}` | v0 可用 | 查询 job 状态 |

#### 受控业务接口

| Method | Path | 当前程度 | 用途 |
| :--- | :--- | :--- | :--- |
| `PUT` | `/v1/persons/{person_id}` | v0 可用 | 给 person 手工命名 |
| `GET` | `/v1/persons/{person_id}` | v0 可用 | 读取手工命名 |
| `GET` | `/v1/identity/pending` | Admin v0 | 查看待确认等价关系 |
| `POST` | `/v1/identity/pending/{pending_id}/approve` | Admin v0 | 批准待确认关系 |
| `POST` | `/v1/identity/pending/{pending_id}/reject` | Admin v0 | 拒绝待确认关系 |

#### Graph 查询代理

这部分不是独立图服务，而是转发到 Memory Graph API 的简单代理：

| Method | Path | 用途 |
| :--- | :--- | :--- |
| `GET` | `/v1/graph/segments` | 查 segment |
| `GET` | `/v1/graph/entities/{entity_id}/timeline` | 查实体时间线 |
| `GET` | `/v1/graph/events` | 查事件列表 |
| `GET` | `/v1/graph/events/{event_id}` | 查事件详情 |
| `GET` | `/v1/graph/places` | 查地点列表 |
| `GET` | `/v1/graph/places/{place_id}` | 查地点详情 |
| `GET` | `/v1/graph/timeslices` | 查时间片 |

#### 管理/内部接口

| Method | Path | 用途 |
| :--- | :--- | :--- |
| `POST` | `/v1/admin/api_keys` | 创建 API key |
| `POST` | `/v1/admin/api_keys/disable` | 禁用 API key |
| `POST` | `/v1/admin/uploads/cleanup` | 清理旧上传 |
| `POST` | `/v1/admin/identity/merge` | 手工 merge person |
| `POST` | `/v1/admin/identity/rollback` | 回滚 merge |
| `GET` | `/v1/admin/identity/merges` | 查看 merge 记录 |
| `POST` | `/internal/usage/events` | 写 usage 事件 |
| `POST` | `/internal/usage/aggregate/daily` | 聚合 usage |

### 7.4 `POST /v1/uploads/video`

#### 请求

- `multipart/form-data`
- 字段名：`file`

#### 支持的常见类型

- `video/mp4`
- `video/quicktime`
- `video/x-matroska`
- `video/webm`
- `application/octet-stream`

#### 成功返回

```json
{
  "upload_id": "blob_xxx",
  "size_bytes": 123456
}
```

### 7.5 `POST /v1/jobs/ingest`

#### 当前公开请求体

```json
{
  "video_path": "/srv/uploads/demo.mp4",
  "upload_id": "blob_xxx",
  "user_ids": ["u1"],
  "memory_domain": "demo"
}
```

说明：

- `video_path` 与 `upload_id` 二选一即可。
- 如果传 `upload_id`，服务端会解析成实际本地文件路径。
- 当前文档建议不要把 `run_id/trace_id` 当成 SaaS 外部稳定字段依赖，后续可能再正式收口。

#### 成功返回

```json
{
  "job_id": "job_xxx",
  "status": "running"
}
```

### 7.6 `GET /v1/jobs/{job_id}`

返回结构：

```json
{
  "job_id": "job_xxx",
  "status": "succeeded",
  "tenant_id": "tenant_a",
  "created_at": 1710000000.0,
  "updated_at": 1710000001.2,
  "result": {
    "ok": true
  },
  "error": null
}
```

### 7.7 Graph 查询代理的使用方式

这套 `/v1/graph/*` 查询接口本质上是“租户约束后的 Graph 代理层”，适合：

- SaaS 控制台查看结构化结果
- 轻量前端或工具查询

不适合：

- 替代完整 Memory Search API
- 直接承担复杂召回与融合逻辑

---

## 8. 测试、联调与集成脚本

### 8.1 推荐优先使用的脚本

| 脚本 | 作用 | 推荐场景 |
| :--- | :--- | :--- |
| `modules/memorization_agent/scripts/mema_validate_config.py` | 配置校验 | 跑任何服务或脚本之前 |
| `modules/memorization_agent/scripts/e2e_minimal_demo.py` | 最小 E2E | 单机验证 |
| `modules/memorization_agent/scripts/e2e_minimal_demo.sh` | 包装版最小 E2E | 快速人工试跑 |
| `modules/memorization_agent/scripts/watch_and_run.py` | 目录监听 | 本地目录处理 |
| `modules/memorization_agent/scripts/queue_worker_example.py` | 队列 worker 模板 | 对接 Kafka/Redis/SQS |
| `modules/memorization_agent/scripts/run_real_pipeline.py` | 真实 DAG 详细执行 | 排查每一步输出 |
| `modules/memorization_agent/scripts/ci_ingest_smoke.sh` | `/ingest` + Memory Graph 烟测 | CI / 预发 |
| `demo/run_pipeline_demo.py` | mema ingest + memory query 闭环 | 联调整套系统 |

### 8.2 推荐测试顺序

#### 第一层：配置是否正确

```bash
uv run python -m modules.memorization_agent.scripts.mema_validate_config \
  --config modules/memorization_agent/config/profile.dev.yaml
```

#### 第二层：单机是否能跑完整流水线

```bash
uv run python -m modules.memorization_agent.scripts.e2e_minimal_demo \
  /path/to/video.mp4 \
  --config modules/memorization_agent/config/profile.dev.yaml \
  --summary-out .artifacts/mema_summary.json
```

#### 第三层：Ops API 是否能 ingest

```bash
uv run python modules/memorization_agent/api/server.py
```

```bash
MEMA_DEMO_VIDEO=/path/to/demo.mp4 \
MEMA_MEMORY_API_URL=http://127.0.0.1:8000 \
TENANT_ID=t1 \
modules/memorization_agent/scripts/ci_ingest_smoke.sh
```

#### 第四层：整套 mema + memory 闭环

```bash
uv run python demo/run_pipeline_demo.py \
  --video /path/to/demo.mp4 \
  --tenant-id t1 \
  --user-id u:demo \
  --memory-domain video \
  --mema-url http://127.0.0.1:8081 \
  --memory-url http://127.0.0.1:8000
```

### 8.3 与当前 API 最相关的测试文件

| 测试文件 | 说明 |
| :--- | :--- |
| `tests/unit/test_api_ingest.py` | Ops `/ingest` 生命周期与 Graph client 注入 |
| `tests/unit/test_saas_server.py` | SaaS auth、upload、job lifecycle、tenant isolation |
| `tests/unit/test_run_pipeline_demo_script.py` | `run_pipeline_demo.py` 的契约测试 |
| `tests/integration/test_e2e_multimodal_pipeline.py` | 多模态语义增强 + write_memory 集成 |

---

## 9. 推荐接入边界

### 9.1 如果你是“内部测试 / 预发 / CI”

推荐用：

- Ops server：`/ingest`
- `ci_ingest_smoke.sh`
- `run_pipeline_demo.py`

理由：

- 最贴近当前真实流水线
- 调试成本最低
- 与现有文档和测试最一致

### 9.2 如果你是“后续产品化接入”

当前推荐边界是：

1. 媒体处理任务走 `memorization_agent`  
2. 检索与查询走 `memory`

也就是：

- `memorization_agent` 作为 ingest service
- `memory` 作为 query service

### 9.3 如果你想直接对接多租户 API

可以从 SaaS API 开始，但请按“v0 预对外接口”来理解，而不是“已经冻结的公网契约”：

- 可用于受控集成、控制台、预发布
- 暂不建议直接开放给不受控的外部调用方

---

## 10. 当前限制与已知边界

### 10.1 Ops server 的限制

- 任务状态存于进程内内存，重启后丢失。
- `/ingest` 只接受本地文件路径。
- 本身不是带完整鉴权与持久任务管理的公网 service。
- `/media/*` 端点只是 debug convenience endpoint。

### 10.2 SaaS API 的限制

- 版本仍是 `v0`。
- Graph 查询能力本质上是对 Memory Graph 的代理，不是独立图服务。
- 若未配置 `MEMA_SAAS_DB`，很多能力会退化为内存态或不可持久。
- 当前最稳的公开主链仍是“上传 -> ingest job -> 查 job”。

### 10.3 全系统联调的限制

- 很多闭环依赖 `Memory` 服务已经启动且可写。
- 如果缺少音频/视觉/LLM 依赖，可先走轻量配置，只验证 ingest 与写入主链。
- `run_real_pipeline.py` 更适合排障，不适合当最终产品脚本。

---

## 附录：建议给测试同学/调用方的一句话说明

如果你只想快速记住该怎么用：

1. 先把 `memorization_agent` 当成“视频 ingest 服务”，不要把它当成最终检索服务。  
2. 本地调试优先用 `e2e_minimal_demo.py`。  
3. 接口联调优先用 Ops `/ingest`。  
4. 多租户受控接入可以试 SaaS `/v1/uploads/video` + `/v1/jobs/ingest`。  
5. 最终查结果与公共检索，还是以 `Memory` 服务为准。  
