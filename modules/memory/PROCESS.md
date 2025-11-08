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
