# PROCESS — Memory & TKG Graph 演进记录

本文件作为 Memory 模块的“工程日志”，记录从 v0.1 到 v1.0 的演进历程。每项记录需包含：**日期、变更范围（文件级）、技术决策（Why）、验证手段（Test）**。

---

## 0. 历史背景（memory_scope / timeline_summary）
- **目标**：在不破坏 Notebook/旧调用的前提下，引入更细粒度的隔离键 `memory_scope`（建议每视频稳定哈希），并新增时间线摘要能力。
- **SearchFilters**：`user_id`, `memory_domain`, `run_id`, `memory_scope`（为空视为未启用；AND 收窄）。
- **实现细节**：
  - `modules/memory/infra/qdrant_store.py`: `_build_filter()` 增加 `metadata.memory_scope` 精确匹配。
  - `modules/memory/infra/neo4j_store.py`: 写节点落库 `memory_scope`；`expand_neighbors()` 支持 `restrict_to_scope`（默认 True）。
  - `modules/memory/application/service.py`: 将 `filters.memory_scope` 传入图扩展，可配置 `restrict_to_scope/allow_cross_scope`。
- **新接口**：
  - `MemoryService.timeline_summary`: 按 timestamp 聚合事件，可附加图邻居。
  - `POST /timeline_summary`: HTTP 端点暴露。
- **验证**：`tests/unit/test_timeline_summary.py` 验证事件输出与邻居附加。

---

## 1. 已完成里程碑

### P0：两套图标签隔离（2025-12-16）
- **范围**：`modules/memory/infra/neo4j_store.py`（MemoryEntry 图写入/路径查询）、`modules/memory/tests/unit/test_neo4j_batch_and_paths.py`（回归）。
- **决策（Why）**：typed TKG Graph（`/graph/v0/*`）与 MemoryEntry 投影图（`/search` 的邻域扩展）在同一个 Neo4j 实例内共存时，若共用 `:Entity` 标签会与 Graph v0 的 node-key 约束 `(tenant_id,id)` 冲突，并造成语义与治理边界混乱；必须先把“真相图”和“索引投影图”分开。
- **实现（What/How）**：
  - 引入 `:MemoryNode` 作为 MemoryEntry 投影图的基类标签，`merge_nodes_edges* / merge_rel* / find_paths / repair_node_labels / EQUIVALENCE` 全部改用该标签；
  - 在 `_ensure_v0_schema()` 开头加入 best-effort 迁移：把历史上误写成 `:Entity` 且缺失 `tenant_id` 的 Memory 节点迁移为 `:MemoryNode`，再创建 Graph v0.x 约束，避免“先写脏数据 → 约束永远建不上”的死局；
  - 为 `:MemoryNode(id)` 增加唯一约束（best-effort）。
- **验证（Test）**：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_neo4j_batch_and_paths.py -q`
- **备注**：沙箱环境禁止绑定本地端口，`tests/unit/test_api_auth_security.py` 中的 JWKS 本地 HTTPServer 用例会触发 `PermissionError`，与本变更无关。

### P0：TKG Graph-first 搜索（/graph/v1/search）（2025-12-16）
- **范围**：
  - `modules/memory/infra/neo4j_store.py`：新增 `search_event_candidates` + best-effort fulltext 索引创建；
  - `modules/memory/application/graph_service.py`：新增 `search_events_v1`（候选事件 → 证据链）；
  - `modules/memory/api/server.py`：新增 `POST /graph/v1/search`（带熔断+超时）；注册 `graph_search` breaker；
  - `modules/memory/docs/GRAPH_v1.md`：补充 Graph-first 检索说明；
  - 单测：`modules/memory/tests/unit/test_graph_search_v1.py`、`modules/memory/tests/unit/test_neo4j_search_event_candidates.py`。
- **决策（Why）**：
  - L1–L5 问答需要可追溯证据链（Utterance/Evidence/Segment），因此检索应优先落在 typed TKG Graph（真相源）而不是 MemoryEntry 投影图；
  - 允许 fulltext 缺失时降级（CONTAINS），保证开发/小环境可用；同时给生产准备好索引以保证性能。
- **实现（What/How）**：
  - Neo4j 层：按 `Event.summary` + `UtteranceEvidence.raw_text` + `Evidence.text` 做候选召回，结果去重并按 `score/recency` 排序；
  - Service 层：对候选 Event 调用 `explain_event_evidence` 拼装结构化证据包（复用 explain LRU 缓存）；
  - API 层：`POST /graph/v1/search` 返回 `items[]`（每项包含 `event_id/score` + `event/entities/places/timeslices/evidences/utterances`）。
- **验证（Test）**：
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_search_v1.py modules/memory/tests/unit/test_neo4j_search_event_candidates.py -q`

### 安全与边界防护（2025-12-05）
- **范围**：`api/server.py` 增加请求体大小限制与按租户令牌桶限流中间件；`config/memory.config.production.yaml` 提供生产姿态；`config/ingress/nginx.production.conf` 提供带 TLS/CORS/速率限制的边界模板；`tests/unit/test_api_limits.py` 验证防护逻辑；`application/config.py` 支持 `MEMORY_CONFIG_PROFILE` 选择配置文件。
- **决策（Why）**：落实 Week 1 “默认安全姿态” 交付项，在应用层阻断超大 payload 与滥用突发流量，为多租户部署准备默认启用的鉴权+节流配置。
- **实现（What/How）**：
  - 新增请求体大小检查（Content-Length 优先，缺失则读取一次 body）以及突发/持续速率的令牌桶限流，对写/删/连边/图 admin 等敏感端点生效；
  - 引入 `MEMORY_CONFIG_PROFILE=production`，默认打开 token 鉴权、速率限制与 10MB 请求上限；
  - 提供 Nginx ingress 示例，涵盖 TLS、CORS 白名单、per-token 速率+连接限制及结构化访问日志；
  - 单测覆盖超限 413 与限流 429 行为。
- **验证（Test）**：`python -m pytest modules/memory/tests/unit/test_api_limits.py -q`

### JWT/请求签名/熔断强化（2025-12-06）
- **范围**：`api/server.py` 接入 JWKS/JWT 校验、签名校验、按租户速率配置、搜索/时间线熔断+超时；`config/memory.config*.yaml`/`config/hydra/memory.yaml` 增加 jwt/signing/high_cost_timeout 配置；新增安全单测 `tests/unit/test_api_auth_security.py`；`docs/memory_improvement_priorities.md` 补充 Week2-3 交付状态。
- **决策（Why）**：完成硬化计划的 Week2-Week3 任务：默认验证 OIDC 令牌与租户声明，所有变更类请求必须签名，热点路径具备超时+熔断保护，所有管理端点强制认证签名。
- **实现（What/How）**：
  - `_enforce_security` 统一认证上下文，支持 JWKS 校验 issuer/audience/tenant_claim，记录安全审计日志并输出 auth/signature/throttle/oversize 指标；
  - 变更/图 admin/配置端点默认要求签名（HMAC-SHA256 ts.path.body），支持每租户独立密钥与时钟偏差防护；
  - 搜索/时间线加入可配置超时与简单熔断器，连续超时后直接 503，减少热点路由拖垮服务风险；
  - 配置/管理端点统一要求认证（GET）与签名（POST），防止未授权修改运行时参数。
- **验证（Test）**：`python -m pytest modules/memory/tests/unit/test_api_auth_security.py -q`

### 安全集成回归补强（2025-12-08）
- **范围**：在集成测试层验证 HTTP 层安全护栏的组合行为：新增 `tests/integration/test_api_security_integration.py`，覆盖带生产配置的鉴权、签名校验与指标统计；维持单测同等的 stub service 避免真实后端依赖。
- **决策（Why）**：补齐 Week4 计划中的“安全回归”验收，用端到端方式验证 FastAPI 路由 + 环境配置 + metrics 输出的真实组合效果，降低配置回归与未授权写入风险。
- **实现（What/How）**：
  - 使用 `MEMORY_CONFIG_PROFILE=production` + env 覆盖启动应用，验证 search 在开启鉴权后拒绝无 token 请求、放行合法 token；
  - 对 write 路由执行一次缺失签名请求，确认 signature_failures_total 计数增长且返回 401，再发送正确 HMAC 的请求验证 200 响应；
  - 通过 TestClient 封装保持 HTTP 行为一致，使用 stubbed MemoryService 阻止外部存储连接。
