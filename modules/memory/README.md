# Memory Service

职责
- 统一记忆：向量召回 + 图邻域展开 + 混合重排（向量/BM25/图/近因）。
- 写入与治理：维度校验、审计/回滚、TTL、边权衰减、批处理（可选）。
- HTTP API：/search、/write、/update、/delete、/link、/rollback 以及热配置端点。

公共 API（从 `modules.memory` 入口导入）
- 合同模型：`MemoryEntry`, `Edge`, `SearchFilters`, `SearchResult`, `Version`
- 图模型（v0.1）：`MediaSegment`, `Evidence`, `Entity`, `Event`, `Place`, `GraphEdge`, `GraphUpsertRequest`
- 核心服务：`MemoryService`；图服务：`GraphService`
- 工厂方法：`create_service()`（读取 `config/memory.config.yaml` 与环境变量）
- 配置：默认读取 `config/memory.config.yaml`；可通过 `USE_HYDRA_CONFIG=1` 启用 Hydra(OmegaConf) 组合，入口 `config/hydra/defaults.yaml → memory.yaml`，示例：
  - `USE_HYDRA_CONFIG=1 python -m modules.memory.api.server`（内部通过 Hydra compose 装载，仍返回 plain dict）
  - Python：`load_memory_config(use_hydra=True, overrides=["memory.search.ann.default_topk=20"])`

Graph v0.1（TKG-Graph-v0.1 对齐）
- 节点：MediaSegment / Evidence / Entity / Event / Place，全部带 `tenant_id`
- 边：NEXT_SEGMENT / CONTAINS_EVIDENCE / BELONGS_TO_ENTITY / SUMMARIZES / INVOLVES / OCCURS_AT
- HTTP 端点：
  - `POST /graph/v0/upsert`（写入批次，header: `X-Tenant-ID`）
  - `GET /graph/v0/segments`（按时间/模态查询片段）
  - `GET /graph/v0/entities/{id}/timeline`（实体出现轨迹）
- 详见 `modules/memory/docs/graph_v0_usage.md`（请求示例、流水线对接、脚本）。

三键契约
- `metadata.user_id[]`（强隔离）、`metadata.memory_domain`（域治理）、`metadata.run_id`（会话打包）

分层与依赖
- api → application → infra → domain → contracts（向下依赖）
- 外部仅通过包入口导入，内部结构可自由重构。

可观测性
- `/metrics_prom` 导出 Prometheus 文本指标；审计记录支持版本回滚；运行时热配置支持权重与图域参数调整。
