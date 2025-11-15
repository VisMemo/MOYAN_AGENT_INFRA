# MOYAN Agent Infra — 系统架构说明文档

## 目录
- 概览与目标
- 架构分层
- 核心组件
- 数据模型
- 数据流与生命周期
- API 速查
- 配置与环境
- 依赖与运行环境
- 性能监控与可观测性
- 与演示系统的关系
- 关键代码位置索引
- 风险与扩展建议
- 运行验证（Experiment/02）
- 常见问题排查
- 术语表

## 概览与目标
- 系统目标：构建多模态记忆系统，将视频/音频/图像输入加工为结构化记忆条目与图关系，支持检索、总结与可视化。
- 仓库结构：
  - `modules/memory` 记忆服务与存储适配（FastAPI、Qdrant/Neo4j）
  - `modules/memorization_agent` 多模态流水线（视频图谱→记忆写入）
  - `modules/control_agent` 编排与控制（健康检查、后续控制 API）
  - `Experiment` 性能验证 Notebook 与诊断/可视化脚本
  - `demo` 演示后端与前端（NB02 运行器占位）
- 核心理念：以合同模型为中心，应用服务组装可插拔适配器，API 暴露能力；全局以配置驱动可调的搜索/图策略。

## 架构分层
- 合同/模型层：定义标准数据结构（记忆条目、边、搜索过滤）用于模块间协作。
- 应用服务层：记忆服务装配与业务逻辑、配置加载、嵌入与 LLM 适配、流水线步骤编排。
- 基础设施层：外部存储与服务连接（向量检索 Qdrant、图关系 Neo4j、LLM 端点等）。
- API 层：FastAPI 应用，暴露健康、搜索、写入、配置管理与运维端点。
- 配置与环境层：YAML/JSON 权重与策略、`.env` 环境变量、运行时覆写。

## 核心组件
- 记忆系统（Memory）
  - 服务入口：`modules/memory/api/server.py:87` `create_service()` 装配服务；`modules/memory/api/server.py:191` `app`（FastAPI）
  - 存储适配：`modules/memory/infra/qdrant_store.py:17` `QdrantStore`（向量检索），`modules/memory/infra/neo4j_store.py:8` `Neo4jStore`（图关系）
  - 配置与嵌入：`modules/memory/application/config.py:26` `load_memory_config()`；`modules/memory/application/embedding_adapter.py:166` `build_embedding_from_settings()`
  - 能力：检索与时间线摘要、语音/对象检索、写入/更新/删除/链接、批处理、等价实体审核、配置热更新、运维工具。
- 记忆化智能体（Memorization Agent）
  - 流水线步骤（标准 10 步）：`modules/memorization_agent/application/pipeline_steps.py`
    - 探测与切片：`step_probe:110`、`step_slice:119`
    - 视觉与音频：`step_vision:434`、`step_audio:922`
    - 融合与图构建：`step_fusion:1109`、`step_build_graph:1260`
    - 语义增强与摘要：`step_semantic_enhance:1313`、`step_semantic:1626`
    - 写入记忆（异步）：`step_write_memory:1630`
    - 报告输出：`step_report:2638`
  - 视频图谱映射：`modules/memorization_agent/application/videograph_to_memory.py:28` `VideoGraphMapper`
  - 智能体配置：`modules/memorization_agent/application/config.py:46` `load_memorization_config()`、`66` `build_routing_ctx()`、`181` `get_processing_config()`
- 控制智能体（Control Agent）
  - 健康检查与占位端点：`modules/control_agent/api/server.py:29`（其余端点注释预留）
  - 作用：面向多 Agent 编排、确认流与并发执行（后续扩展）。
- 实验与可视化（Experiment）
  - 性能验证 Notebook：`Experiment/02_System_Performance_Validation.ipynb`
    - 内嵌启动记忆服务：`Experiment/02_System_Performance_Validation.ipynb:1389` 导入 `create_service, app`
    - 可视化：`Experiment/02_System_Performance_Validation.ipynb:2536–2597` 导入 `Experiment/visualize_memory_graph.py`
    - 诊断探针：`Experiment/02_System_Performance_Validation.ipynb:9757` 导入 `diagnostics/query_probe.py`

## 数据模型
- 记忆条目（MemoryEntry）：`modules/memory/contracts/memory_models.py:8`
  - 表示实体/事件/对象的标准化记录，含元数据、内容与嵌入。
