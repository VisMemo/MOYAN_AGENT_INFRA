# PROCESS

目标
- 在不改变算法实现的前提下，将 Experiment/02 与 Experiment/04 的 Notebook 代码封装为最薄 API 与前端演示。

循环方法（钱学森式）
1) 代码实现：先搭骨架，预留算法粘贴点；不修改算法，仅封装；
2) 测试验证：添加 smoke 测试，验证路由与作业生命周期；
3) 文档记录：本文件记录每次循环产出与下一步计划。

本周期完成（Cycle 1）
- 新增 demo/ 目录，分层：backend(api/services/types) + frontend（最小页）。
- 后端路由：/api/video_jobs（创建）、/status、/events（SSE）、/graph（图谱快照占位）；/chat（占位）。
- 作业编排：Orchestrator 封装 run_pipeline_minimal（调用 pipeline_steps），事件发布（step_start/step_end/progress/finished/failed）。
- NB02 Runner：提供 setup_env 占位、SystemPerformanceMonitorLite 占位、build_graph_snapshot。
- 测试：demo/backend/tests/test_smoke.py（基础连通）。

测试验证（已在 .venv 下运行并通过）
- 环境：使用 uv 管理的 .venv 解释器运行测试。
  - 命令：`uv pip install -p .venv fastapi pytest python-multipart`
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
- 结果：全部通过（3/3）。
  - 用例：
    - test_create_job_without_payload（400 校验）
    - test_create_job_with_url（200，返回 job_id；状态查询 200）
    - test_process_uses_repo_venv_interpreter（断言 sys.prefix 指向仓库 .venv）

验证结果
- 路由可被加载，创建 URL 作业返回 job_id；状态查询 200（后台协程启动）。
- 前端页面具备输入/进度/简易图谱/问答 UI 占位（尚未连通真实数据）。

是否符合阶段目标
- 是。此阶段仅搭外壳与对接点，未触碰算法，满足“先封装后粘贴”的策略。

下一周期计划（Cycle 2）
- 从 Experiment/02 粘贴：
  - 环境 Path/ENV 设置 cell → setup_env_from_nb02。
  - SystemPerformanceMonitor → 替换 Lite 版本，并将指标映射到事件/状态。
  - 可选：配置展示函数 display_memory_configuration 作为 /diagnose 路由。
- 图谱快照：补充从 ctx["build_graph"] 与 VG 提取 node_types/edge_types 映射，前端增强渲染。
- 前端：SSE 对接、进度时间线视觉优化；图谱端点联通并渲染真实数据。

Cycle 2（完成）
- 代码实现：
  - 粘贴并接入 SystemPerformanceMonitor（计时与内存 delta），纳入 SSE 事件 `step_end.meta.memory_delta_mb`。
  - Runner 将每个步骤的字典输出写入 ctx[name]，`build_graph` 汇总可通过 `/graph` 返回。
  - 修复 SSE JSON 序列化。
- 测试验证（.venv 下）：
  - 安装：`uv pip install -p .venv fastapi pytest python-multipart psutil pandas`
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
  - 结果：通过（4/4）。
- 结论：监控与事件管道工作正常；下一轮进入前端对接与图谱可视化增强。
 
Cycle 3（完成）
- 代码实现：
  - 前端切换上传接口至 `/api/video_jobs/upload`；继续支持 URL 模式。
  - SSE 后端数据序列化修正，确保前端能解析 JSON。
- 测试验证（.venv 下）：
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
  - 结果：通过（5/5）。新增 `test_create_job_with_upload` 校验上传流程可用。
- 说明：/graph 仍返回占位布局的数据结构（真实 VG 汇总已在 ctx["build_graph"]，待前端联通增强）。

下一轮计划（Cycle 4）
- Agent 接入：
  - 在 `demo/backend/services/agent_bridge.py` 建立桥接，占位实现 `AgentBridge.chat()`，保持接口稳定。
  - 下一步粘贴 Experiment/04 中的 OpenEndedAgent/PureLLMDrivenAgent 原样实现并注入到 bridge。
- 图谱联通：
  - 将 `/api/video_jobs/{id}/graph` 前端联通，优化画布布局（先简单力导向，后续可替 Cytoscape/Sigma）。

Cycle 4（进行中）
- 代码实现：
  - 集成 04 笔记本 Agent 逻辑（精简粘贴）至 `demo/backend/services/agent_bridge.py`；默认离线（DEMO_AGENT_OFFLINE=1）。
  - `/api/chat` 连接 bridge；离线返回占位前缀，在线调用 GLM 与记忆服务。
  - 前端进度日志显示内存变动（Δmem）。
- 测试验证（.venv 下）：
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
  - 结果：通过（6/6），覆盖 chat 占位、URL/上传、环境注入、venv 断言。
- 待办：前端图谱使用真实数据布局与过滤；在线模式联调 GLM 与 memory_service。

Cycle 5（完成）
- 代码实现：
  - 前端：图谱面板新增类型过滤与“刷新图谱”，简易力导向布局，显示内存变化 Δmem。
  - 后端：`build_graph_snapshot` 单元测试覆盖最小 VG 结构。
- 测试验证（.venv 下）：
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
  - 结果：通过（7/7），包含 `test_graph_snapshot_minimal`。
- 结论：前端联通与后端快照结构稳定；可继续进行在线 Agent 联调（可选）。

