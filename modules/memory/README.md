# Memory Service

职责
- 统一记忆：向量召回 + 图邻域展开 + 混合重排（向量/BM25/图/近因）。
- 写入与治理：维度校验、审计/回滚、TTL、边权衰减、批处理（可选）。
- HTTP API：/search、/write、/update、/delete、/link、/rollback 以及热配置端点。

公共 API（从 `modules.memory` 入口导入）
- 合同模型：`MemoryEntry`, `Edge`, `SearchFilters`, `SearchResult`, `Version`
- 核心服务：`MemoryService`
- 工厂方法：`create_service()`（读取 `config/memory.config.yaml` 与环境变量）

三键契约
- `metadata.user_id[]`（强隔离）、`metadata.memory_domain`（域治理）、`metadata.run_id`（会话打包）

分层与依赖
- api → application → infra → domain → contracts（向下依赖）
- 外部仅通过包入口导入，内部结构可自由重构。

可观测性
- `/metrics_prom` 导出 Prometheus 文本指标；审计记录支持版本回滚；运行时热配置支持权重与图域参数调整。