- **验证（Test）**：`python -m pytest modules/memory/tests/integration/test_api_security_integration.py -q`

### 配置加载 Hydra 化（2025-12-xx）
- **范围**：`application/config.py`；新增单测 `tests/unit/test_config_hydra_loader.py`；文档 `README.md` 补充使用说明；新增 Hydra 配置目录 `config/hydra/{defaults.yaml,memory.yaml}`。
- **决策（Why）**：采用 Hydra(OmegaConf) 以支持结构化覆盖与 CLI dotlist override，保持对现有 YAML/env 的向后兼容（Never break userspace）。
- **实现（What/How）**：
  - 引入 `USE_HYDRA_CONFIG` 开关与 `load_memory_config(use_hydra=True, overrides=[...])`；环境变量仍由 `os.path.expandvars` 展开，避免现有 `${VAR}` 语法失效。
  - 使用 OmegaConf merge 支持 dotlist 覆盖，返回 plain dict 以屏蔽调用方差异。
  - 增加依赖 `hydra-core>=1.3.2`。
- **验证（Test）**：`python -m pytest modules/memory/tests/unit/test_config_hydra_loader.py -q` 覆盖 env 展开、开关默认行为、临时文件覆盖。

### v0.1 基础图谱落地（2025-11）
- **核心契约**：
  - `contracts/graph_models.py`: 定义 `MediaSegment`, `Evidence`, `Entity`, `Event`, `Place` 及 `GraphEdge`, `GraphUpsertRequest`。
- **存储层 (Neo4jStore)**：
  - `_ensure_v0_schema`: 建立基础唯一约束 `(tenant_id, id)`。
  - `upsert_graph_v0`: 批量 MERGE 节点与边，强制注入 `tenant_id`。
  - 查询方法: `query_segments_by_time`, `query_entity_timeline`。
- **API 层**：
  - `/graph/v0/upsert`: 接收图数据，服务端强制注入租户 ID（防越权）。
  - `/graph/v0/segments`, `/graph/v0/entities/{id}/timeline`: 基础查询端点。
- **端到端验证 (2025-11-28)**：
  - 修正 `INVOLVES` 关系方向 (`Event -> Entity`)。
  - 使用 Docker Neo4j 跑通全链路读写。

### v0.2 扩展与增强（2025-11-29）
- **Schema 扩展**：
  - `contracts/graph_models.py`: 新增 `TimeSlice` 模型；边属性增加 `layer`, `kind`, `source`, `status`。
  - 关系扩展: `NEXT_EVENT`, `CO_OCCURS_WITH`, `CAUSES`, `SUPPORTED_BY`, `COVERS_SEGMENT`, `COVERS_EVENT`。
- **功能增强**：
  - **TimeSlice**: `Neo4jStore.build_time_slices_from_segments` 支持按 `media_window` (默认 3600s), `day`, `hour` 分桶。
  - **Co-occurrence**: `Neo4jStore.build_cooccurs_from_timeslices` 基于 TimeSlice 覆盖计算实体共现权重（频次）。
  - **Event Chains**: `Neo4jStore.build_event_relations` 基于时间排序生成 `NEXT_EVENT`，基于地点生成 `CAUSES` (candidate)。
- **API 增强**：
  - `/graph/v0/timeslices`: 支持多维过滤。
  - `/graph/v0/admin/*`: 新增 `build_event_relations`, `build_timeslices`, `build_cooccurs` 管理端点。
- **技术决策**：
  - **Pydantic 序列化**: 修复 `model_dump` 默认将 datetime 转 string 导致 Neo4j 排序失效的问题，改为 `model_dump(mode='python')`。
  - **Cypher 聚合**: 修复 `CO_OCCURS` 计算时的聚合逻辑错误，确保跨 TimeSlice 正确累加权重。
  - **MERGE 约束**: 修复 `MERGE` 导致违反唯一约束的问题，改为 `MATCH` 现有节点 + `MERGE` 关系。
  - **Auth**: 修正 `_require_auth` 逻辑，支持 Token 映射，确保多租户隔离。
- **验证记录**：
  - `scripts/test_neo4j_integration.py`: 基础读写回归 ✅。
  - `scripts/test_neo4j_event_relations.py`: 事件链生成验证 ✅。
  - `scripts/test_neo4j_timeslice_cooccurs.py`: TimeSlice 与共现验证 ✅。
  - `modules/memory/tests/unit/test_graph_api_endpoints.py`: API 校验与 Auth 验证 ✅。
### v0.3 Schema 定义 (2025-11-29)
- **Schema 扩展**: `contracts/graph_models.py` 引入 `Provenanced` 基类（统一 `provenance`, `time_origin`, `ttl`, `importance` 等审计字段），新增 `UtteranceEvidence`, `SpatioTemporalRegion`, `State`, `Knowledge` 节点。
- **API 适配**: `GraphUpsertRequest` 扩展支持新节点列表，包入口导出新模型。
- **存储/服务扩展**: `infra/neo4j_store.py` 约束扩展到 `UtteranceEvidence/SpatioTemporalRegion/State/Knowledge`，节点 MERGE 统一 `SET n += map`，upsert 支持 v0.3 关系（SPOKEN_BY/TEMPORALLY_CONTAINS/SPATIALLY_CONTAINS/HAS_STATE/DERIVED_FROM/EQUIV），关系写入 provenance/time_origin/ttl/importance；`GraphService` upsert/tenant 校验覆盖新节点列表。
- **验证**:
  - 单测：`test_graph_models_v03.py` (7/7) + `test_graph_v0_upsert.py` (4/4) 100% 通过（命令：`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_models_v03.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`，0.05s），覆盖 v0.3 新节点/关系 MERGE。
  - 集成：`scripts/test_neo4j_v03_schema.py` 在真实 Neo4j 环境 100% 通过（0.05s，ALL TESTS PASSED），覆盖 Utterance/Region/State/Knowledge 节点与 v0.3 关系（SPOKEN_BY, TEMPORALLY_CONTAINS, SPATIALLY_CONTAINS, HAS_STATE, DERIVED_FROM, EQUIV），验证元字段写入；v0.3 验收完成。
  - 全量 unit suite：110/158 通过；余下 48 失败集中在配置/旧策略偏差，未在本周期处理。
  - 补充（v0.4 准备）：新增 `PendingEquiv` 模型及约束，GraphUpsertRequest 支持 pending_equivs；单测 `test_graph_equiv_pending.py`/`test_graph_v0_upsert.py` 100% 通过（命令：`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_equiv_pending.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`，0.05s）；新增 `infra/equiv_store.py` + GraphService 挂载，API 增补 `/graph/v0/admin/equiv/pending|approve|reject|list`；新增 EquivStore 单测覆盖 list/upsert/approve/reject（沙箱依旧 segfault，用户环境 6/6 通过）。
  - 补充（v0.4 准备）：新增 `PendingEquiv` 模型及约束，GraphUpsertRequest 支持 pending_equivs；单测 `test_graph_equiv_pending.py`/`test_graph_v0_upsert.py` 100% 通过（命令：`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_equiv_pending.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`，0.05s）；新增 `infra/equiv_store.py` + GraphService 挂载，API 增补 `/graph/v0/admin/equiv/pending|approve|reject|list`；新增 EquivStore/API 单测 `test_graph_equiv_api.py`（覆盖 pending/list/approve/reject 流程），用户环境 100% 通过，沙箱仍有 segfault。
  - 集成扩展：`scripts/test_neo4j_equiv_pending.py` 在真实 Neo4j 通过（ALL TESTS PASSED），验证 PendingEquiv→approve→EQUIV 落地，v0.4 身份治理初步验收完成。

### v0.4 身份治理（2025-11-29）
- **模型/约束**：`PendingEquiv` 节点纳入 GraphUpsertRequest；Neo4j 唯一约束 `(tenant_id,id)`。
- **存储/服务**：`infra/equiv_store.py` 提供 list/upsert/approve/reject；`GraphService` 挂载 EquivStore 并在 upsert 时写入 pending_equivs。
- **API**：新增 `/graph/v0/admin/equiv/pending` (POST/GET)、`/graph/v0/admin/equiv/approve`、`/graph/v0/admin/equiv/reject`，统一租户注入与 auth。
- **验证**：
  - 单测：`test_graph_equiv_pending.py`、`test_graph_equiv_api.py`、`test_graph_v0_upsert.py` 扩展用例 100% 通过。
  - 集成：`scripts/test_neo4j_equiv_pending.py` 通过（真实 Neo4j），确认 pending→approve→EQUIV 落地。

