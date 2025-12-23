# Memorization Agent 触发与端到端验收计划

## 目标
- 让 memorization_agent 作为内网“加工机”稳定运行：收到原始媒体/检测结果 → 构建 VideoGraph → upsert 到 Memory Graph。
- 对外只暴露 Memory 的公共 API；memorization_agent 不直接面向公网。
- 给出可执行的触发方式、配置清单和一条端到端验收路径（视频 → upsert → /graph 查询可见）。

## 触发源选型（择一主用，其他作备份）
- 队列（推荐生产）：上游把任务（source_id/tenant_id/存储地址/trace_id）投递到 Kafka/Redis/SQS；worker 消费后跑 pipeline（Orchestrator 或 `scripts/graph_v0_ingest_video.py`），最后调用 `MEMORY_API_URL/graph/v0/upsert`。优点：吞吐弹性、重试友好、易加幂等键（task_id）。
- 定时/批扫：调度器定期扫描“待处理”目录或事件表，发现新文件就触发同一 pipeline。优点：实现简单；缺点：实时性一般。
- 内网 webhook（兜底）：仅内网开放一个轻量入口，收到内部请求后直接触发 pipeline；前置 ACL，外网不可达。

## 输入契约（给触发源/worker）
- 必填：`tenant_id`、`source_id`、`uri/path`（媒体位置或检测结果）、`run_id`/`task_id`（幂等键）。
- 可选元数据：`user_id[]`、`memory_domain`、`clip_hints`（时间片段）、`model_profile`（选择处理/LLM 配置）。
- 产出：GraphUpsertRequest（节点/边+pending_equivs），通过 Memory Graph API 写入。

## 必备配置（env/配置文件）
- Memory 访问：`MEMORY_API_URL`、`MEMORY_API_TOKEN`（或网关注入）、`X-Tenant-ID`（若不在 body）。
- 模型/权重路径：语音 `MEMA_VOICE_MODEL_PATH`，视觉/嵌入在 `config/memorization.config.yaml` 和 `config/processing_config.json`；可用 `MEMA_PROCESSING_CONFIG` 覆盖路径。
- 并发与算力：`pipeline.concurrency`（Hydra/dotlist），`pipeline.attach_frames`、`pipeline.enable_audio`、`pipeline.llm_semantic.enable` 等开关按环境调优。
- 可靠性：Memory API 超时/重试见 `adapters/memory_adapter.py`；可在队列侧配置重试 + 死信。

## 数据流步骤（标准路径）
1) 获取输入（队列消息/定时扫描/webhook 请求），构建 `task_id`（建议 `tenant_id:source_id:run_id`）。  
2) Orchestrator 执行步骤：probe → slice → vision/audio → fusion → build_graph → semantic_enhance（可选）→ write_memory。  
3) write_memory 使用 `GraphWriter` 组装 GraphUpsertRequest → HTTP POST `/graph/v0/upsert`（带租户头、token）。  
4) 记录 trace_id + task_id 到日志/指标，便于重放和排障。

## 可靠性与安全
- 幂等：所有写入按 tenant+id upsert；重复任务不会破坏数据。  
- 门控：保持低置信/低重要度 gating、生存期/衰减策略在 Memory 端开启（TTL/decay）。  
- 隔离：memorization_agent 不开公网；admin/config/graph 管理面仅内网；公共面由 Memory 服务承担。  
- 回放/回滚：保留原始输入路径和参数；需要回滚时用 Memory 的软删/干跑或重放同一 task_id。

## 可观测性
- 指标：memorization_agent 内部 metrics（成功/失败/时延），Memory `/metrics_prom`；关键计数：tasks_processed、graph_upsert_ok/error。  
- 日志：采样日志（`.logs/memorization_agent.jsonl`），带 `trace_id`、`task_id`、`source_id`。  
- 追踪：在 upsert 请求头传递 `X-Trace-Id`（或同名）以便跨服务串联。

## 端到端验收（最小闭环）
1) 启动 Memory API（含 Graph 后端），确保 `MEMORY_API_URL` 可达。  
2) 准备小视频 `demo.mp4`，设置 `MEMORY_API_TOKEN`、`X-Tenant-ID=t1`。  
3) 运行示例脚本：  
   ```bash
   uv run modules/memory/scripts/graph_v0_ingest_video.py \
     --input /path/to/demo.mp4 \
     --tenant t1 \
     --api-url http://127.0.0.1:8000 \
     --token $MEMORY_API_TOKEN
   ```  
4) 校验写入：  
   - `curl -H "Authorization: Bearer $MEMORY_API_TOKEN" -H "X-Tenant-ID: t1" "http://127.0.0.1:8000/graph/v0/segments?limit=5"`  
   - `curl -H "Authorization: Bearer $MEMORY_API_TOKEN" -H "X-Tenant-ID: t1" "http://127.0.0.1:8000/graph/v0/events?limit=5"`  
   看到新 segment/event 即通过。  