- 图关系（Edge）：`modules/memory/contracts/memory_models.py:66`
  - VG（视频图谱）与记忆图中的关系边，表达实体-事件/对象关联。
- 搜索过滤（SearchFilters）：`modules/memory/contracts/memory_models.py:79`
  - 控制检索范围、模态、时间与语义约束。

## 数据流与生命周期
- 输入与预处理：`step_probe` 识别输入特性，`step_slice` 切片视频/音频/图像流。
- 感知与特征抽取：`step_vision` 与 `step_audio` 执行检测、识别与嵌入生成（`embedding_adapter` 可插拔）。
- 融合与图构建：`step_fusion` 融合多模态结果，`step_build_graph` 产出 VG 节点/边。
- 语义增强与摘要：`step_semantic_enhance`、`step_semantic` 调用 LLM/检索增强，生成摘要/标签。
- 写入记忆：`step_write_memory` 将条目/边写入 Qdrant（向量）与 Neo4j（图）。
- 检索与分析：API 提供 `/search`、`/timeline_summary`、`/speech_search`、`/object_search` 等，支持配置热调。

## API 速查
- 健康与指标（`modules/memory/api/server.py` 行号）
  - `GET /health:274` 服务健康
  - `GET /metrics:279` 基础指标
  - `GET /metrics_prom:284` Prometheus 指标
- 检索与时间线
  - `POST /search:290` 通用检索
  - `POST /timeline_summary:304` 时间线摘要
  - `POST /speech_search:322` 语音检索
  - `POST /object_search:349` 对象检索
- 写入与维护
  - `POST /write:364` 写入记忆
  - `POST /update:377` 更新条目
  - `POST /delete:387` 删除条目
  - `POST /link:397` 建立关系
  - `POST /rollback:407` 回滚操作
  - `POST /batch_delete:423` 批量删除
  - `POST /batch_link:446` 批量链接
- 等价审核（实体合并）
  - `GET /equiv/pending:477` 待审核列表
  - `POST /equiv/pending/add:483` 新增待审
  - `POST /equiv/pending/confirm:493` 确认合并
  - `POST /equiv/pending/remove:501` 移除待审
- 配置管理（热更新）
  - `GET/POST /config/search/rerank:521/526` Rerank 策略
  - `GET/POST /config/graph:544/549` 图策略
  - `GET/POST /config/search/scoping:572/577` 检索范围
  - `GET/POST /config/search/ann:595/600` ANN 设置
  - `GET/POST /config/search/modality_weights:612/622` 模态权重
- 运维与初始化
  - `POST /admin/ensure_collections:635` 初始化向量集合
  - `POST /admin/run_ttl:644` 过期清理
  - `POST /admin/decay_edges:656` 边衰减

## 配置与环境
- 记忆系统配置
  - `modules/memory/config/memory.config.yaml`
  - `modules/memory/config/optimized_search_weights.yaml`
  - `modules/memory/config/runtime_overrides.json`
  - 示例环境：`modules/memory/config/.env.example`（实际运行读取同目录 `.env`）
- 智能体配置
  - `modules/memorization_agent/config/memorization.config.yaml`
  - `modules/memorization_agent/config/processing_config.json`
  - 运行档案：`modules/memorization_agent/config/profile.dev.yaml`、`profile.prod.yaml`
  - Prompt 与配置说明：`modules/memorization_agent/config/01-memorization.config.guide.md`、`02-profiles.guide.md`、`03-processing_config.guide.md`
- 环境加载（Notebook 入口）
  - 加载顺序：`modules/memory/config/.env` → `modules/memorization_agent/config/.env` → 仓库根 `.env`
  - 注入 `PROJECT_ROOT` 到 `sys.path` 并验证模块导入与服务健康。

## 依赖与运行环境
- Python：`>=3.11,<3.12`（`pyproject.toml:9`）
- 项目依赖（摘录，`pyproject.toml:10-43`）
  - 服务与工具：`fastapi`、`uvicorn`、`httpx/requests`、`python-dotenv`、`PyYAML`、`rank_bm25`
  - 外部：`neo4j`、`onnxruntime`
  - 数据/视觉：`numpy`、`scikit-learn`、`insightface`、`opencv-python`、`ultralytics`、`open_clip_torch`、`torch/torchvision`、`Pillow`
  - 媒体与聚类：`moviepy`、`pydub`、`hdbscan`；异步：`aiofiles`
