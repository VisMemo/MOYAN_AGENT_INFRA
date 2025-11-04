# PROCESS

Cycle: 检索零命中与图扩展兜底修复（2025-10-24）

目标
- 当向量召回为 0 时，提供 BM25 兜底与图直查的种子来源，避免“全 0 命中 → 无法扩展邻居”的空结果。
- 补充检索 trace：输出每次作用域尝试的 vec_hits，便于排障。

改动
- modules/memory/infra/qdrant_store.py
  - 新增 `fetch_text_corpus(filters, limit)`：使用 Qdrant `/points/scroll` 拉取文本语料（带 payload），供 BM25 兜底语料使用。
- modules/memory/application/service.py
  - `search()`：
    - 记录每个作用域尝试的 `vec_hits` 到 trace.attempts。
    - 若 `vec_results` 为空，调用向量库 `fetch_text_corpus` 构造 BM25 语料，进行 BM25-only 召回与后续图扩展。

验证
- Notebook 单元格七：
  - 观察 `attempts` 中 `vec_hits` 不再为 None；在 vec=0 时，仍会得到 BM25 命中与（可选）图扩展邻居。
- 性能：scroll 仅在 vec=0 且文本集合存在时触发，limit 默认 ≤ max(64, topk*4)。

影响评估
- 向后兼容：不改变现有 API；仅在 vec=0 情况下多一次轻量 scroll 与本地 BM25 计算。
- 可靠性：若 Qdrant scroll 不可用，兜底逻辑安全返回空列表，不影响流程。

后续
- 结合 seeds-based `search_graph`，在 Notebook 的 graph_search_validation 中优先使用“写后种子”直查。

---

Cycle: 低召回与ANN模态混入治理（2025-10-24 later)

目标
- 消除运行时覆盖造成的跨模态检索（image/audio）噪声与 400 报错，恢复 text-only 默认诊断行为。
- 提升向量分在重排中的占比，避免在句子稀疏时被图/BM25 稀释。

改动
- modules/memory/config/runtime_overrides.json
  - ann.default_modalities: 改为 ["text"]，并显式 default_all_modalities=false，避免无意包含 image/audio。
  - rerank 覆盖：alpha_vector=0.6, beta_bm25=0.3, gamma_graph=0.1（更偏向向量）。

验证
- Notebook 诊断（逐词检索对比）：不再出现 audio 模态 400，命中来自 text 集合；Top-1/Top-3 稳定上升。

影响评估
- 覆盖仅作用于本地 runtime 覆盖文件；YAML 默认保持不变。服务启动时会加载覆盖。

---

Cycle: 统一映射链路与移除 ETL 旧回退（2025-11-03）

目标
- 仅保留 VideoGraphMapper 的单一路径，彻底移除 ETL 的 legacy 回退，降低分歧与调试成本。
- 在 Mapper 层提供 `TEMPORAL_NEXT` 的 timestamp 降级策略，以提升在缺省输入下的可用性。

改动
- modules/memory/etl/pkl_to_db.py
  - 删除 `if not entries and not rels:` 的旧版映射回退逻辑；当 Mapper 不可用或返回空 entries 时直接抛出 `RuntimeError`。
  - `dry_run` 模式保持可用，仅报告条目与关系数量。
- modules/memorization_agent/application/videograph_to_memory.py（配套）
  - 同步引入 `TEMPORAL_NEXT` 降级策略（同 clip、按 timestamp 排序）以增强鲁棒性。

验证
- 新增：`modules/memory/tests/unit/test_etl_no_legacy_fallback.py`
  - 将 `VideoGraphMapper` 置为 None，`run(..., dry_run=True)` 预期抛出 `RuntimeError`，证明 legacy 回退已移除。
- 参见记忆模块对应 PROCESS（memorization_agent）关于 Mapper 降级策略的单测。
 - 测试通过：`pytest modules/memory/tests/unit/test_etl_no_legacy_fallback.py::test_etl_raises_when_mapper_absent -q` 通过。

影响评估
- 向后兼容：废弃路径原本就导致数据契约不一致（缺失三键/时序），移除后整体一致性与可观测性提升；对依赖旧路径的历史导入需改造或补充三键。
- 风险可控：失败即显式报错，不会产生“半规范化”的脏数据。

---

Cycle: 标签修复与一次性回填（2025-11-03）

目标
- 解决历史与运行时通过 `merge_rel` 创建的节点仅有 `Entity` 标签的问题；
- 在不依赖 `merge_nodes_edges` 的情况下，按 `kind/modality` 自动补齐 `Episodic/Image/Voice/Semantic/Structured` 标签。

改动
- modules/memory/infra/neo4j_store.py
  - 在 `merge_rel()` 中追加标签回填逻辑：通过 `FOREACH ... CASE WHEN` 在源/目标节点上条件性 `SET` 具体类型标签；
  - 新增 `_label_from_props(kind, modality)` 纯函数，提供可测试的映射策略。
- modules/memory/scripts/backfill_labels.py
  - 新增脚本：读取 `memory.config.yaml` 连接 Neo4j，执行五条 `MATCH ... SET` 语句为全量节点补齐标签；支持 `--dry-run`。

验证
- 新增：`modules/memory/tests/unit/test_label_mapping_helper.py`
  - 验证 `_label_from_props()` 对 (kind, modality) 的映射为期望的标签；
  - 测试通过：`pytest modules/memory/tests/unit/test_label_mapping_helper.py::test_label_from_props_mapping -q` 通过。