5) 记录 trace_id、task_id、输出路径，便于重放；若失败，先看 pipeline 日志，其次看 Memory `/metrics_prom` 和服务日志。

### 内网 webhook 触发（可选）
- 启动 memorization_agent 内网 server：`uv run modules/memorization_agent/api/server.py`（默认 8081）。  
- 提交任务（只检查本地路径，不走公网）：  
  ```bash
  curl -X POST http://127.0.0.1:8081/ingest \
    -H "Content-Type: application/json" \
    -d '{"path": "/path/to/demo.mp4", "tenant_id": "t1", "memory_domain": "demo", "user_ids": ["u1"]}'
  ```
  返回 `{"task_id": "...", "status": "queued"}`。  
- 查询状态：`curl http://127.0.0.1:8081/ingest/<task_id>`（仅进程内存储，适合调试/小流量）。

## 下一步
- 选定生产触发源（优先队列）并落地 worker 启动方式。  
- 在网关/ACL 层确保只暴露 Memory 公共面；memorization_agent 入口仅内网可达。  
- 将上述验收步骤纳入 CI/预发脚本，确保版本升级不破坏管线。

## 实现与验收补充
- 队列 worker 示例：`modules/memorization_agent/scripts/queue_worker_example.py`（替换 fetch/ack/nack 实现即可，对接 Kafka/Redis/SQS）。使用同一默认 DAG、build_routing_context、Orchestrator。
- 目录监听增强：`modules/memorization_agent/scripts/watch_and_run.py` 增加 `--max-errors`、`--backoff-sec`，连续失败自动退避。
- CI/预发建议：禁用第三方 pytest 插件后仅跑 ingest 接口的单测（mock pipeline）或小流量 E2E：
  ```bash
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_api_ingest.py -q
  ```
  若需端到端小样本，可在预发环境用小视频 + `/ingest` 或 `graph_v0_ingest_video.py` 验证 `/graph/v0/segments` 可见。

## 固定验收流程（CI/预发复用）
1) 环境准备  
   - Memory 服务已启动（含 Graph 后端），设置 `MEMORY_API_URL`、`MEMORY_API_TOKEN`，准备租户 `X-Tenant-ID`（如 t1）。  
   - 模型/权重路径可用，或在配置里关闭重依赖开关（如禁用音频/语义增强）。
2) 快速单测（无重依赖）  
   ```bash
   PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_api_ingest.py -q
   ```
3) 小样本 E2E（内网即可）  
   - 启动 ops server：`uv run modules/memorization_agent/api/server.py`（默认 8081）。  
   - 提交 ingest：  
     ```bash
     curl -X POST http://127.0.0.1:8081/ingest \
       -H "Content-Type: application/json" \
       -d '{"path": "/path/to/demo.mp4", "tenant_id": "t1", "memory_domain": "demo"}'
     ```  
     记录返回的 task_id。  
   - 等待几秒查询状态：`curl http://127.0.0.1:8081/ingest/<task_id>`，看到 `status: succeeded` 视为通过。  
   - 在 Memory 查写入：  
     ```bash
     curl -H "Authorization: Bearer $MEMORY_API_TOKEN" -H "X-Tenant-ID: t1" \
     "http://127.0.0.1:8000/graph/v0/segments?limit=3"
     ```  
     有新 segment 即验收成功。  
4) 失败排查  
   - 先看 ingest 状态里的 `error` 字段；再看 memorization_agent 日志/metrics_prom；最后看 Memory 服务日志。  
   - 若依赖缺失（numpy/matplotlib/torch 等），在 CI 使用锁定环境（`uv sync`）或禁用相关算子（配置关 audio/semantic）。

### CI/预发一键脚本
- 脚本：`modules/memorization_agent/scripts/ci_ingest_smoke.sh`  
- 需求：已启动 ops server（监听 /ingest）、Memory 服务可达；环境变量：  
  - `MEMA_DEMO_VIDEO`（小视频路径，必填）  
  - `MEMA_MEMORY_API_URL`（推荐；兼容 `MEMORY_API_URL`）  
  - `MEMORY_API_TOKEN`（可选，若 Memory 开启鉴权才需要）  
  - `TENANT_ID`（默认 t1，可覆盖）  
  - 可选：`MEMA_OPS_URL`（默认为 http://127.0.0.1:8081）  
  - 可选：`MEMA_SKIP_GRAPH_CHECK=1`（只跑 ingest，不验证 graph）  
- 运行示例：  
  ```bash
  MEMA_DEMO_VIDEO=/path/demo.mp4 MEMA_MEMORY_API_URL=http://127.0.0.1:8000 \
  MEMORY_API_TOKEN=... TENANT_ID=t1 \
  modules/memorization_agent/scripts/ci_ingest_smoke.sh
  ```  
  脚本会 POST /ingest，轮询状态，最后命中 /graph/v0/segments?limit=1；任一步失败即非零退出。