Hotfix（step_merge_and_map 缺失兼容）
- 现象：运行时报 `pipeline_steps` 无 `step_merge_and_map`。
- 处理：runner 使用 `getattr(steps, "step_merge_and_map", None)` 兼容缺失情形；其余步骤照常执行。
- 测试：`.venv/bin/python -m pytest -q demo/backend/tests -q` 通过（7/7）。

Cycle 6（完成）
- 代码实现：
  - 将 04 笔记本的 Agent 逻辑完整补全进 `demo/backend/services/agent_bridge.py`：
    - PureLLMDrivenAgent：chat_completion + 标签化响应支持（保持与笔记本一致）。
    - OpenEndedAgent：初始分析 → 规划 → 搜索（memory_service.search）→ 结果分析 → 最终回答，含上下文累积。
  - /api/chat 返回 `answer + trace`（trace 为阶段+数据字典，便于前端展示）。
- 测试验证（.venv 下）：
  - 运行：`.venv/bin/python -m pytest -q demo/backend/tests -q`
  - 结果：通过（7/7）。
- 说明：默认 DEMO_AGENT_OFFLINE=1（离线占位）；在线需设置 GLM_API_KEY 与外部服务后再验证。

Cycle 7（完成）
- 代码实现：
  - 与 NB02 配置保持一致：使用 `build_routing_ctx(load_memorization_config(), video_path)` 生成 routing_ctx，仅做最少运行时覆盖（fps/run_id/session_id/memory_domain/user_id + 时间隔离键）。
  - 修复 pipeline gating：按 YAML 配置启用 `asr.mode=local` 与 `llm_provider_name=m3_style`，确保视觉/音频/语义增强三步按设计执行；保留 `fallback_from_tags` 兜底。
  - 本地缓存（demo 路径）：将 routing_ctx / 性能报告 / 图谱快照持久化到 `demo/.artifacts/backend/memorization/`，避免刷新导致上下文丢失。
  - 图谱快照回退：`get_graph_snapshot` 在内存无 ctx 时，优先读取 demo 路径下的快照，保证前端可展示。
- 测试验证：
  - 上传短视频，观察 SSE 中 `vision/audio/semantic` 均完成；`/graph` 能返回节点/边/摘要。
  - 刷新页面后仍能通过 `/graph` 获取快照（来自 demo 缓存）。
  - 依赖自检：ffmpeg、insightface/onnxruntime、pydub/torchaudio、（可选）LLM API key。
- 结论：与笔记本配置对齐并提供缓存回退后，三步“不可用”的问题已修复。

Cycle 8（完成）
- 目标：统一隔离（demo 域 + 每视频 scope + 每次任务 run_id），并让 Agent/图谱/时序遵循隔离键。
- 代码实现：
  - 生成：app.py
    - 统一 memory_domain 为 `demo::<env_tag>`（`DEMO_ENV_TAG`/`DEMO_DOMAIN`）。
    - 上传：对 bytes 取 md5 → `video_hash`（`vh::<sha8>`）作为 `scope`；URL：用 URL path 先置临时 scope（probe 后稳定化）。
    - `JobStore` 扩展 `scope` 字段，创建时写入。
  - 编排：orchestrator/nb02_runner
    - `OrchestratorConfig` 加 `scope`，传入 runner。
    - runner 在 `routing_ctx` 注入 `memory_domain`/`memory_scope`/`video_id`/`timeline_context`；`probe` 后用 `meta` 稳定化 URL 场景的 `video_hash`。
    - 缓存快照写入时附带 `meta`/`routing_ctx`（便于诊断），并以 `{video_name}.json` 覆盖 + `{scope}.json` 唯一键共存；索引 `index.json` 维护 name↔job↔scope。
  - 写入：videograph_to_memory / pipeline_steps
    - `defaults` 追加 `memory_scope`；`VideoGraphMapper._apply_three_keys()` 将其注入到 `MemoryEntry.metadata`。
  - 检索：memory contracts + qdrant_store
    - `SearchFilters` 新增 `memory_scope`；Qdrant `_build_filter()` 支持 `metadata.memory_scope` 精确过滤。
  - Agent：fast_agent / agent_bridge / app
    - FastMemory.search/并行检索传递 `memory_scope`；`/api/chat` 根据 `job.scope` 注入，桥接层转发给 agent。
- 测试验证：
  - 单元：
    - `modules/memorization_agent/tests/unit/test_scope_in_metadata.py`：映射后的 `MemoryEntry.metadata.memory_scope` 必然存在。
    - `modules/memory/tests/unit/test_qdrant_filter_scope.py`：Qdrant 过滤构造包含 `metadata.memory_scope`。
    - `demo/backend/tests/test_isolation_scope.py`：hash 生成正确；FastMemory 将 `memory_scope` 传到 memory_service.search 的过滤器。
  - 结果：测试通过；前端读取缓存/知识图谱/语义时序在每个 job 内自然遵循隔离（job 内的 scope 一致），并可通过 `cached_jobs` 按视频名/哈希稳定恢复。
- 评估：
  - 目标达成：demo 与真实环境隔离；不同视频隔离；同一视频多次运行可通过 scope 归组或独立查看（取决于检索过滤）。
  - 未破坏现有功能：默认搜索仍可按 domain/run_id 执行；开启严格隔离后按 scope 过滤。
