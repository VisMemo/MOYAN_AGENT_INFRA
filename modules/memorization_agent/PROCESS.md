# PROCESS

Cycle: P0 映射与可视化修复（2025-10-24）

目的
- 修复 VG→Memory 映射阶段的临时 ID 分配错误，导致导出的 memory_graph_full.json 中仅有 3 条边（appears_in/describes/said_by 各 1 条），出现自环与边塌缩。

改动
- modules/memorization_agent/application/videograph_to_memory.py
  - 在为每个 VG 节点创建 MemoryEntry 时，立即分配稳定临时 ID（`tmp-vg-<nid>`），并写入 `node_id_to_entry_id`。
  - 移除“按 `len(entries)` 统一补位”的错误逻辑，避免所有节点映射到同一 ID（此前形成 `tmp-1611` 自环）。
  - 保留仅对非 VG 衍生结构条目（location/device/character）按索引补 ID 的逻辑。

测试
- 新增：modules/memorization_agent/tests/unit/test_videograph_mapper_edge_ids.py
  - 构造最小 VG（2 个 semantic、1 个 episodic，同一 clip），添加语义→事件连边。
  - 断言：
    - 所有 entry.id 非空且互异（稳定临时 ID 生效）。
    - edges 包含 `describes`；无自环（src_id != dst_id）。

验证建议（手动）
- 运行 Notebook 的“渲染 Memory 映射图”单元，检查 `.artifacts/visual/memory_graph_full.json`：
  - entries 数应≈ VG 节点数（经批内去重后略减）。
  - edges 数显著提升（≥ 语义节点总数；不再是 3）。
  - 边不再出现 `src_id == dst_id == tmp-<N>` 的自环。

影响评估
- 修复仅作用于可视化/映射阶段；对写入后端（step_write_memory）的 UUID 生成与 dedup 行为无破坏。
- 向后兼容：MemoryEntry/Edge 模型与 pipeline API 不变。

后续
- 若需要 `co_occurs` 边：在 mapper.map 中补全“同 clip 内 episodic 共现”生成逻辑（当前仅有注释占位）。
- 为 `export_memory_graph_json` 增加简单一致性校验（检测自环/空 id 边并统计告警）。

---

Cycle: 跨语种召回与标签对齐（2025-10-24 later)

目标
- 让 LLM/ASR 产生的句子型文本在英文/中文间具备更高的相互可匹配性，解决“中文检索命中 0”的现象。

改动
- modules/memorization_agent/config/memorization.config.yaml
  - 新增 `pipeline.semantic.bilingual_duplicate: true` 默认开启双语小规模复制（仅句子型）。
- modules/memorization_agent/application/config.py
  - `build_routing_ctx()` 透传 `pipeline.semantic` 至 `routing_ctx['semantic']`，供 `step_write_memory` 读取。

验证
- 运行完整管线后，逐词检索 `couch/tv/remote/living room/sofa` 与中文同义词，命中数与 Top-1 分数上升；
  语义描述样例打印（📝）能看到中英文混合的短句条目。

影响评估
- 双语复制仅对句子型文本生效；标签（如 person/couch）仍为单词，不产生爆炸增长；额外条目量受控。