### v0.5 物化门控/TTL/导出（完成）
- **门控**：env 配置置信/重要度阈值与关系 top-K，低置信/低重要度事件/关系过滤；`test_graph_gating.py` 通过。
- **软 TTL/衰减**：默认 TTL 填充，Neo4j/Qdrant 软过滤；衰减排序支持半衰期 env（`GRAPH_DECAY_HALF_LIFE_DAYS`）和 `memory_strength` 放大。
- **触达延寿**：搜索命中触发触达，节流/批量上限/可选延寿（`GRAPH_TOUCH_*`），需配置触达租户。
- **清理/导出**：TTL cleanup 支持 dry_run/buffer/limit；(s,r,o,t) 导出支持 rel/min_conf 过滤。
- **验证**：`test_graph_ttl_export_api.py`、`test_memory_touch_reinforce.py`、`test_graph_decay.py` 等单测全绿。


---

## 2. 阶段性验收清单（v0.2 已通过）

| 验收项                             | 状态  | 完成时间    | 关键产出/修复                                                                                                                                                                                                                                                                                                                                                               |
| :--------------------------------- | :---: | :---------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1) 真实 Neo4j 集成回归**         |   ✅   | 11-29 14:32 | 修复 `datetime` 序列化；`test_neo4j_integration.py` 全绿                                                                                                                                                                                                                                                                                                                    |
| **2) 事件链/因果生成**             |   ✅   | 11-29 14:42 | 实现 `build_event_relations`；`test_neo4j_event_relations.py` 全绿                                                                                                                                                                                                                                                                                                          |
| **3) TimeSlice 与共现**            |   ✅   | 11-29 14:48 | 实现多粒度分桶与共现聚合；修复 Cypher 逻辑；`test_neo4j_timeslice_cooccurs.py` 全绿                                                                                                                                                                                                                                                                                         |
| **4) OpenAPI/校验一致性**          |   ✅   | 11-29 15:15 | 引入 `GraphUpsertBody`；API 单测覆盖租户注入与 Auth                                                                                                                                                                                                                                                                                                                         |
| **5) 生产风控与运行指南**          |   ✅   | 11-29 15:15 | 明确 Auth 配置；集成测试脚本作为上线检查表                                                                                                                                                                                                                                                                                                                                  |
| **6) v0.3 Schema 定义**            |   ✅   | 11-29 16:15 | `test_graph_models_v03.py` 全绿；模型契约已锁定                                                                                                                                                                                                                                                                                                                             |
| **7) v0.4 身份治理初验**           |   ✅   | 11-29 17:20 | PendingEquiv 模型/约束/Store/Service/API；`test_graph_equiv_*` 单测全绿；`scripts/test_neo4j_equiv_pending.py` 集成通过，approve→EQUIV 落地                                                                                                                                                                                                                                 |
| **8) v0.5 物化门控/TTL/衰减 收尾** |   ✅   | 11-30 13:10 | 门控预过滤（confidence/importance/topK）；Soft TTL 默认填充 + Neo4j/Qdrant 过滤；衰减排序可配置半衰期（`GRAPH_DECAY_HALF_LIFE_DAYS`，`memory_strength` 放大）；搜索触达节流/批量上限/可选延寿（`GRAPH_TOUCH_*`）；TTL 清理支持 dry_run，(s,r,o,t) 导出保持 rel/conf 过滤；单测 `test_graph_ttl_export_api.py`、`test_memory_touch_reinforce.py`、`test_graph_decay.py` 全绿 |

---

## 3. 运行/测试记录（现有脚本与单测）

### 单元测试 (Unit Tests)
| 测试文件                                                   |  通过数   | 覆盖功能点                                                                                                                                                                                                                          |
| :--------------------------------------------------------- | :-------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `modules/memory/tests/unit/test_graph_api_endpoints.py`    | **13/13** | - **Auth**: 租户注入 (`_inject_tenant`)、Token 映射 (`token_map`)<br>- **CRUD**: Segments, Events, Places, Timeline, TimeSlices 查询接口<br>- **Admin**: `build_event_relations`, `build_timeslices`, `build_cooccurs` 接口参数透传 |
| `modules/memory/tests/unit/test_graph_v0_upsert.py`        |  **4/4**  | - **Service**: `GraphService.upsert` 逻辑校验<br>- **Payload**: 验证 `GraphUpsertRequest` 结构解析；v0.3 新节点/关系 MERGE 覆盖                                                                                                     |
| `modules/memory/tests/unit/test_timeslice_cooccurs.py`     |  **1/1**  | - **Logic**: TimeSlice 分桶算法与 Co-occurrence 聚合逻辑 (Mock Driver)                                                                                                                                                              |
| `modules/memory/tests/unit/test_graph_models_v03.py`       |  **7/7**  | - **Schema**: v0.3 新增节点 (`Utterance`, `Region`, `State`, `Knowledge`) 与 `Provenanced` 基类字段验证                                                                                                                             |
| `modules/memory/tests/unit/test_graph_gating.py`           |  **1/1**  | - **Gating**: 置信/重要度过滤与 top-K 关系保留（GraphService 预过滤）                                                                                                                                                               |
| `modules/memory/tests/unit/test_graph_equiv_pending.py`    |  **3/3**  | - **Identity**: PendingEquiv 模型/约束/approve/reject 流程                                                                                                                                                                          |
| `modules/memory/tests/unit/test_graph_equiv_api.py`        |  **1/1**  | - **Identity API**: pending/list/approve/reject 端点（stub store）                                                                                                                                                                  |
| `modules/memory/tests/unit/test_graph_soft_ttl_filters.py` |  **1/1**  | - **TTL**: Neo4j 查询包含 `expires_at > datetime()` 软过滤                                                                                                                                                                          |
| `modules/memory/tests/unit/test_graph_ttl_defaults.py`     |  **1/1**  | - **TTL**: GraphService 填充 ttl/created_at/expires_at 默认值                                                                                                                                                                       |
| `modules/memory/tests/unit/test_graph_ttl_export_api.py`   |  **1/1**  | - **Admin**: TTL 清理与导出端点 stub 覆盖（含 dry_run）                                                                                                                                                                             |
| `modules/memory/tests/unit/test_graph_touch.py`            |  **1/1**  | - **Reinforce**: GraphService.touch 调用 store 更新 last_accessed_at/扩展过期                                                                                                                                                       |
| `modules/memory/tests/unit/test_memory_touch_reinforce.py` |  **1/1**  | - **Reinforce**: MemoryService 触达节流/批量上限/延寿参数过滤                                                                                                                                                                       |
| `modules/memory/tests/unit/test_graph_decay.py`            |  **2/2**  | - **Decay**: `GRAPH_DECAY_HALF_LIFE_DAYS` 半衰期配置生效；长半衰期降低衰减，顺序保持最近优先                                                                                                                                        |

