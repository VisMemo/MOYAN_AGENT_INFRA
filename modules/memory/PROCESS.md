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

| 验收项                     | 状态  | 完成时间    | 关键产出/修复                                                                                                                               |
| :------------------------- | :---: | :---------- | :------------------------------------------------------------------------------------------------------------------------------------------ |
| **1) 真实 Neo4j 集成回归** |   ✅   | 11-29 14:32 | 修复 `datetime` 序列化；`test_neo4j_integration.py` 全绿                                                                                    |
| **2) 事件链/因果生成**     |   ✅   | 11-29 14:42 | 实现 `build_event_relations`；`test_neo4j_event_relations.py` 全绿                                                                          |
| **3) TimeSlice 与共现**    |   ✅   | 11-29 14:48 | 实现多粒度分桶与共现聚合；修复 Cypher 逻辑；`test_neo4j_timeslice_cooccurs.py` 全绿                                                         |
| **4) OpenAPI/校验一致性**  |   ✅   | 11-29 15:15 | 引入 `GraphUpsertBody`；API 单测覆盖租户注入与 Auth                                                                                         |
| **5) 生产风控与运行指南**  |   ✅   | 11-29 15:15 | 明确 Auth 配置；集成测试脚本作为上线检查表                                                                                                  |
| **6) v0.3 Schema 定义**    |   ✅   | 11-29 16:15 | `test_graph_models_v03.py` 全绿；模型契约已锁定                                                                                             |
| **7) v0.4 身份治理初验**   |   ✅   | 11-29 17:20 | PendingEquiv 模型/约束/Store/Service/API；`test_graph_equiv_*` 单测全绿；`scripts/test_neo4j_equiv_pending.py` 集成通过，approve→EQUIV 落地 |
| **8) v0.5 物化门控/TTL/衰减 收尾**   |   ✅   | 11-30 13:10 | 门控预过滤（confidence/importance/topK）；Soft TTL 默认填充 + Neo4j/Qdrant 过滤；衰减排序可配置半衰期（`GRAPH_DECAY_HALF_LIFE_DAYS`，`memory_strength` 放大）；搜索触达节流/批量上限/可选延寿（`GRAPH_TOUCH_*`）；TTL 清理支持 dry_run，(s,r,o,t) 导出保持 rel/conf 过滤；单测 `test_graph_ttl_export_api.py`、`test_memory_touch_reinforce.py`、`test_graph_decay.py` 全绿 |

---

## 3. 运行/测试记录（现有脚本与单测）

### 单元测试 (Unit Tests)
| 测试文件                                                |  通过数   | 覆盖功能点                                                                                                                                                                                                                          |
| :------------------------------------------------------ | :-------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `modules/memory/tests/unit/test_graph_api_endpoints.py` | **13/13** | - **Auth**: 租户注入 (`_inject_tenant`)、Token 映射 (`token_map`)<br>- **CRUD**: Segments, Events, Places, Timeline, TimeSlices 查询接口<br>- **Admin**: `build_event_relations`, `build_timeslices`, `build_cooccurs` 接口参数透传 |
| `modules/memory/tests/unit/test_graph_v0_upsert.py`     |  **4/4**  | - **Service**: `GraphService.upsert` 逻辑校验<br>- **Payload**: 验证 `GraphUpsertRequest` 结构解析；v0.3 新节点/关系 MERGE 覆盖                                                                                                     |
| `modules/memory/tests/unit/test_timeslice_cooccurs.py`  |  **1/1**  | - **Logic**: TimeSlice 分桶算法与 Co-occurrence 聚合逻辑 (Mock Driver)                                                                                                                                                              |
| `modules/memory/tests/unit/test_graph_models_v03.py`    |  **7/7**  | - **Schema**: v0.3 新增节点 (`Utterance`, `Region`, `State`, `Knowledge`) 与 `Provenanced` 基类字段验证                                                                                                                             |
| `modules/memory/tests/unit/test_graph_gating.py`        |  **1/1**  | - **Gating**: 置信/重要度过滤与 top-K 关系保留（GraphService 预过滤）                                                                                                                                                               |
| `modules/memory/tests/unit/test_graph_equiv_pending.py` |  **3/3**  | - **Identity**: PendingEquiv 模型/约束/approve/reject 流程                                                                                                                                                                         |
| `modules/memory/tests/unit/test_graph_equiv_api.py`     |  **1/1**  | - **Identity API**: pending/list/approve/reject 端点（stub store）                                                                                                                                                                 |
| `modules/memory/tests/unit/test_graph_soft_ttl_filters.py` | **1/1** | - **TTL**: Neo4j 查询包含 `expires_at > datetime()` 软过滤                                                                                                                                                                          |
| `modules/memory/tests/unit/test_graph_ttl_defaults.py`    | **1/1** | - **TTL**: GraphService 填充 ttl/created_at/expires_at 默认值                                                                                                                                                                      |
| `modules/memory/tests/unit/test_graph_ttl_export_api.py`  | **1/1** | - **Admin**: TTL 清理与导出端点 stub 覆盖（含 dry_run）                                                                                                                                                                            |
| `modules/memory/tests/unit/test_graph_touch.py`           | **1/1** | - **Reinforce**: GraphService.touch 调用 store 更新 last_accessed_at/扩展过期                                                                                                                                                      |
| `modules/memory/tests/unit/test_memory_touch_reinforce.py` | **1/1** | - **Reinforce**: MemoryService 触达节流/批量上限/延寿参数过滤                                                                                                                                                                      |
| `modules/memory/tests/unit/test_graph_decay.py`            | **2/2** | - **Decay**: `GRAPH_DECAY_HALF_LIFE_DAYS` 半衰期配置生效；长半衰期降低衰减，顺序保持最近优先                                                                                                                                        |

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

