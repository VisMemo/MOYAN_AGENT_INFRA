## 目标

* 在仓库根目录创建 `SYSTEM_ARCHITECTURE.md`（中文），系统化说明架构、设计、抽象层、API、配置与依赖，便于快速上手与协作。

## 文档结构

1. 概览与目标：系统使命、目录结构与核心理念
2. 架构分层：合同/模型层、应用服务层、基础设施层、API 层、配置与环境层
3. 核心组件：Memory 服务（FastAPI/Qdrant/Neo4j）、Memorization Agent 流水线、Control Agent
4. 数据模型：`MemoryEntry`、`Edge`、`SearchFilters` 的职责与字段摘要
5. 数据流与生命周期：从输入到写入与检索的标准路径
6. API 速查：端点清单与用途（健康、搜索/时间线、写入维护、等价审核、配置管理、运维）
7. 配置与环境：YAML/JSON/`.env` 路径、加载顺序与热更新项
8. 依赖与运行环境：`pyproject.toml` 与 `Experiment/notebook_requirements.txt` 要点
9. 性能监控与可观测性：指标采集（Notebook Monitor）与 `/metrics_prom`
10. 与演示系统关系：`demo/backend/services/nb02_runner.py` 对接占位、前端展示
11. 关键代码位置索引：以 `file_path:line_number` 精准定位
12. 风险与扩展建议：端口、模型权重、外部服务连通、CPU-only 性能与扩展方向
13. 运行验证（Experiment/02）：Notebook 初始化、服务内嵌启动、流水线执行与可视化
14. 常见问题排查：端口占用、`.env` 缺失、权重下载失败、Neo4j/Qdrant 初始化
15. 术语表：核心术语快速解释（VG、ANN、等价审核、模态权重等）

## 代码引用（示例）

* `modules/memory/api/server.py:87` `create_service()`；`modules/memory/api/server.py:191` `app`

* 端点：`/health:274`、`/search:290`、`/write:364`、`/config/search/rerank:521/526` 等

* 配置加载：`modules/memory/application/config.py:26`；嵌入：`embedding_adapter.py:166`

* 存储：`infra/qdrant_store.py:17`、`infra/neo4j_store.py:8`

* 模型：`contracts/memory_models.py:8/66/79`

* 流水线：`pipeline_steps.py:110/119/434/922/1109/1260/1313/1626/1630/2638`

* Notebook 导入：`Experiment/02_System_Performance_Validation.ipynb:1389`、`2536–2597`、`9757`

## 实施步骤

* 创建 `SYSTEM_ARCHITECTURE.md` 于仓库根目录，写入上述结构内容与代码定位。

* 保持中文说明、无机密泄露、引用统一格式 `file_path:line_number`。

* 完成后不改动代码逻辑，仅新增文档。

## 验证

* 生成文件并确认存在；可按需添加目录索引与锚点。

## 需要确认

* 文件名与位置：`SYSTEM_ARCHITECTURE.md` 放置于仓库根目录是否可接受？

* 是否需要同时生成英文版或拆分为“运行指南/接口速查”两份文档？