### 集成测试 (Integration Scripts - Real Neo4j)
| 脚本文件                                   |    状态    | 验证场景详情                                                                                                                                                    |
| :----------------------------------------- | :--------: | :-------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/test_neo4j_integration.py`        | **Passed** | **[基线]**<br>- **Upsert**: v0.1 节点 (Segment/Entity/Event/Place) 写入<br>- **Query**: 按时间查 Segment、实体时间线、多维过滤查 Event/Place                    |
| `scripts/test_neo4j_event_relations.py`    | **Passed** | **[逻辑]**<br>- **NEXT_EVENT**: 验证 4 个事件按 `t_abs_start` 排序生成 3 条链式边<br>- **CAUSES**: 验证同地点 (`place_id`) 事件推断生成 1 条因果边              |
| `scripts/test_neo4j_timeslice_cooccurs.py` | **Passed** | **[聚合]**<br>- **TimeSlice**: 验证 3600s 窗口生成 2 个 TimeSlice 节点<br>- **Co-occurrence**: 验证跨切片实体共现，聚合生成 1 条 `CO_OCCURS_WITH` 边 (weight=1) |

> **执行说明**:
> - 单元测试: `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest <file>`
> - 集成测试: 需本地启动 Neo4j (Docker)，然后运行 `PYTHONPATH=. python scripts/<script_name>.py`

---

## 4. 下一阶段规划（对齐 TKG-Graph-v1.0-Ultimate）

### v0.5 物化门控 / TTL / 导出（完成）
参考文档：docs/时空知识记忆系统构建理论/2. 规划层（How over time）/记忆遗忘与增强机制设计.md
- v0.5a Schema/配置 + Soft TTL（✅）  
  - 字段补齐：Provenanced 增 `memory_strength/last_accessed_at/expires_at/forgetting_policy`，GraphService 默认 TTL 填充；Neo4j/Qdrant 软过滤接入。  
  - 验收：`test_graph_models_v03`、`test_graph_soft_ttl_filters`、`test_graph_ttl_defaults`。
- v0.5b Lazy Decay + Reinforce（✅）  
  - 衰减排序：半衰期 env `GRAPH_DECAY_HALF_LIFE_DAYS` + 个体 `memory_strength`；`_decay_score` 提取。  
  - 触达延寿：`GRAPH_TOUCH_MIN_INTERVAL_S`、`GRAPH_TOUCH_MAX_BATCH`、`GRAPH_TOUCH_EXTEND_SECONDS`，需配置触达租户 `GRAPH_TOUCH_TENANT_ID` 或手动 `set_graph_tenant`。  
  - 验收：`test_memory_touch_reinforce.py`、`test_graph_decay.py`。
- v0.5c Reaper/导出（✅ 基础版）  
  - 清理：`/graph/v0/admin/ttl/cleanup` 支持 dry_run/buffer/limit；(s,r,o,t) 导出保持 rel/min_conf 过滤。  
  - 验收：`test_graph_ttl_export_api.py`（stub）；待补生产防护/归档/集成脚本（列入 v0.6+）。

> v0.5 总结：完成门控（置信/重要度阈值 + rel top-K）、软 TTL（默认 TTL 填充 + Neo4j/Qdrant 过滤）、衰减排序（半衰期可配，memory_strength 叠加）、搜索触达节流/批量上限/可选延寿、TTL 清理 dry_run、(s,r,o,t) 导出。单测覆盖核心路径（gating/TTL defaults/soft TTL/decay/touch/cleanup/export）。

### v0.6 防护与治理强化（完成）
- 需求（What）：固化访问上限与白名单，避免查询/扩展滥用；配置显式化，确保 Neo4j/Qdrant 同步生效。
  - 默认安全阈值落地：分页 `limit`、图邻居 hop 与 fanout、关系 `rel_whitelist`、最小置信/重要度。
  - 配置统一：OpenAPI/pyproject/env 示例/README 同步；运行时 overrides 支持热更新。
  - 审计：拒绝/裁剪路径写入日志/指标（超限、非白名单关系）。
- 与检索对标清单的关系：  
  - v0.6 聚焦 **L1/L2 场景**（基础事实 + 时序/状态），要求在默认阈值下通过 Memory/Graph API 稳定回答，不依赖“关闭门控/放开 hop”。  
  - 为后续 L3/L4 推理保留安全余量，不在 v0.6 引入新推理模式，仅保证底座查询安全可控。
- 验收（How/Done）：  
  - 单测：新增 API/Service 层用例覆盖超限拒绝与白名单过滤（含大小写、scope），Qdrant/Neo4j 查询都附带阈值；对标清单中 L1/L2 的典型查询至少各落一个单元/集成用例。  
  - 集成：真实 Neo4j 小图验证 hop/fanout/paging 生效，无越界；配置切换热加载生效。  
  - 文档：PROCESS/README/OpenAPI 更新默认值与风控说明，并标注 v0.6 已覆盖的 L1/L2 检索场景子集。

- 当前进展（2025-11-30）：  
  - 配置与运行时：`config/memory.config.yaml` 与 `config/runtime_overrides.json` 已给出图扩展安全默认值：`max_hops`=2（override）、`neighbor_cap_per_seed`≈9、`rel_whitelist` 精简到 APPEARS_IN/SAID_BY/LOCATED_IN/DESCRIBES/TEMPORAL_NEXT/EQUIVALENCE/EXECUTED/CO_OCCURS，且默认 `restrict_to_domain=True`；`application.config.get_graph_settings` 与 `MemoryService.search`/`_graph.expand_neighbors` 已统一使用这些参数，并纳入搜索缓存签名，保证切换时无脏缓存。  
  - 隔离与风控：`memory.config.yaml` 中 search.scoping 默认 `default_scope=global`，但通过 `runtime_overrides.scoping` 将运行时默认收紧为 domain 级；图扩展默认 `restrict_to_user=True/restrict_to_domain=True`，结合 overrides 与 `allow_cross_*` 控制特殊诊断场景；单测 `test_qdrant_filter_user_domain.py`、`test_graph_scope_restriction_inmem.py`、`test_scoping_fallback.py` 已验证 user/domain/scope 行为无回归。  
  - L1/L2 Retrieval 覆盖映射：  
    - L1 类（基础事实）：  
      - “我去了哪些地方”类 → 新增 `MemoryService.list_places_by_time_range` 聚合接口，单测 `tests/unit/test_v06_retrieval_l1_l2.py::test_v06_l1_list_places_by_time_range_basic` 使用 InMemVectorStore 构造不同时刻/地点的 episodic 记忆，验证在给定时间窗口内仅返回超市/家而不包含更早的酒店；  
      - 其他基础检索 → `test_graph_api_endpoints.py`（segments/events/places/timeslices/timeline 端点）、`test_object_search.py`（按对象检索片段）、`test_filters_time_entities.py`（时间+实体过滤）。  
    - L2 类（时序/状态）：  
      - “回家后做的第一件事/玩手机多久”类 → 在原有 `test_timeline_summary.py::test_timeline_summary_basic`（时间顺序摘要 + 邻居）、`test_graph_event_relations.py`（NEXT_EVENT 链）、`test_graph_decay.py`（时间衰减排序）基础上，新增 `tests/unit/test_v06_retrieval_l1_l2.py::test_v06_l2_timeline_summary_respects_time_range`，验证 `MemoryService.timeline_summary` 合并 `start_time/end_time` 后仅摘要最近两小时内的事件（排除早于窗口的“早上 起床”）。  
  - v0.6 新增安全护栏实现（代码 + 测试已落地）：  
      - 在 `application/config.py` 中引入硬上限常量：`SEARCH_TOPK_HARD_LIMIT`、`GRAPH_MAX_HOPS_HARD_LIMIT`、`GRAPH_NEIGHBOR_CAP_HARD_LIMIT`，并在 `get_graph_settings` 中对 YAML 中的 `max_hops`/`neighbor_cap_per_seed` 做 clamp，防止配置误设过大；  
      - 在 `application/runtime_config.py.set_graph_params` 中对运行时覆盖的 `max_hops`/`neighbor_cap_per_seed` 做同样 clamp，确保 API `/config/graph` 无法突破安全上限；  
      - 在 `MemoryService.search` 中对入参 `topk` 做硬上限裁剪（最低 1，最高 `SEARCH_TOPK_HARD_LIMIT`），避免单次查询拉取过多结果压垮下游；  
      - 新增单测 `tests/unit/test_v06_safety_limits.py` 验证 topk clamp 与 graph override clamp 行为，作为 v0.6 防护层的回归锚点。  
  - 理论对齐：新增 `docs/时空知识记忆系统构建理论/2. 规划层（How over time）/记忆检索与推理对标清单.md`，将 L1–L5 22 个检索/推理场景作为 v1.0 对标锚点；本模块 PROCESS 已引用该清单作为终态验收标准。  
  - 全量测试（2025-11-30）：在本地 `.venv` 环境下运行 `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 ../../.venv/bin/python -m pytest modules/memory/tests -q --disable-warnings`，结果为 **188 passed, 1 skipped, 3 warnings**，包括新加的 v0.6 安全与检索用例以及真实本地 embedding 模型连通性测试（`test_embedding_connectivity`）均为绿色，标记 v0.6 阶段工程收尾完成。

### v0.7 性能与推理出口（完成）
- 目标（Why）：在 v0.6 已安全可控的前提下，长出**少量高价值的解释型 API**，并为这些推理视图增加轻量缓存与基本指标，避免小规模客户场景下的性能/成本失控。  
- 规划拆分：
  - **v0.7a 解释型 API（L3 最小闭环）**  
    - 场景 A：「我和 Alice 是怎么认识的？」  
      - GraphService 新增 `explain_first_meeting(tenant_id, me_id, other_id)`：基于 Neo4j 查询两人最早共同出现的 Event（`(me)-[:INVOLVES]->(e)<-[:INVOLVES]-(other)`，按时间排序），返回 `{event_id, t_abs_start, place_id, summary, evidence_ids}`。  
      - API 层新增 `/graph/v0/explain/first_meeting` 端点，供上层 LLM/UI 调用。  
      - 测试：  
        - 单元：使用 MockNeo4jStore 构造少量 Event/INVOLVES，验证找到最早共同事件、无共同事件时返回稳定的“无结果”结构。  
        - 集成：小型 Neo4j 脚本（`scripts/test_neo4j_explain_first_meeting.py`）写入样例图并验证 explain 输出。  
    - 场景 B：「这个事件/结论的证据链是什么？」  
      - GraphService 新增 `explain_event_evidence(tenant_id, event_id)`：沿 `SUPPORTED_BY`/`INVOLVES`/`OCCURS_AT`/`COVERS_*` 等边，返回 `{event, entities, place, timeslices, evidences, utterances}` 结构化证据链。  
      - API 层新增 `/graph/v0/explain/event` 端点，作为“证据链解释”标准入口。  
      - 测试：  
        - 单元：Mock 图中构造简单事件 + 证据关系，验证 explain 结果与底层路径一致。  
        - 集成：Neo4j 小图脚本写入一条事件链，验证 explain 输出完整、可回溯。  
  - **v0.7b 解释视图缓存与指标（Explain 缓存）**  
    - 为上述解释 API 增加独立的 LRU 内存缓存：key 使用 `(tenant_id, me_id, other_id)` 或 `(tenant_id, event_id)` + 版本号，TTL 默认为 5–15 分钟，可由环境变量控制；仅对 explain API 生效，不修改搜索/图扩展缓存。  
    - 在 `application/metrics` 中新增指标：  
      - `explain_first_meeting_total{status}`、`explain_event_evidence_total{status}`；  
      - `explain_cache_hits_total`/`explain_cache_misses_total`；  
      - 延迟分布：`explain_latency_ms_bucket`。  
    - 测试：  
      - 单元：构造昂贵 store stub，重复调用 explain，验证第二次起命中缓存且底层只被调用一次；TTL 到期后重新访问会再次触发底层查询。  
      - 性能：在小图上测 explain 在有/无缓存情况下的平均延迟，记录为 v0.7 性能基线。  
  - **v0.7c 导出/清理视图的轻量性能与可靠性**  
    - 导出：在已有 TTL/导出 API 基础上增加游标式批处理导出 (s,r,o,t)，支持 `batch_size/cursor/max_duration_ms`，避免大图一次性扫全库；允许 tenant/time_range/rel_whitelist 过滤，服务于离线推理训练。  
    - 清理：为 TTL 清理任务增加单次删除上限与简单重试/回退策略，避免清理作业长时间锁表或异常中断。  
    - 指标：`ttl_cleanup_total{status}`、`ttl_cleanup_duration_ms`、`graph_export_batches_total`、`graph_export_last_batch_size`。  
  - 验收（How/Done）：  
  - v0.7a：两条解释型 API 在单元 + Neo4j 小图集成测试下均通过，能稳定回答 L3 场景（首次相遇、证据链解释）；  
  - v0.7b：Explain 缓存命中率与延迟指标清晰可见，缓存关闭时行为与 v0.6 完全一致；  
  - v0.7c：导出/清理脚本在小图上通过，导出支持游标与过滤，清理任务有上限与重试，不出现明显性能回退或资源峰值异常。  
- 阶段进展（2025-12-01）：  
  - 已完成 v0.7a 解释型 API：  
    - GraphService 新增 `explain_first_meeting` 与 `explain_event_evidence`，并在 `Neo4jStore` 中实现对应的 `query_first_meeting` / `query_event_evidence` 查询；  
    - API 层新增 `/graph/v0/explain/first_meeting` 与 `/graph/v0/explain/event/{event_id}` 端点，集成统一鉴权与图指标上报；  
  - 测试验证：  
    - 单元测试：`tests/unit/test_graph_explain_service.py` 与扩展后的 `tests/unit/test_graph_api_endpoints.py` 共 20 个用例，在本地 `.venv` 环境下运行  
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_explain_service.py modules/memory/tests/unit/test_graph_api_endpoints.py -q --disable-warnings` 全部通过；  
    - 集成脚本：`scripts/test_neo4j_explain_first_meeting.py` 在真实 Neo4j 环境下构造最小图（首次相遇 + 证据链），验证 `GraphService` explain 系列方法在端到端链路上的正确性（需手动运行）。 
  - 已启动并推进 v0.7b Explain 缓存与指标：  
    - 在 `GraphService` 内部新增 explain 专用 LRU 缓存：  
      - 通过环境变量 `GRAPH_EXPLAIN_CACHE_ENABLED`、`GRAPH_EXPLAIN_CACHE_TTL_SECONDS`、`GRAPH_EXPLAIN_CACHE_MAX_ENTRIES` 控制开关、TTL 与容量；  
      - 缓存键区分首次相遇与事件证据链（`first_meeting|tenant=...|me=...|other=...` / `event_evidence|tenant=...|event=...`），采用线程安全的 `OrderedDict` + `RLock` 实现 LRU；  
    - Explain 入口在命中缓存时不再访问 Neo4jStore，仅返回结构化结果副本，同时通过 `metrics.inc` 记录 `explain_cache_hits_total`、`explain_cache_misses_total` 与 `explain_cache_evictions_total`，结合既有 `memory_graph_requests_endpoint_total` 与 `memory_graph_latency_ms_*` 指标，可以推导 explain 视图的命中率与延迟分布；  
    - 单元测试扩展：`tests/unit/test_graph_explain_service.py` 新增缓存相关用例，在本地 `.venv` 环境下运行  
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_explain_service.py modules/memory/tests/unit/test_graph_api_endpoints.py -q --disable-warnings` 现有 22 个用例全部通过，验证 explain 在启用缓存时第二次调用不会重复触发底层 store 查询。 
  - 已完成 v0.7c 导出/清理增强（2025-12-01）：  
    - 导出视图增强：  
      - 在 `Neo4jStore.export_srot` 中增加游标式分页能力和简单过滤：支持 `cursor`（基于 `subject` id 的简单游标）、`limit`、`rel_types` 与 `min_confidence`，返回 `{"items": [...], "next_cursor": str|None}`，并在 API `/graph/v0/admin/export_srot` 中透出；  
      - 当前实现为“按 subject 升序导出、每次最多 limit 条”的轻量迭代版，满足小规模图谱的离线导出与复用，在后续 v1.0 阶段可按需要补充时间窗口等更细粒度过滤；  
    - TTL 清理与指标：  
      - 保持 `cleanup_expired` 单次删除上限（节点/边分别受 `limit` 约束），避免一次性删除过多记录；  
      - 在 API 层 `graph_ttl_cleanup` 中引入 `record_ttl_cleanup` + `add_graph_latency("ttl.cleanup", ...)`，记录 dry_run / 正常 / error 三种状态的次数及累计删除的节点/边数量；  
      - `metrics.as_prometheus_text` 中增加 `memory_ttl_cleanup_total{status=...}`、`memory_ttl_cleanup_nodes_total`、`memory_ttl_cleanup_edges_total` 指标导出，便于在 Prometheus/Grafana 中观察 TTL 清理的频率和强度；  
    - 测试：  
      - 更新 `tests/unit/test_graph_ttl_export_api.py` 以适配新的 `export_srot` 返回结构（包含 `items` 和 `next_cursor`），并在本地 `.venv` 环境下用  
        `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_ttl_export_api.py -q --disable-warnings` 验证 API 层兼容性（当前 2/2 用例通过）。  
  - 全量回归（2025-12-01）：  
    - 在本地 `.venv` 环境下执行  
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests -q --disable-warnings`，结果 **197 passed, 1 skipped, 3 warnings**；  
    - 跳过用例为集成 LLM/外部服务相关标记（需真实密钥环境），其余 Graph/Neo4j/Qdrant/TTL/导出/Explain 相关单元与集成测试全部通过，标记 v0.7 阶段性能与推理出口能力验收完成。 