### v0.6 防护与治理强化（进行中）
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
  - v0.6 新增安全护栏实现：  
      - 在 `application/config.py` 中引入硬上限常量：`SEARCH_TOPK_HARD_LIMIT`、`GRAPH_MAX_HOPS_HARD_LIMIT`、`GRAPH_NEIGHBOR_CAP_HARD_LIMIT`，并在 `get_graph_settings` 中对 YAML 中的 `max_hops`/`neighbor_cap_per_seed` 做 clamp，防止配置误设过大；  
      - 在 `application/runtime_config.py.set_graph_params` 中对运行时覆盖的 `max_hops`/`neighbor_cap_per_seed` 做同样 clamp，确保 API `/config/graph` 无法突破安全上限；  
      - 在 `MemoryService.search` 中对入参 `topk` 做硬上限裁剪（最低 1，最高 `SEARCH_TOPK_HARD_LIMIT`），避免单次查询拉取过多结果压垮下游；  
      - 新增单测 `tests/unit/test_v06_safety_limits.py` 验证 topk clamp 与 graph override clamp 行为，作为 v0.6 防护层的回归锚点。  
  - 理论对齐：新增 `docs/时空知识记忆系统构建理论/2. 规划层（How over time）/记忆检索与推理对标清单.md`，将 L1–L5 22 个检索/推理场景作为 v1.0 对标锚点；本模块 PROCESS 已引用该清单作为终态验收标准。  

### v0.7 性能与推理出口（规划中）
- 需求（What）：导出/清理性能与可靠性，推理视图缓存与指标化。
  - 导出与清理：游标批处理、防抖/重试、最小可用 buffer，支持归档策略（压缩/分卷）。
  - 推理视图：可选物化缓存（邻居/摘要），命中率/延迟指标；开关/TTL 可配。
  - 可观测：Prometheus 指标（清理/导出/触达/推理视图延迟与计数），异常日志结构化。
- 验收（How/Done）：  
  - 性能回归：小规模真实图导出/清理脚本通过，记录吞吐/延迟基线。  
  - 缓存有效性：单测/集成验证缓存命中与过期策略；开关关闭时无副作用。  
  - 指标：metrics 可被抓取，字段齐全（event/module/verb/status/latency_ms）。 

### v1.0 Ultimate 目标
- 覆盖 `TKG-Graph-v1.0-Ultimate.md` 全节点/边/约束；生产级风控、审计、运维完备；  
- 满足 `docs/时空知识记忆系统构建理论/2. 规划层（How over time）/记忆检索与推理对标清单.md` 中定义的 5 层 22 个检索/推理场景，对每一层提供端到端 Retrieval 验证（Cypher + Service/API）。

---

## 5. 待办摘要（执行优先队列）
1. **v0.6 防护**：落地默认阈值（limit/hop/fanout/rel_whitelist/min_conf/min_importance），统一配置与 OpenAPI，补充拒绝/裁剪单测与日志指标。  
2. **v0.6 集成**：真实 Neo4j + Qdrant 小图验证 hop/fanout/paging；配置热更新覆盖；Reaper/导出增加权限/dry-run 报告/归档策略。  
3. **v0.7 性能/推理**：导出游标/批处理与重试、推理视图缓存开关与 TTL、Prometheus 指标（清理/导出/触达/推理）。  
4. **v1.0 检索对标**：围绕“记忆检索与推理对标清单”补齐端到端 Retrieval 测试，用实际查询验证 5 层能力在当前 Schema/服务上的可达性与稳定性。 
