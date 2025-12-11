# Memorization Agent SaaS v1 计划

目标：将 Memorization Agent 包装为可对外的多模态记忆服务（上传/URL → DAG 处理 → VideoGraph → Memory 写入 → 回调/查询），先确保开发期可运行与可测试，再推进 SaaS 化。

## 对外 API 草案（v1）
- `POST /api/v1/tasks` 提交任务：媒体 URL/上传/已有 media_id，携带 user_id[]、memory_domain、run_id、回调 URL，可选处理配置。返回 task_id。
- `GET /api/v1/tasks/{task_id}` 状态：pending/running/succeeded/failed，阶段/错误摘要。
- `GET /api/v1/tasks/{task_id}/result` 结果：节点/边统计、MemoryEntry/Edge IDs、错误摘要；回调同 schema。
- `POST /api/v1/tasks/{task_id}/cancel` 取消（best-effort）。
- Memory 查询（tenant/domain 受限）：`/search`、`/neighbors`、`/timeline` 透传 Memory 能力。
- 鉴权/限流：API Key/Token + Tenant 头；幂等（task_id/Idempotency-Key）；超限 429。

## 分阶段工作拆解
1) 契约与文档
   - 定义 API & 回调/查询 schema、错误码/限流/鉴权策略，更新 README。
   - 三键/关系白名单硬约束与输入限制（尺寸/时长/并发）说明。
   - 轻量模式（无外网/无 GPU）与全量模式配置范例。
2) 任务模型与 API 落地
   - 任务模型：task_id、tenant/user_id/memory_domain/run_id、媒体、回调 URL、可选配置覆盖。
   - API：submit/status/result/cancel；鉴权/配额拦截，参数校验。
3) 编排与队列
   - 状态机与存储（内存→可插 Redis/SQLite），重试/退避、幂等。
   - Worker 调用 Orchestrator，记录任务级 trace/log/metrics。
4) DAG 防护与治理
   - 关系白名单硬校验；三键缺失拒写；批写 chunk/bytes 上限可配置。
   - 算子失败降级路径与日志/指标。
5) 输出与查询
   - 回调/轮询结果：节点/边计数、Memory IDs、错误摘要。
   - 查询接口：限定 tenant/domain，暴露搜索/邻居/时间线子集。
6) 可观测性与健康
   - Metrics：任务队列深度、阶段耗时、成功/失败/重试、Memory 写入 QPS/错误。
   - 健康检查：API、worker、依赖（Memory/Qdrant/Neo4j 或 InMem 模式）。
7) 测试与验收
   - 单测：API 校验、状态机、白名单/三键 guard。
   - 集成：预制媒体→DAG→Memory InMem→回调/查询；异常路径（算子失败、回调失败、重试）。
   - 负载冒烟：并发任务、限流/退避验证。
   - 验收脚本：最小 demo（提交任务→建图→回调/查询）。
8) 部署与运维
   - 容器化/启动脚本（API+worker），配置 via env，模型/缓存目录清单。
   - CI：无外网/用 InMem 后端的关键套件可跑通。

## 现状差距与待补工作
- 真实算子回归：已用 Jian.mp4 + InMem/stub DAG 验证 said_by/appears_in/located_in/describes，但未跑真实探测/切片/视觉/语音链路；需在可用算子与模型就绪时跑一遍全链路。
- 等价/合并与治理：角色等价判定与批间去重/合并的日志、指标仍缺；批写 chunk/bytes 上限在真实 DAG 下需确认。
- 可观测性：新增写入 guard 指标，但阶段级指标/降级计数、健康检查端点尚未落地到 API/worker。
- 可靠性/降级：算子失败降级、回退与重试策略缺集成验证；真实 DAG 下需确认 guard 不阻塞合法写入。
- 测试：需补全量模式的 E2E（含 Jian.mp4 与真实算子）、异常路径与 fuzz/属性测试；保持 InMem 轻量回归可在 CI 独立跑。
- 文档/脚本：继续完善三键/白名单要求、轻量/全量运行指引、模型资源清单与预期输出样例。

## 运行与约束提示
- 三键必填：`metadata.user_id[]/memory_domain/run_id` 缺失会拒写；关系仅允许白名单（appears_in/said_by/describes/located_in/executed/temporal_next/co_occurs）。
- 轻量模式：禁用重模型/外网依赖，推荐运行命令（示例）：  
  `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/integration/test_real_dag_jian_stubbed.py -q`
- 全量模式：需准备模型/依赖（ASR/视觉/embedding），配置缓存目录可写，确保 Memory 后端就绪或使用 InMem 开关。