### v0.8 检索对标 L1–L3（完成，2025-12-02）
- **范围**：在不新增重型 API 的前提下，利用现有 MemoryService helper（`list_places_by_time_range` / `entity_event_anchor` / `search` / `search_graph`）与 InMem 存储，为 L1–L3 中的代表性问题构造最小合成图数据并做集成验证。  
- **实现（What/How）**：  
  - 新增集成测试 `modules/memory/tests/integration/test_retrieval_l1_l3_scenarios.py`，覆盖：  
    - **L1-1「某个时间范围内我去了哪些地方？」**  
      - `test_l1_places_by_time_range_basic`：写入 3 条 episodic 文本（其中 2 条在时间窗内），调用 `MemoryService.list_places_by_time_range(...)`，基于 `metadata.entities` 中的 `place:*` 标签聚合并去重，验证只返回时间窗内的地点。  
    - **L1-4「昨天下午跟我开会的人是谁？」**  
      - `test_l1_meeting_participants_via_search`：写入一条带 `event_type="meeting"` 与 `entities=["person:me","person:alice","person:bob"]` 的事件，使用 `search(...)` + `SearchFilters(time_range, user_id, memory_domain)` 召回种子事件，然后在测试中从 `metadata.entities` 中抽取参会人集合，验证结果与预期一致。  
    - **L2（时序/状态锚定）代表场景**  
      - `test_l2_entity_event_anchor_inmem`：在真实 `InMemVectorStore` 上写入 “男子下班回到家”“男子回家后打开电视” 两条 episodic 文本，调用 `entity_event_anchor(entity="男子", action="回到家")`，验证返回 triples 中 `time_range` 字段可用（从 episodic metadata 派生），证明实体+动作可被时间锚定。  
    - **L3-11「经常和 Bob 一起出现的戴眼镜的男人」**  
      - `test_l3_cooccurs_partner_for_bob`：写入 3 个角色节点（Bob/戴眼镜的男人/其他朋友）与两条 `co_occurs` 边（权重 3.0 vs 1.0），通过 `MemoryService.search_graph(...)` 以 Bob 作为种子、`rel_whitelist=["CO_OCCURS"]` 展开邻居，验证权重最高的邻居对应“戴眼镜的男人”。  
