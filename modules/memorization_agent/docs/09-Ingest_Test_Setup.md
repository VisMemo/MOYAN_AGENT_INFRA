# /ingest 流水线测试搭建指南（Memorization Agent）

目标：在本地/预发环境跑通一条最小闭环：  
**视频文件 → memorization_agent `/ingest` → 写入 Memory Graph → 查询可见**。  
本指南不要求对外暴露 memorization_agent，只用于内网/开发测试。

---

## 1. 前置条件

### 1.1 运行中的 Memory 服务
- Memory FastAPI 必须已启动，并能访问 Graph 端点：`/graph/v0/upsert`、`/graph/v0/segments`。
- 你需要准备：
  - `MEMA_MEMORY_API_URL`（推荐，例如 `http://127.0.0.1:8000`；兼容 `MEMORY_API_URL`）
  - `MEMORY_API_TOKEN`（若 Memory 开启了 auth）
  - `TENANT_ID`（例如 `t1`）

> 注意：本指南不修改 Memory 服务，只假设它已可用。

### 1.2 Python 环境
- 使用项目锁定依赖：
  ```bash
  uv sync
  ```
- 运行脚本统一用 `uv run ...`，避免环境漂移。

### 1.3 测试视频
- 准备一段小视频（几秒即可），记为 `/path/to/demo.mp4`。
- 文件必须是 **本机可读路径**（`/ingest` 目前不支持远程 URL）。

---

## 2. 配置 memorization_agent

### 2.1 主配置路径
默认配置文件：`modules/memorization_agent/config/memorization.config.yaml`  
如需覆盖路径，设置：
```bash
export MEMA_CONFIG=/abs/path/to/your_mema_config.yaml
```

### 2.2 最小可跑配置建议
如果你的机器没有完整多模态依赖（音频/LLM/视觉重模型），建议在配置中关闭这些算子，先跑通写入链路：

```yaml
pipeline:
  enable_audio: false
  llm_semantic:
    enable: false
```

其它保持默认即可。

---

## 3. 启动 memorization_agent ops server

在项目根目录运行：
```bash
uv run python modules/memorization_agent/api/server.py
```

默认监听：
- `http://127.0.0.1:8081/health`
- `http://127.0.0.1:8081/ingest`

---

## 4. 触发 `/ingest`

### 4.1 提交任务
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

返回示例：
```json
{"task_id":"ci-...","status":"queued"}
```

记录 `task_id`。

### 4.2 查询状态
等待几秒后：
```bash
curl http://127.0.0.1:8081/ingest/<task_id>
```

你会看到：
- `status: running` 或 `queued`（处理中）
- `status: succeeded`（成功）
- `status: failed` + `error`（失败）

---

## 5. 验证写入（Memory Graph 可见）

当 ingest 成功后，去 Memory 查询：
```bash
curl -H "Authorization: Bearer $MEMORY_API_TOKEN" \
  -H "X-Tenant-ID: t1" \
  "http://127.0.0.1:8000/graph/v0/segments?limit=3"
```

如果能看到新的 `MediaSegment`（source_id/clip_id 对应 demo 视频），则闭环通过。

> 可选：再查 events/places/timeslices 以确认图构建完整度。

---

## 6. 一键烟测（可选）

如果你想用脚本一次性跑完提交→轮询→graph 校验：
```bash
MEMA_DEMO_VIDEO=/path/to/demo.mp4 \
MEMA_MEMORY_API_URL=http://127.0.0.1:8000 \
MEMORY_API_TOKEN=... \
TENANT_ID=t1 \
modules/memorization_agent/scripts/ci_ingest_smoke.sh
```

---

## 7. 常见失败原因

- **path_not_found**：`path` 不是本机文件路径或无权限读。
- **多模态依赖缺失**：numpy/matplotlib/torch/whisper 等报错。  
  - 解决：用锁定环境 `uv sync`；或在配置里禁用对应算子（音频/语义增强/重视觉）。
- **Memory 写入失败**：ingest 状态里会出现 `error`，去看 Memory 服务日志与 `/metrics_prom`。
- **租户不一致**：`tenant_id` 必须与 Memory 侧 token→tenant 映射一致，否则 upsert 会被拒绝。

---

## 8. 清理与重放

- `/ingest` 的任务状态只存在进程内存里，重启 server 后会丢失。
- 重放同一视频：再次 POST `/ingest` 即可；Graph upsert 是幂等写入（tenant+id），重复不会破坏数据。
