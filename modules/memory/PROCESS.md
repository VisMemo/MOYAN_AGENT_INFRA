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

## 1. 已完成里程碑（Graph v0.1 / v0.2）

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


---

## 2. 阶段性验收清单（v0.2 已通过）

| 验收项                     | 状态  | 完成时间    | 关键产出/修复                                                                       |
| :------------------------- | :---: | :---------- | :---------------------------------------------------------------------------------- |
| **1) 真实 Neo4j 集成回归** |   ✅   | 11-29 14:32 | 修复 `datetime` 序列化；`test_neo4j_integration.py` 全绿                            |
| **2) 事件链/因果生成**     |   ✅   | 11-29 14:42 | 实现 `build_event_relations`；`test_neo4j_event_relations.py` 全绿                  |
| **3) TimeSlice 与共现**    |   ✅   | 11-29 14:48 | 实现多粒度分桶与共现聚合；修复 Cypher 逻辑；`test_neo4j_timeslice_cooccurs.py` 全绿 |
| **4) OpenAPI/校验一致性**  |   ✅   | 11-29 15:15 | 引入 `GraphUpsertBody`；API 单测覆盖租户注入与 Auth                                 |
| **5) 生产风控与运行指南**  |   ✅   | 11-29 15:15 | 明确 Auth 配置；集成测试脚本作为上线检查表                                          |
| **6) v0.3 Schema 定义**    |   ✅   | 11-29 16:15 | `test_graph_models_v03.py` 全绿；模型契约已锁定                                     |
| **7) v0.4 身份治理初验**   |   ✅   | 11-29 17:20 | PendingEquiv 模型/约束/Store/Service/API；`test_graph_equiv_*` 单测全绿；`scripts/test_neo4j_equiv_pending.py` 集成通过，approve→EQUIV 落地 |

---

## 3. 运行/测试记录（现有脚本与单测）

### 单元测试 (Unit Tests)
| 测试文件                                                |  通过数   | 覆盖功能点                                                                                                                                                                                                                          |
| :------------------------------------------------------ | :-------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `modules/memory/tests/unit/test_graph_api_endpoints.py` | **13/13** | - **Auth**: 租户注入 (`_inject_tenant`)、Token 映射 (`token_map`)<br>- **CRUD**: Segments, Events, Places, Timeline, TimeSlices 查询接口<br>- **Admin**: `build_event_relations`, `build_timeslices`, `build_cooccurs` 接口参数透传 |
| `modules/memory/tests/unit/test_graph_v0_upsert.py`     |  **4/4**  | - **Service**: `GraphService.upsert` 逻辑校验<br>- **Payload**: 验证 `GraphUpsertRequest` 结构解析；v0.3 新节点/关系 MERGE 覆盖                                                                                                     |
| `modules/memory/tests/unit/test_timeslice_cooccurs.py`  |  **1/1**  | - **Logic**: TimeSlice 分桶算法与 Co-occurrence 聚合逻辑 (Mock Driver)                                                                                                                                                              |
| `modules/memory/tests/unit/test_graph_models_v03.py`    |  **7/7**  | - **Schema**: v0.3 新增节点 (`Utterance`, `Region`, `State`, `Knowledge`) 与 `Provenanced` 基类字段验证                                                                                                                             |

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

### v0.3 Schema Hardening（地基）
**目标**: 对齐 Ultimate Schema，引入 ASR 与空间节点。
- [ ] **存储适配 (`infra/neo4j_store.py`)**:
  - 更新 `_ensure_v0_schema` (或 v1) 增加新节点约束。
  - 适配 `upsert` 支持新节点类型。
- [ ] **验证**: 新增 `scripts/test_neo4j_utterance_spatiotemporal.py`。
  - 已新增 `scripts/test_neo4j_v03_schema.py`：覆盖 Utterance/Region/State/Knowledge 节点与 v0.3 关系（SPOKEN_BY, TEMPORALLY_CONTAINS, SPATIALLY_CONTAINS, HAS_STATE, DERIVED_FROM, EQUIV），待在真实 Neo4j 环境执行。

### v0.4 Identity Governance（秩序）
**目标**: 严格的身份管理与查询防护。
- [ ] **Entity Registry**:
  - 仅 `Person` 启用全局 ID 聚类。
  - 实现 `EQUIV_PENDING` 状态与审核 API。
- [ ] **查询防护**:
  - 强制分页 (Limit/Offset)。
  - 默认 Hop 限制 (2-3 hops)。
  - 默认 Layer 过滤 (Fact 层)。

### v0.5 Materialization & TTL（智慧）
**目标**: 成本控制与高阶推理。
- [ ] **物化门控**: 基于 `confidence` / `importance` 决定是否入图。
- [ ] **TTL 管理**: 定期清理低价值/过期节点。
- [ ] **推理支持**: 导出 `(s, r, o, t)` 视图。

### v1.0 Ultimate 目标
- 全面实现 `TKG-Graph-v1.0-Ultimate.md` 定义的所有节点、边与约束。
- 生产级风控、审计、运维工具完备。

---

## 5. 待办摘要（执行优先队列）
1. **v0.3 继续**: Neo4jStore/GraphService/OpenAPI 适配新节点/关系并给出默认阈值（top-K/TTL/importance）。
2. **身份治理准备**: 设计 Entity Registry/EQUIV_PENDING 流程与查询防护（分页/hop 限制）。
3. **集成测试扩展**: 编写并运行 ASR+空间+state/knowledge 的真实 Neo4j 集成脚本。