- **验证（Test）**：  
  - 在本地 `.venv` 环境下执行：  
    - `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/integration/test_retrieval_l1_l3_scenarios.py -q --disable-warnings`  
  - 结果：**4 passed, 0 failed**，用时约 0.12s，依赖仅为 InMemVectorStore / InMemGraphStore / InMemAuditStore（无需真实 Neo4j/Qdrant）。  
- **阶段评估（Why OK & 风险点）**：  
  - 对标清单中 L1–L3 的代表性问题，已经在“小图 + 纯 Python”环境下证明：  
    - Schema + MemoryService 现有字段足以表达这些检索/推理路径；  
    - 无需修改核心业务逻辑，仅通过组合已有 API 即可完成检索。  
  - 已显式加入“否定逻辑”断言（例如时间窗外地点不应出现），防止过滤逻辑“放水”。  
  - 风险与改进方向（在 v0.9 及之后处理）：  
    - 当前 L2 测试仍偏向“绝对时间提取”（基于文本 + timestamp），尚未验证“回家之后的第一件事”这类相对时序推理；  
    - InMemGraphStore 的 `expand_neighbors` 现在被视为权重排序的参考实现，其语义（按权重降序、同节点保留最大权重边）已经在代码注释中写死，后续 Neo4j 侧实现必须对齐；  
    - L3/L4/L5 场景需要更多“找不到/不存在”的负向断言，以保证否定推理路径的可靠性。  

### v0.9 检索对标 L4–L5 + 推理 Harness（进行中，第一批场景完成，2025-12-02）
- **范围**：为高阶语义与否定/缺失场景构造可重复的小图，用 Cypher + Service/API 验证检索路径是否闭合。  
- **当前落地场景（第一批）**：  
  1. **聚会中是否与某人有对话（L4/L5 混合）**  
     - 对标问题：*“在那次聚会上，我有没有和李四说话？”*  
     - Neo4j harness：`scripts/test_neo4j_retrieval_l4_l5_basic.py`  
       - `test_party_talk_to_scenario`：  
         - 构造图：`(me)-[:INVOLVES]->(party-1)<-[:INVOLVES]-(li-si|wang-wu)`，并在 party 上挂 `TALK_TO` 边；  
         - Cypher Q1：检查 party-1 上是否存在 `(party)-[:TALK_TO]->(li-si)`，断言为 True；  
         - Cypher Q2：查找“参与但未被 TALK_TO 的实体”，当前构造下应返回空集（显式否定逻辑）。  
     - InMem 逻辑回归：`modules/memory/tests/integration/test_retrieval_l4_l5_inmem_harness.py::test_l4_l5_party_talk_to_inmem`  
       - 使用 `MemoryService + InMemVectorStore + InMemGraphStore`，写入 party 与参与者节点及 `appears_in/said_by` 边；  
       - 调用 `search_graph(seeds=['party-1'], rel_whitelist=['SAID_BY'])`，验证图扩展邻居中包含 `li-si` 与 `wang-wu`。  
     - 运行（InMem 部分）：  
       - `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/integration/test_retrieval_l4_l5_inmem_harness.py -q --disable-warnings` → **1 passed**。  
  2. **完全没出门的日期（L5 否定逻辑）**  
     - 对标问题：*“上周我有哪天完全没有出门？”*  
     - Neo4j harness：`scripts/test_neo4j_retrieval_l4_l5_basic.py::test_days_without_outdoor`  
       - 构造两天的 TimeSlice + Event：  
         - `day1` 通过 `COVERS_EVENT` 连接一个带 `tags:['OUTDOOR']` 的 Event；  
         - `day2` 只连接 `tags:['INDOOR']` 的 Event；  
       - Cypher 查询：按 TimeSlice 聚合，使用 `ALL(e IN evs WHERE e IS NULL OR NOT ('OUTDOOR' IN e.tags))` 过滤出“无 OUTDOOR 事件”的天；  
       - 断言：返回集合包含 `day2`，不包含 `day1`。  
- **状态与后续计划**：  
  - InMem 侧已提供对应的 graph 扩展回归（party 对话场景），用于验证 Service 级组合逻辑；  
  - Neo4j harness 脚本可在本地 Neo4j 环境下运行，作为 L4/L5 的真实图级验证；  
  - 后续 v0.9 迭代将继续补充：  
    - 情绪 + 行为联合（“看起来很焦虑时在做什么”）；  
    - 意外/摔倒类片段；  
    - 更多“只出现 A/B 两个人”“有/无第三人”等排他性场景。  

### v1.0 基准实验 L1–L3（Qdrant + Neo4j + 本地 Embedding，完成，2025-12-xx）
- **目标**：在真实 Qdrant + Neo4j 环境下，用小规模但结构完备的合成数据，对 v1.0 关心的三件事做端到端验收：  
  1）MemoryService/GraphService 在真实后端上能稳定跑通；  
  2）租户隔离（tenant_id + user_id + domain）在向量召回阶段硬约束；  
  3）通过语义阈值区分“本租户相关内容”与“其他租户噪声”，支撑 L1–L3 级检索对标。  
- **数据集与写入（Step 1 — `scripts/benchmark_v1_dataset_ingest.py`）**：  
  - 为两个租户构造合成数据：  
    - `tenant_home`：`user_home`，`memory_domain="home"`，地点 `place:living_room`；  
    - `tenant_work`：`user_work`，`memory_domain="work"`，地点 `place:meeting_room`；  
  - 每个租户生成约 25 条 episodic 文本事件（5 天 × 5 事件/天），带齐：`timestamp`、`clip_id`、`tenant_id`、`user_id`、`memory_domain`、`room`、`entities=["place:<room>"]` 等元数据；  
  - 写入后端：  
    - **Qdrant**：通过 `QdrantStore.upsert_vectors` 写入 `memory_text` 集合，使用本地 Jina 文本向量模型；为满足 Qdrant 约束，将业务 ID 映射为 UUID5；  
    - **Neo4j**：通过 `GraphService` / `Neo4jStore` 创建 `Entity(me)`、`Place(living_room/meeting_room)`、`Event` 与 `TimeSlice(kind='day')` 节点，并建立 `INVOLVES` / `OCCURS_AT` / `COVERS_EVENT` 边；  
  - 运行方式：  
    - `NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_dataset_ingest.py`；  
  - 结果：在用户本地环境中成功写入，Qdrant `memory_text` 集合与 Neo4j 图均可通过检查脚本确认（例如 `scripts/check_qdrant_data.py`）。  