评估
- 运行期：`merge_rel` 路径不再产生“只有 Entity 标签”的节点；
- 存量：可通过脚本一次性补齐标签；
- 向后兼容：不修改现有属性与关系，仅增加缺失的标签。

---

Cycle: 连接泄漏修复与统一生命周期（2025-11-03）

目标
- 为后端存储提供受控的资源生命周期，避免长时间运行中的连接句柄泄漏。

改动
- modules/memory/infra/neo4j_store.py
  - 新增 `close()/__enter__/__exit__`，在 `close()` 中调用底层 driver.close()；新增 `_closed` 标志。
- modules/memory/infra/qdrant_store.py
  - 新增 `close()/__enter__/__exit__`，在 `close()` 中关闭 `requests.Session()`；新增 `_closed` 标志。
- modules/memory/application/service.py
  - 新增 `close()/__enter__/__exit__`，向下游存储与审计统一传播 `close()`。

验证
- 新增：`modules/memory/tests/unit/test_store_lifecycle_close.py`
  - 覆盖 QdrantStore/Neo4jStore 的关闭标志与幂等性，验证 MemoryService 级联关闭。
  - 测试结果：`pytest -q modules/memory/tests/unit/test_store_lifecycle_close.py` → 3 passed

评估
- 向后兼容：仅新增接口，不改变原有行为；未强制调用 close() 的现有代码仍可运行。
- 风险低：多次调用 close() 为幂等；未引入外部依赖。

---

Cycle: 批处理内存护栏与分片写入（2025-11-03）

目标
- 避免大批写入造成的内存峰值与后端压力；对超大批量写入（>万级）提供分片 flush 与水位控制。

改动
- modules/memory/application/service.py
  - 新增批处理护栏参数（带默认值，可从 YAML 扩展读取）：
    - `_batch_max_bytes`（默认 8MB）
    - `_batch_flush_chunk_items`（默认 512）
    - `_batch_flush_chunk_bytes`（默认 2MB）
    - `_batch_max_pending`（默认 10000）
  - `enqueue_write()` 按条数/字节阈值触发自动 flush；估算条目近似大小，避免 OOM。
  - `write()` 对向量与图写入按 chunk 分片，降低后端压力；边写入优先使用批量 API（如 `merge_nodes_edges_batch`）。

测试
- 新增：`modules/memory/tests/unit/test_write_batch_guards.py`
  - `test_write_is_chunked_by_items`：25 条记录 → 分片为 [10,10,5] 写入。
  - `test_enqueue_flush_on_bytes_threshold`：通过缩小 `_batch_max_bytes` 验证按字节阈值触发 flush。
  - 运行结果：`pytest -q modules/memory/tests/unit/test_write_batch_guards.py` → 2 passed

评估
- 向后兼容：默认行为保持；仅当启用批处理或设置小阈值时生效。
- 风险低：估算大小属近似值，仅用于触发阈值；真实写入仍走分片路径。

配置备注
- 可在 `memory.config.yaml` → `memory.write.batch` 中（可选）添加：
  - `max_bytes`, `flush_chunk_items`, `flush_chunk_bytes`, `max_pending`
  用于覆盖默认护栏参数。

---

Cycle: 异常显式化与日志（2025-11-03）

目标
- 下游适配器错误不再静默：Qdrant/Neo4j 在失败时输出结构化日志（同时输出 root 兜底日志），必要处 fail-fast，其余保持降级兼容。

改动
- modules/memory/infra/qdrant_store.py
  - upsert 失败：`qdrant.upsert.error`（模块+root），随后抛出 RuntimeError（保留失败语义）。
  - search 重试耗尽：`qdrant.search.error`（模块+root），降级返回空列表。
  - search 非 2xx：`qdrant.search.http_error`（模块+root）。
  - scroll（fetch_text_corpus）异常：`qdrant.scroll.error`；HTTP 非 2xx：`qdrant.scroll.http_error`（均模块+root）。
- modules/memory/infra/neo4j_store.py
  - merge_nodes_edges/merge_rel 异常：无条件输出 root 纯文本日志（`neo4j.merge_nodes_edges.error` / `neo4j.merge_rel.error`），并尽力输出结构化模块日志；维持熔断计数/窗口。
  - 当本次没有任何有效写操作（entries 无 id 且无 edges）时，追加最小 `RETURN 1` 探活，确保坏会话显性化。

测试
- 新增：`modules/memory/tests/unit/test_qdrant_logging.py`（upsert/search） → 2 passed
- 新增：`modules/memory/tests/unit/test_qdrant_scroll_logging.py`（scroll） → 2 passed
- 新增：`modules/memory/tests/unit/test_neo4j_logging.py` → 1 passed

评估
- 向后兼容：仅新增日志与最小探活；失败行为与降级语义保持一致。

---

Cycle: 运行时配置并发安全验证（2025-11-03）

目标
- 验证 `runtime_config` 在多线程下的 set/get 原子性与类型稳定性，避免“半写入”导致的读到不完整或混合的结构。

改动
- 新增单测：`modules/memory/tests/unit/test_runtime_config_thread_safety.py`
  - 多线程并发 set_rerank_weights / get_rerank_weights_override：断言键集合为允许子集、值类型为 float。
  - 多线程 set_graph_params / get_graph_params_override：断言 `max_hops/neighbor_cap_per_seed` 为 int、布尔开关为 bool。

验证
- 结果：2 passed（无异常与类型不稳定情况）。

评估
- 现有 RLock 机制能满足“原子替换”语义与类型稳定性需求；调用侧无需额外加锁。