- Notebook 专用依赖（`Experiment/notebook_requirements.txt:8-74`）
  - `jupyter`、可视化：`plotly/matplotlib/seaborn`
  - 监控：`psutil`
  - DB 客户端：`neo4j`、`qdrant-client`
  - LLM 接入：`litellm`、`google-generativeai`、`anthropic`
  - 项目可编辑安装：`-e ./MOYAN_Agent_Infra`

## 性能监控与可观测性
- Notebook 性能监控：`demo/backend/services/nb02_runner.py` 内提供 `SystemPerformanceMonitor` 占位实现（与 NB02 同步粘贴替换）。
- 指标曝光：记忆服务提供 `GET /metrics` 与 `GET /metrics_prom` 便于抓取与观测。

## 与演示系统的关系
- 后端对接占位：`demo/backend/services/nb02_runner.py` 提示将 NB02 Notebook 的关键单元粘贴覆盖占位实现，以便服务端重用流水线逻辑。
- 前端：`demo/frontend` 展示可视化与结果摘要（后端可汇总 VG/Memory 图与时间线 JSON）。

## 关键代码位置索引
- 记忆服务入口：`modules/memory/api/server.py:87`、`modules/memory/api/server.py:191`
- 记忆配置加载：`modules/memory/application/config.py:26`
- 嵌入适配：`modules/memory/application/embedding_adapter.py:166`
- 存储适配器：`modules/memory/infra/qdrant_store.py:17`、`modules/memory/infra/neo4j_store.py:8`
- 数据模型：`modules/memory/contracts/memory_models.py:8/66/79`
- 智能体配置：`modules/memorization_agent/application/config.py:46/66/181`
- 视频图谱映射：`modules/memorization_agent/application/videograph_to_memory.py:28`
- 流水线步骤：`modules/memorization_agent/application/pipeline_steps.py:110/119/434/922/1109/1260/1313/1626/1630/2638`
- Notebook 关键导入：`Experiment/02_System_Performance_Validation.ipynb:1389`、`2536–2597`、`9757`
- 依赖清单：`pyproject.toml:10-43`、`Experiment/notebook_requirements.txt:8-74`
- 配置目录：`modules/memory/config/*`、`modules/memorization_agent/config/*`

## 风险与扩展建议
- 常见风险：
  - 端口占用导致内嵌 `uvicorn` 启动失败；`.env` 缺失导致外部服务或 LLM 连接失败。
  - CPU-only 环境下性能与识别质量下降；模型权重下载失败需离线缓存。
  - Neo4j/Qdrant 未初始化集合与索引需通过 `/admin/ensure_collections` 等运维端点处理。
- 扩展建议：
  - 引入统一配置中心与特征仓（减少 `.env` 与多处 YAML 分散）。
  - 强化流水线可观测性：为每步增加结构化事件日志与指标标签。
  - 提供离线批量索引与回填管道（视频批处理 → 向量/图增量）。
  - 控制智能体完善确认/回滚流程与并发策略，支持人机协同审核等价实体。

## 运行验证（Experiment/02）
- 初始化：Notebook 注入 `PROJECT_ROOT` 并顺序加载 `.env`，验证模块导入。
- 服务启动：内嵌 `uvicorn` 绑定 `modules/memory/api/server.py:191` `app`；若端口已占用则跳过。
- 流水线：构建路由上下文（`user_id/memory_domain/run_id`），按标准步骤运行并采集 `SystemPerformanceMonitor` 指标。
- 可视化：使用 `Experiment/visualize_memory_graph.py` 输出 VG/Memory 图与时间线，并支持导出 JSON。

## 常见问题排查
- 端口占用：变更 `uvicorn` 端口或关闭占用进程。
- 环境变量缺失：确保模块与根目录 `.env` 存在并包含外部服务地址与认证。
- 权重下载失败：预先缓存模型权重；在无 GPU 环境下选择轻量模型或禁用相关步骤。
- 外部服务连通：检查 `Neo4j/Qdrant` 是否启动并可访问；必要时调用 `/admin/ensure_collections` 初始化集合。

## 术语表
- VG（Video Graph）：视频图谱，由节点（实体/事件/对象）与边（关系）构成。
- ANN（Approximate Nearest Neighbor）：近似最近邻检索，用于高维向量相似度查询。
- 等价审核（Equivalence Review）：实体去重合并的人工确认流程，相关端点 `/equiv/*`。
- 模态权重（Modality Weights）：不同模态（文本/图像/音频）在检索与重排中的权重设置。