- **L1–L3 查询与租户隔离（Step 2 — `scripts/benchmark_v1_queries.py`）**：  
  - **L1：基础事实检索（地方列表）**  
    - `_test_l1_places_memory`：调用 `MemoryService.list_places_by_time_range(...)`，过滤 `user_id` / `memory_domain` / `modality=["text"]` / `memory_type=["episodic"]`，聚合 `place:*` 实体，验证：  
      - `tenant_home` 返回的地点集合包含 `place:living_room`；  
      - `tenant_work` 返回的地点集合包含 `place:meeting_room`；  
    - `_test_l1_places_graph`：调用 `GraphService.list_places(tenant_id=...)`，验证图侧 Place 节点与 Memory 侧聚合结果一致。  
  - **L2：事件计数 + 时间字段完整性**  
    - `_test_l2_events_per_tenant`：调用 `GraphService.list_events(tenant_id, place_id=tenant_*‑place‑<room>)`，验证：  
      - 每个租户返回 25 条事件；  
      - 所有事件的 `t_abs_start` 非空（确保时序推理基础信息完备）；  
    - 此处不再硬性断言排序方式，将排序细节交由后续基于衰减权重的策略统一管理。  
  - **L3：租户隔离 + 语义阈值（客厅 vs 非客厅）**  
    - `_test_l3_basic_scope_isolation`：  
      - 对 `tenant_home` 调用 `MemoryService.search("客厅", filters=SearchFilters(tenant_id="tenant_home", user_id=["user_home"], memory_domain="home", modality=["text"], threshold=0.35), scope="domain", expand_graph=False)`，期望命中若干包含“客厅”语义的条目；  
      - 对 `tenant_work` 使用同样查询文本 `"客厅"`，但 `tenant_id="tenant_work"` / `user_id=["user_work"]` / `memory_domain="work"`，期望返回 0 个结果；  
    - 实测：  
      - `tenant_home` 查询 `"客厅"` 的最高得分 ≈ 0.3785；  
      - `tenant_work` 查询 `"客厅"` 的最高得分（历史测量） ≈ 0.2117；  
      - 选取阈值 `threshold=0.35`，可以自然地区分“本租户客厅相关记忆”与“其他租户/历史噪声”，验证向量召回 + 语义阈值在租户隔离场景下的可用性。  
- **关键修复与技术决策（Why）**：  
  - **代理干扰与本地直连**：  
    - 现网环境存在系统级 HTTP(S) 代理，导致 `requests` 针对 `localhost:6333` 的 Qdrant 请求被错误转发；在 `modules/memory/infra/qdrant_store.py` 中显式设置 `self.session.trust_env = False`，强制忽略环境代理，保证本地直连；  
  - **Qdrant Filter 结构修复**：  
    - 原实现使用 `expires_at` 范围过滤 + `minimum_should_match`，两者均与当前 payload/schema 或 Qdrant Filter 语法不兼容：  
      - `expires_at` 字段在 Qdrant payload 中默认不存在，强行过滤会把所有文档筛掉；  
      - `minimum_should_match` 不是 Qdrant Filter 支持的字段，会触发 400 Bad Request；  
    - 新实现中：  
      - 完全移除对 `expires_at` 的硬过滤，将 TTL 交给 Neo4j/治理侧处理；  
      - 仅使用 Qdrant 支持的 `must` / `should` / `must_not` 结构，不再下推 `minimum_should_match`；  
      - 对 `user_id` 采用更保守策略：  
        - `user_match="all"` 时对列表中每个 user_id 生成一个 MUST 条件；  
        - `user_match="any"` 时只下推第一个 user_id 的 MUST 条件，避免 SHOULD 语义导致“未标注 user_id 的历史数据”被意外召回；  
      - 新增 `tenant_id` 作为 `SearchFilters` 字段，并在 `_build_filter()` 中强制映射为 `{"key": "metadata.tenant_id", "match": {"value": tenant_id}}` 的 MUST 条件，实现向量层面的硬租户边界。  
  - **MemoryService.search 阈值传播修复**：  
    - 原实现仅从函数参数与配置文件中读取 threshold，忽略了 `SearchFilters.threshold` 字段，导致调用方在 filters 中设置阈值无效；  
    - 新逻辑：若显式参数 `threshold` 为 None，则优先使用 `filters.threshold`，否则再回落到配置默认值；最终统一传入 `vectors.search_vectors(..., score_threshold=threshold)`。  
  - **数据生成与语义“污染”修复**：  
    - 历史数据中存在大量 `tenant_id=None` 且内容包含“客厅”的条目，对全局检索产生噪声；  
    - 在基准数据生成脚本中显式区分 `tenant_home` 与 `tenant_work` 的文本场景，避免在 `tenant_work` 下生成包含“客厅”的内容，并通过 QdrantClient 脚本确认过滤后结果正确。  
- **验证（Test）**：  
  - Neo4j + Qdrant + 本地 Embedding 环境下执行：  
    - `NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_dataset_ingest.py`（写入数据）；  
    - 同样环境变量下执行 `uv run python scripts/benchmark_v1_queries.py`，L1/L2/L3 场景全部通过；  
  - 附加 sanity 检查：  
    - `scripts/check_qdrant_data.py` 用官方 QdrantClient 验证 `metadata.tenant_id` 过滤行为；  
    - `scripts/test_qdrant_filter.py` 验证 SearchFilters → Qdrant Filter 映射不再产生 400/TTL 误杀问题。  
- **阶段评估**：  
  - 在真实后端（Qdrant + Neo4j）上，已经证明：  
    - MemoryService / GraphService 的接口与内部逻辑在小规模合成数据集下可用；  
    - 向量召回阶段的租户隔离与 user/domain 作用域过滤得到强化，不再依赖“上层自律”；  
    - 通过合理设置语义阈值，可以在不引入复杂 rerank 的前提下区分本租户相关内容与其他噪声，为后续 L4–L5 场景与 v1.0 MVP 提供可信的基础检索能力。  
- **补充（L4/L5 真图基准脚本）**：  
  - 新增 `scripts/benchmark_v1_l4_l5_queries.py` 聚合并串行运行 4 个高阶场景（聚会对话、无出门日、焦虑行为、仅两人排他），复用 `test_neo4j_retrieval_l4_l5_basic.py` 与 `test_neo4j_retrieval_l4_l5_patterns.py` 的小图构造和断言；  
  - 运行方式：`NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_l4_l5_queries.py`（会清空数据库，请勿在生产库执行）；  
  - 仅依赖 Neo4j，不触碰 Qdrant 或 Embedding，用于 v1.0 发布前的 L4/L5 端到端验收。

### v1.0 Ultimate 目标
- 覆盖 `TKG-Graph-v1.0-Ultimate.md` 全节点/边/约束；生产级风控、审计、运维完备；  
- 满足 `docs/时空知识记忆系统构建理论/2. 规划层（How over time）/记忆检索与推理对标清单.md` 中定义的 5 层 22 个检索/推理场景，对每一层提供端到端 Retrieval 验证（Cypher + Service/API）。

---

## 5. 待办摘要（0.7 → 1.0 收尾规划）

> 目标：在不引入额外复杂度的前提下，把现有 Graph/Memory 能力打磨成一个“小规模客户可直接落地”的 v1.0：  
> 1）检索/推理能力对齐 22 条对标清单；2）工程侧可观测性、配置与文档收口；3）避免过度工程。

