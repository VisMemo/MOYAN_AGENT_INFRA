# PROCESS

本模块遵循“代码实现 → 测试验证 → 文档记录”的循环迭代，记录每次修改的目标、实现与验证结果。

## 2025-11-02 P0 修复：ASR/Scene/Objects 记忆丢失与误合并

- 目标
  - 保留 VideoGraph 节点 metadata（source/score/start/end 等），避免被映射阶段抹平。
  - 批内/跨批去重键纳入 `metadata.source`，防止不同来源的相同文本被合并。
  - 将 ASR 段落的时间/片段信息回填至 voice 节点，提升音频侧检索可用性。

- 代码实现
  - `application/videograph_to_memory.py`
    - 在 `VideoGraphMapper.map()` 创建 `MemoryEntry` 时，保留节点 metadata 关键字段（`timestamp/clip_id/source/score/start/end/frame_id/time_source/room/scene/device/speaker_id`），再叠加三键。
    - `merge_in_batch()` 与 `_dedup_key()` 的去重键加入 `metadata.source`。
  - `application/pipeline_steps.py`
    - `step_audio` 中基于最早 ASR 片段时间，回填 voice 节点的 `timestamp/clip_id`（保留原值优先）。

- 测试验证
  - 新增：`tests/unit/test_dedup_includes_source.py`
    - 验证相同文本但不同 `source` 的条目不会被批内合并。
  - 新增：`tests/unit/test_videograph_metadata_preserve.py`
    - 验证 `map()` 过程中保留 `source/timestamp/start/end/clip_id`。
  - 新增：`tests/unit/test_step_audio_backfill_voice.py`
    - 通过存根 `process_voices` 验证 voice 节点被回填 `timestamp/clip_id`，并派生 `ctx["asr_memories"]`。

- 评估
  - 满足阶段性目标：ASR/Scene/Objects/LLM 四类来源可同时稳定存在并可检索；ASR 文本不再被去重吞并。
  - 未改动历史合并逻辑（`merge_with_existing`）返回值签名，保持向后兼容；后续 P1 计划增加“元数据补写”能力。

- 风险与后续
  - 历史存量中缺失 `source` 的条目仍需数据修复脚本清洗（P1/P2）。
  - 可考虑引入 metadata 白名单与合并策略的 ADR，固化跨模块契约。

## 2025-11-02 P1 增强：跨批合并的元数据补写（merge_with_existing）

- 目标
  - 当新批次与历史命中同一记忆条目时，不仅折叠 id，还应补写安全元数据（如 `source/timestamp/clip_id`）以完善历史记录。

- 代码实现
  - `application/videograph_to_memory.py`
    - 新增 `VideoGraphMapper.merge_with_existing_collect_updates()`，在折叠同时收集补写补丁（白名单：`source/score/start/end/timestamp/clip_id/time_source/character_id`）。
    - 支持兼容旧索引：若 `existing_index` 键不含 `source`，尝试空 source 与旧版键形状匹配。
  - `application/pipeline_steps.py`
    - 使用上述方法先做跨批折叠并注入 `metadata_backfill` 建议到 `suggestions`；当 `merge_policy.auto_apply_update=True` 时自动调用 `adapter.update()` 应用补写。

- 测试验证
  - 新增：`tests/unit/test_mapper_merge_with_existing_updates.py`
    - 验证收集到的补写补丁包含 `source/timestamp/clip_id`，且 id 折叠正确。

- 评估
  - 跨批合并具备“补写元数据”的最小闭环能力；保持与旧索引兼容；不修改文本/三键信息，符合“Never break userspace”。

- 风险与后续
  - 批量补写可能引发写放大；已通过 `auto_apply_update` 开关控制。
  - 后续建议在服务层引入速率/配额治理以及审计采样，以保障稳定性与可观测性。

## 2025-11-02 P1.1 体验增强：为 episodic 文本补充默认 source

- 目标
  - 避免检索展示中出现 `source=unknown` 的 episodic 文本，将缺省值规范化为 `episodic`，同时兼容已有显式来源。

- 代码实现
  - `application/videograph_to_memory.py`
    - 在 `map()` 中：当节点类型为 `episodic` 且 metadata 未提供 `source` 时，默认补充 `source="episodic"`（保留显式提供的值）。

- 测试验证
  - 新增：`tests/unit/test_episodic_default_source.py`
    - 验证无 source 时默认值为 `episodic`；显式 source 时保持不变。

- 评估
  - 提升检索与 UI 展示一致性，不改变任何已有来源信息，符合兼容性要求。

## 2025-11-02 P1.2 兼容构建 existing_index + 旧数据 keywords 剥离匹配

- 目标
  - 当上游未提供 `existing_index` 但提供了 `existing_entries` 时，管道自动构建索引，用于 `metadata_backfill` 自动补写，解决“重复运行不能把 `source` 回写到旧条目”的问题。
  - 兼容旧版被 `keywords` 注入污染的 `contents`：剥离尾部关键词后参与匹配，避免由于历史内容污染导致无法定位目标条目。

- 代码实现
  - `application/pipeline_steps.py`
    - 在 `step_write_memory()` 里：
      1) 若缺失 `existing_index` 且存在 `existing_entries`，按 `(kind, modality, norm_text, memory_domain, run_id, user_id_set, source)` 构建索引；
      2) 追加兼容键：去掉 `source` 的旧键形状；
      3) 若 `metadata.keywords_injected=True` 或存在 `metadata.keywords`，从 `contents[0]` 尾部剥离关键词构造 trim 键（含/不含 source 两类）。
    - 随后调用 `VideoGraphMapper.merge_with_existing_collect_updates()` 生成 `metadata_backfill` 建议；当 `merge_policy.auto_apply_update=True` 时自动调用 `adapter.update()` 应用补写。

- 测试验证
  - 新增：`tests/unit/test_pipeline_existing_index_backfill.py`
    - 构造历史条目 `contents='hello world kitchen long_shot'` 且 `keywords_injected=True`，新批有 ASR `text='hello world'`；验证自动补写将 `source='asr'`、`timestamp/clip_id` 回填到历史条目，且无需上游提供 `existing_index`。

- 评估
  - 解决“重复运行无法写入 `metadata.source`”的核心矛盾：新条目因跨批折叠被丢弃，但历史条目得到补写，从而不破坏用户空间且不产生重复数据。
  - 保持默认安全：仅在设置 `merge_policy.auto_apply_update=True` 时执行自动补写写入。

## 2025-11-02 P1.3 默认开启 metadata_backfill 自动应用（安全白名单）

- 目标
  - 进一步降低部署摩擦：即便未显式配置 `merge_policy.auto_apply_update`，针对“元数据补写（metadata_backfill）”的 UPDATE 也会自动应用（仅白名单字段），确保 `source/timestamp/clip_id/...` 能被回填到历史条目，从而让 `filters.source` 立刻可用。

- 代码实现
  - `application/pipeline_steps.py`
    - 新增 `auto_apply_backfill`，默认值 True。
    - 在“写后补丁应用”阶段，对 `reason == 'metadata_backfill'` 的 UPDATE，条件改为 `(auto_apply_update) or (auto_apply_backfill)`。

- 测试验证
  - 更新：`tests/unit/test_pipeline_existing_index_backfill.py`
    - 在 `merge_policy` 为空的情况下，验证仍自动调用 `adapter.update()` 补写 `source='asr'` 与时间字段。

- 评估
  - 保留“Never break userspace”：只补写白名单元数据，不改变文本内容与三键；其他类型 UPDATE（如 LLM 合并）仍受 `auto_apply_update` 控制。
