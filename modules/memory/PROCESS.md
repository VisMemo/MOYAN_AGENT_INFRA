# PROCESS — 搜索过滤与隔离（memory_scope）

本轮变更聚焦于在不破坏 Notebook/旧调用的前提下，引入更细粒度的隔离键：`memory_scope`（建议为“每视频稳定哈希”）。

## 设计要点
- SearchFilters 支持可选字段：`user_id`, `memory_domain`, `run_id`, `memory_scope`。
- 语义：
  - 任何过滤项“为空/未提供”均视为未启用该维度过滤（向后兼容）。
  - 每增加一个过滤项，就会“收窄”结果集（AND 语义）。
- 图扩展（Neo4j）与向量召回（Qdrant）对齐：当提供 `memory_scope` 时，两者均限定在该 scope 内。

## 实现
- Qdrant：`modules/memory/infra/qdrant_store.py` `_build_filter()` 增加 `metadata.memory_scope` 精确匹配。
- Neo4j：
  - 写节点时落库 `memory_scope` 属性。
  - `expand_neighbors()` 支持 `memory_scope` 与 `restrict_to_scope`，默认开启限制。
- MemoryService：统一把 `filters.memory_scope` 传入图扩展调用，并支持 `restrict_to_scope/allow_cross_scope` 配置。

## 测试
- `modules/memory/tests/unit/test_graph_scope_filter.py`：验证 `MemoryService.search()` 会把 `memory_scope` 传给图扩展；默认 `restrict_to_scope=True`。

## 兼容性
- 不传 `memory_scope` 时，行为完全与变更前一致；Notebook 无需修改即可运行。
- Demo Runner 会在 `probe` 后根据视频元数据稳定化 `memory_scope`，仅影响 Demo 任务的隔离，不影响 Notebook。

## 本轮新增（v2 工具与接口）

- 新增 MemoryService.timeline_summary(query?, filters?, start_time?, end_time?, max_segments, granularity, include_semantic, graph_params?, topk_per_segment, topk_search)
  - 作用：基于 episodic 命中构建“语义时序”摘要（按 timestamp 排序，按 clip 聚合），可选附加邻居信息（graph.expand）。
  - 兼容：纯新增；若上游无 episodic/timestamp/clip_id，输出空事件列表。
- 新增 HTTP 端点 /timeline_summary（modules/memory/api/server.py）
  - 请求体：TimelineSummaryBody（与服务方法参数一致；所有字段可选）
  - 返回：结构化时间线 JSON（provider/origin/segments/events/statistics/trace）。

## 单元测试

- 新增 tests/unit/test_timeline_summary.py
  - 构造向量/图桩实现，验证：
    - 能输出至少一个事件段
    - 事件描述包含命中文本
    - 附带邻居信息（如 TEMPORAL_NEXT）

## 下一步（规划）

- 增强 search v2：前端可选传 modalities/time_range/graph_params/rerank_overrides（部分已支持，文档化即可）。
- 新增工具：
  - object_search（clip_image/对象标签 + appears_in/located_in/co_occurs）
  - speech_search（ASR 文本 + said_by/occurs_at）
  - entity_event_anchor（人-事-时链路）
- 对应 HTTP 端点：/object_search、/speech_search、/entity_event_anchor。

## 新增：TKG Graph v0.1 落地记录（2025-11）

- 契约：`contracts/graph_models.py` 定义 MediaSegment/Evidence/Entity/Event/Place + GraphEdge + GraphUpsertRequest；`__all__` 导出。
- Neo4j 适配：`infra/neo4j_store.py` 增加 `_ensure_v0_schema` 约束、`upsert_graph_v0`、`query_segments_by_time`、`query_entity_timeline`，强制 tenant 过滤。
- 服务层：`application/graph_service.py` 负责校验与调用 store，封装写入/查询。
- API：`/graph/v0/upsert`、`/graph/v0/segments`、`/graph/v0/entities/{id}/timeline`，要求 `X-Tenant-ID` header，`_inject_tenant` 防跨租户。
- 配置：沿用 `memory.config.yaml` 的 Neo4j/Qdrant env；tenant 从 header 注入；后续可增加 openapi 文档。

## 2025-11-28 Graph v0.1 Event/Place 端到端验证

### 代码
- `infra/neo4j_store.py` 修正 `INVOLVES` 关系的方向（`Event -> Entity`），确保 `/graph/v0/events` 能关联实体列表。

### 测试
1. 启动隔离 Neo4j：`docker run -d --name graph_e2e_neo4j -p 8768:7687 -e NEO4J_AUTH=neo4j/password neo4j:5.23`.
2. 安装驱动并启动 Memory API：`pip install neo4j==5.23.1`，然后 `NEO4J_URI=bolt://127.0.0.1:8768 uvicorn modules.memory.api.server:app --port 8010`.
3. 使用脚本向 `/graph/v0/upsert` 写入 MediaSegment/Evidence/Entity/Event/Place 及 `SUMMARIZES/INVOLVES/OCCURS_AT` 边，随后依次调用四个查询端点，输出保存到 `/tmp/graph_e2e_results.json`。

### 观测
- `/tmp/graph_e2e_server.log` 出现 `graph.events.list`、`graph.places.list` 访问记录以及 Neo4j 生成的 WARN（缺少 `t_abs_start`）。
- 读写链路成功返回：
  - Segments：`seg_e2e_{0,1}`。
  - Timeline：`face_e2e_{0,1}` 与对应片段。
  - Events：`event_scene_e2e` 包含 `entity_person_e2e` 与 `place_lab_e2e`。
  - Places：`place_lab_e2e` 关联 `seg_e2e_0`。

### 清理
- 结束 uvicorn 进程并移除 Neo4j 容器：`docker rm -f graph_e2e_neo4j`，防止测试数据污染。