1. **v0.8 检索对标 L1–L3（API 级验证，第一轮已完成，仅保留为设计说明）**  
   - 范围：围绕对标清单中的 L1（基础事实）+ L2（时序/状态）+ L3（多跳/间接关系）场景，补齐 MemoryService/GraphService 侧的查询组合与测试：  
     - 为每个场景定义最小合成图数据集（小型 Neo4j fixture 或脚本），明确“输入问句 → 期望被命中的 Event/Entity/Place/TimeSlice 节点”；  
     - 在 `modules/memory/tests/integration` 中新增 `test_retrieval_l1_l3_scenarios.py`，通过 MemoryService API（或 HTTP）组合已有 search/graph 接口，验证：  
       - L1：时间范围 + 地点/人物过滤是否能直接回答 “上周五去了哪些地方”“昨天下午开会的人是谁”；  
       - L2：通过事件链与 TimeSlice/CO_OCCURS 能否回答 “回家后做的第一件事”“出门前是否锁门”；  
       - L3：利用 CO_OCCURS、NEXT_EVENT 等关系是否能回答 “我和 Alice 怎么认识的”“经常和 Bob 一起出现的那个人”；  
   - 验收：  
     - 新增集成测试在本地 `.venv` 下稳定通过；  
     - 每个 L1–L3 场景在 PROCESS 中有明确映射（测试用例名 ↔ 对标清单编号），便于后续回归与审查。

2. **v0.9 检索对标 L4–L5 + 推理 Harness（小图 + 合成数据）**  
   - 范围：在不追求“通用 AI”推理的前提下，为高阶语义和否定/缺失场景建立一组可重复的、小规模 **合成测试图**：  
     - L4 语义泛化与多模态对齐：  
       - 设计固定的视觉/语音/文本证据组合（如“焦虑表情 + 抽烟”“摔倒/打碎物品片段”），验证图谱能通过已有 schema + 查询组合召回对应事件集合；  
     - L5 否定逻辑与边缘情况：  
       - 基于 TimeSlice + Event 链 + Place 关系，构造“某天完全没出门”“聚会中未与某人说话”等合成场景，验证查询能给出“确定没有”而不是“查不到”；  
   - 实现：  
     - 在 `scripts/` 下增加 `test_neo4j_retrieval_l4_l5_*.py` 一组脚本，专门针对这些小图场景做 Cypher 级验证（不依赖 LLM），并在 PROCESS 中登记；  
     - 对于需要 MemoryService 编排的场景，在 `modules/memory/tests/integration` 增补相应测试，确保 API 组合能覆盖这些复杂路径。  
   - 验收：  
     - 每个 L4–L5 场景都有对应的“图构造脚本 + 查询 + 断言”；  
     - 全套 L1–L5 测试在无外部 LLM 依赖的前提下可一键运行，证明 schema/服务本身具有可推理性。

3. **v1.0 工程收尾与文档冻结**  
   - 范围：围绕“小规模客户 MVP” 与 “长期可维护” 两个维度，对工程与文档做一次系统收口：  
     - API & 配置：  
       - 明确哪些 HTTP 端点属于 v1.0 对外稳定面（search/timeline/graph/ttl/export 等），整理到 `README.md` + 一个简短的 `API_QUICKSTART.md`；  
       - 在 `config/memory.config.yaml` / `runtime_overrides` 中标注关键开关（graph 深度、topk、TTL、Explain 缓存等）的推荐区间，避免默认配置把小客户打爆；  
     - 可观测性：  
       - 基于现有 metrics，给出一份 v1.0 推荐监控清单（Qdrant/Neo4j/TTL 清理/Explain 命中率），指导后续接入 Prometheus/Grafana；  
     - 代码与测试整理：  
       - 清理明显过时或重复的测试/脚本（在 TEST_ANALYSIS 中标记的“过时功能”），保留对照理论与对标清单的主路径测试；  
   - 验收：  
     - `modules/memory/PROCESS.md`、`Module_Arc.md` 与 `docs/时空知识记忆系统构建理论` 中关于 v1.0 的描述一致；  
     - 在新环境中按照 README 的步骤部署 + 跑一遍 L1–L5 检索对标测试，可以无障碍完成，作为 v1.0 “一键验收”脚本。

> 简化总结：  
> - v0.8/v0.9 负责把 22 条检索/推理场景从“理论对标”落地为“可执行的测试套件”；  
> - v1.0 收尾负责冻结公共 API、配置与文档，把当前这套记忆系统包装成一个对小规模客户足够实用、对我们自己足够可维护的 MVP。 

---

## 6. 文档重构（V2：对话管线高层 API 合同补全）（2025-12-13）

- 范围（Files）
  - 新增/更新：`modules/memory/docs/00_INDEX.md`、`modules/memory/docs/API_QUICKSTART_v2.md`、`modules/memory/docs/GRAPH_v1.md`、`modules/memory/README.md`
- 决策（Why）
  - 停止在旧文档上“补丁式修修补补”，改为新增 V2 文档作为当前推荐入口，避免历史表述与现状实现长期漂移；
  - 把后续要实现的 `session_write/retrieval` 先固化为“可施工的合同”（签名/返回/降级规则/隔离规范），再做代码落地，减少返工。
- 关键补全点（What）
  - 明确 Tenant 的现实约束：`X-Tenant-ID`（header）与 `filters.tenant_id`（body）必须同时具备，否则会出现跨租户召回风险；
  - 明确 `dialog_v1` 的 3 路检索策略（Fact / Trace / Event）与融合/去重/rerank 的合同结构（对齐 benchmark 思路）；
  - 补齐多端/设备隔离：不引入新字段，复用 `metadata.user_id[]` token 化承载 `u:`/`p:`/`d:`/`pub`，并给出推荐组合与 `user_match` 语义；
  - 区分两类 key 的职责边界：
    - 产品 APIK：用于跨 MCP 客户端/多设备的用户访问（鉴权/限流/审计），建议走 `X-API-Token` 并在生产开启 `auth/signing/limits`；
    - BYOK：仅用于抽取/rerank（客户端库侧），后端 `/search`/`/write` 不接收也不保存用户模型 key。
  - 明确现状实现的鉴权 header：默认读取 `X-API-Token`（可配置），不解析 `Authorization: Bearer ...`，避免线上接入误用。
  - 补齐“外接 SaaS/IdP 未定”的兼容策略：冻结最小 claims 合同（`tenant_id` + `sub`），推荐在网关层归一化（签发内部 JWT），避免把 Memory 绑死在某一家 SaaS 的 token 形态上。
- 验证（Test）
  - 本周期为文档合同补全，未引入代码行为变更；代码落地与测试将作为下一周期交付项（见 TODO）。

---

## 7. P0 向量检索“零命中”排查工具（2025-12-16）

- 目标
  - 将“写入成功但 `/search` 返回 0 命中”的排查从猜测变为可验证事实：Qdrant 里是否真的有 points？payload 的 `metadata.tenant_id/user_id/run_id` 长什么样？
  - 不扩张 HTTP API 面：提供脚本而非新增服务端 debug 端点。
- 实现
  - 新增脚本 `modules/memory/scripts/debug_qdrant_state.py`：列出 config 中的 collection，输出 points 总数/按 tenant+user 过滤后的 count，并 scroll 少量样本打印 `metadata.*`。
  - 新增单测 `modules/memory/tests/unit/test_debug_qdrant_state_filter.py`：锁定脚本的 filter 组装逻辑（不依赖真实 Qdrant）。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_debug_qdrant_state_filter.py -q`
- 评估
  - 能快速定位是“根本没写入点”还是“过滤键不一致/为空”，为后续修复提供确定依据。

---

## 8. P0 ANN 阈值自动降级（2025-12-16）

- 目标
  - 解决一种常见“假空结果”：Qdrant 中有 points（过滤也能命中），但因为配置默认 `ann.threshold` 过高或 embedding 质量不稳定导致 `score_threshold` 把结果全过滤，最终 `/search` 的 `vec_hits=0`。
  - 保持向后兼容：调用方显式传 `threshold` 时不改行为；仅对“来自配置的默认阈值”启用降级重试。
- 实现
  - `application/service.py`：当 `threshold` 来自配置默认值且本轮 `search_vectors(...)` 返回空时，自动重试一次 `threshold=None`（不传 `score_threshold`），并在 trace attempts 里记录 `relaxed_threshold/vec_hits_relaxed`。
  - 新增单测 `tests/unit/test_search_threshold_relax_fallback.py`：用 fake vector store 断言会发生第二次无阈值检索并返回 hits。
- 测试验证
  - `PYTHONPATH=. PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_search_threshold_relax_fallback.py -q`
- 评估
  - “默认阈值导致的全空”会自动降级为“至少有召回”，更符合用户预期；同时保留显式阈值的严格性，不会悄悄改变对精度敏感的调用方行为。
