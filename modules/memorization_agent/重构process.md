# Memorization Agent 重构方案与计划（Qian Xuesen 系统工程）

版本：v0（提案，待确认）
作者：架构复盘（Linus 视角）
状态：草案（不改动现有公共 API；待确认后进入 TODO/实现阶段）

---

## 1) 背景与目标（Top-Level Mission）

我们要把“视频→记忆图谱”的管线，从“时间链表”提升为“可检索、可推理、可维护的网状知识图”。在不破坏现有公共 API 的前提下，以“检测/跟踪为底座 + VLM 负责语义关系补强”的混合方案，系统性解决以下核心问题：

- 身份持久化：跨帧/跨段同一人物/物体的稳定 ID（可合并、可去重、可回放）。
- 向量与检索：人/物/语音保留可复用的 embedding，支持后续召回与相似度搜索。
- 成本与时延：帧/段/提示的预算与复用（降 token / 降延迟），满足 SLO。
- 确定性与可观测：阈值可控、回归可测、A/B 可评估（指标、采样日志、可回滚）。
- 时间/位置对齐：关系边能精确落到“哪段 episodic、哪一帧/区间”。

不变承诺（Never Break Userspace）：
- 仅从 `modules.memorization_agent` 包入口对外；公共 API（Orchestrator、Pipeline 步骤名、配置键）保持兼容。
- 增量特性通过配置/插件开启；默认行为与旧版一致或更安全。

---

## 2) 目标架构（System Blueprint）

混合范式：Detection/Tracking/Base → VideoGraph（可向量/可追踪）→ VLM 结构化关系补强 → Mapper → Memory。

- Base（ops）：
  - 人脸：已有（提纯阈值与分段覆盖策略需修正）。
  - 物体/场景/OCR：新增为可插拔 operator（YOLO/GDINO/Scene/OCR）。
  - 语音：可选 diarization + speaker embedding（统一为 List[float]；时间对齐到分段）。
- Application：
  - step_vision 聚合多算子结果，落 VG：
    - 人脸：img 节点（已有）。
    - 物体/场景/OCR：semantic 文本节点（clip_id/timestamp 对齐）。
  - step_fusion：
    - 每段生成 episodic 节点；把人脸/语音/物体按时间命中连到 episodic。
  - step_semantic_enhance（VLM）：
    - 在 allowed_tags 白名单（face_i/voice_j/object_k）约束下，生成结构化 JSON：objects + relations。
    - relations 先落为 semantic 文本并连 describes（可选：启用 typed-edge 存储）。
  - Mapper：
    - 基本边：appears_in/said_by/temporal_next/describes/located_in/co_occurs。
    - 可选扩展：当 VG 持有 typed edges 时，直出 holds/uses/gives/near 等 rel_type。
- Observability：
  - 结构化指标：覆盖率（appears_in/said_by/objects/relations）、失败率、延迟直方图、token/帧预算。
  - 采样日志：输入上下文、被采纳关系、丢弃原因、置信度分布。

---

## 3) 分阶段里程碑（Milestones）

说明：每一阶段严格遵循“实现→测试→文档”的闭环；不改公共 API；默认关闭新特性，逐步灰度。

### P0 基线修复与可观测（Correctness & Observability）
- 目标：从“时间链表”恢复为“可连通网”。
- 主要改动（不破坏 API）：
  - 对齐 co_occurs 时间窗与分段粒度（time_window_s ≥ slice_duration，或 slice_duration 降到 5–10s）。
  - step_fusion：按时间覆盖把人脸链接到每个分段 episodic（去除“全局 Top-K 截断”带来的稀疏）。
  - 语音向量统一：voice embedding 用 List[float] 或在 VG 相似度处统一解包 bytes → float32；（为后续 said_by 铺路）。
  - 指标：appears_in 覆盖率、co_occurs 边数、分段数、算子失败率、总体延迟。
- 验收（必须全部满足）：
  - 实验视频中：episodic 同段连上人脸（覆盖率≥80%）；co_occurs > 0；总体 OK。
  - 现有单测不回退；新增 2–3 个覆盖率/延迟指标断言。
  - 采样日志可追溯：失败原因可见。

### P1 物体/场景/OCR 接入（Objects/Scene/OCR Operators）
- 目标：让“沙发/茶几/遥控器/零食”等节点出现，并与分段建立 describes。
- 主要改动：
  - operator 插件：`objects`/`scene`/`ocr` 返回结构化检测结果（标签、分数、片段时间/帧）。
  - step_vision：将其落为 VG semantic 文本节点（带 clip_id/timestamp）。
  - Mapper：自动生成 semantic→episodic 的 describes；可选 located_in（根据场景/房间）。
- 验收：
  - 实验视频：出现 sofa/remote/popcorn 等节点（阈值可控）；每个分段至少 1 个物体被挂接或被过滤但有日志。
  - 指标：objects per segment、describes 边数、误检/过滤比例。

### P2 VLM 结构化关系补强（Relations via VLM, Guarded）
- 目标：在人/物锚点存在的前提下，用 VLM 提供“人—物—动作”关系，低幻觉、可审计。
- 主要改动：
  - LLMProvider.generate_structured v2：
    - 入参：允许携带 allowed_tags（face/voice/object）、tag_summaries、片段样本文本、少量帧附件（受预算控制）。
    - 出参 schema：
      ```json
      {
        "objects": [{"tag": "object_12", "name": "remote", "clip": 0, "ts": 12.3, "conf": 0.92}],
        "relations": [{"src": "face_3", "rel": "hands", "dst": "object_12", "ts": 12.4, "conf": 0.88}]
      }
      ```
    - 约束：只允许 allowed_tags，置信度阈值 + 最大条目数 + 文本截断；失败回退为空。
  - 写回策略：
    - 保守路径：relations 作为 semantic 文本节点写入 VG，并连 describes 到对应 episodic。
    - 可选：若开启 `typed_edges=true`，将关系落为 VG typed edges 并由 Mapper 直出新 rel_type（holds/uses/gives/near）。
- 验收：
  - 幻觉率（非白名单标签）< 2%；被采纳关系 ≥ 3/分钟（实验视频）；采样日志含拒绝原因分布。
  - 回归稳定：同素材多次运行，关系方差在阈内（定义统计指标）。

### P3 身份持久化与检索（Identity & Search Robustness）
- 目标：跨段/跨批的人/物体 ID 稳定与可合并；向量一致性与去重可靠。
- 主要改动：
  - 人脸：分段内 Top-1/Top-2 选取 + 全局合并策略（已存在逻辑改为“分段覆盖优先”）。
  - 物体：提供最小跟踪/IOU 合并（可选），同标签+邻近时间/空间折叠到稳定 object_k。
  - 语音：向量维度与类型一致；said_by 时间对齐到 episodic；
  - Memory 写入：merge_in_batch/dedup_key 扩展到 objects/relations；提供 existing_index 折叠样例。
- 验收：
  - 同一人物/物体跨 3 个以上分段仍保持同 ID（≥90%）；
  - 搜索侧（下游）可用：图像/音频向量在 Memory 里可被检索（已有测试扩展）。

### P4 成本与时延（Performance & Cost Controls）
- 目标：把预算纳入“第一性原理”，在配置层可控且可观测。
- 主要改动：
  - 帧预算：抽帧 fps、最大帧总数、分段长度上限、对象检测的 top-k 限制。
  - VLM 预算：最大 tokens、最多帧附件、关系上限、失败退避与重试次数上限。
  - 缓存：中间产物（faces.json/audios.json/objects.json）与 VLM 响应按 clip_id+ts 归档；
  - 指标：帧数/token/算子时延柱状分布 + P50/P90/P99；
- 验收：
  - 在实验视频上，总延迟下降 X%（给定基线）；token 使用 ≤ 配额；无 OOM；
  - SLA：单视频处理完成率 ≥ 99%。

### P5 运行/运维与 E2E（Ops & E2E）
- 目标：可视可控、易于迭代；watcher 与管线协作更稳。
- 主要改动：
  - /metrics_prom 增补分布指标；/config/co_occurs 已有，补 /pipeline/config 只读快照。
  - scripts：A/B 实验脚本（有/无 VLM、有/无 objects）。
  - 文档：README 与 Config Guide 更新；操作/调参建议；故障排查。
- 验收：
  - 一键跑通 e2e_minimal_demo（含 objects + 关系）；
  - 观察端到端指标齐备；

---

## 4) 循环流程（每阶段必做）

1) 代码实现
- 仅在模块内部改动；新增能力以 operator/开关注入；不改包入口签名。

2) 测试验证
- 单元：映射/合并/时间对齐/白名单/置信度/截断/去重；
- 集成：实验视频 A/B；
- 属性测试（边界）：序列化/向量维度/时间窗/分段；

3) 文档记录
- 在本文件更新“阶段记录”；
- 更新模块 README/Config Guide/USAGE；
- 采样日志样例与指标截图；

---

## 5) 数据契约与接口（提案，默认不破坏现有）

### 5.1 VLM 结构化输出（提案）
```json
{
  "objects": [
    { "tag": "object_12", "name": "remote", "clip": 0, "ts": 12.3, "conf": 0.92 }
  ],
  "relations": [
    { "src": "face_3", "rel": "hands", "dst": "object_12", "ts": 12.4, "conf": 0.88 }
  ]
}
```
- 约束：
  - `src/dst` 必须落入 allowed_tags（face_i/voice_j/object_k），否则丢弃；
  - `conf` 低于阈值丢弃；最大数量限制；ts 可选（用于最近邻分段挂接）。

### 5.2 VG 关系落地（两种路径）
- 保守（默认）：relations 作为 semantic 文本节点 + describes 到 episodic。
- 扩展（开关）：VG 引入可选“带类型的边”（edge_attrs：rel_type/weight/metadata），Mapper 直出 holds/uses/gives/near。

### 5.3 配置键（新增提案，默认关闭）
- `pipeline.objects.enabled`/`scene.enabled`/`ocr.enabled`（布尔）
- `pipeline.vlm_relations.enabled`（布尔）；`max_relations_per_clip`、`min_conf`、`attach_frames`、`max_tokens`
- `pipeline.slice.slice_duration` 与 `co_occurs.time_window_s` 的对齐说明（建议 ≥）

---

## 6) 观测指标（Metrics）

- Coverage：
  - `appears_in_coverage = (#分段连接到≥1人脸) / (#分段)`
  - `objects_per_segment`、`relations_per_min`、`said_by_per_segment`
- Errors：算子失败/重试/熔断；VLM 拒绝率/幻觉率（非白名单标签占比）。
- Latency/Cost：step 与总时延直方图；token 使用；缓存命中率。
- 采样日志：被采纳/被丢弃关系，原因（低置信/越权/无锚点/超预算）。

---

## 7) 风险与缓解（Key Risks & Mitigations）

- 幻觉与不稳定：白名单/阈值/数量上限 + 失败回退；A/B 与采样日志保真。
- 成本爆炸：帧/tokens/关系数量硬上限；缓存与重用；速率限制。
- 身份漂移：分段优先覆盖 + 全局合并；物体启用轻跟踪/IOU 折叠；语音对齐。
- 位置/时间偏差：所有节点与关系必须标注 clip_id/timestamp，可视化与日志强制输出。
- 兼容性：默认关闭新能力；变更仅在模块内；导出 API 不变。

---

## 8) 验收门槛（Per-Phase Exit Criteria）

- P0：appears_in 覆盖≥80%，co_occurs>0；无回退；新增指标可见。
- P1：objects 成功挂接，describes>0；误检过滤与日志完整。
- P2：VLM 关系被采纳率达标，幻觉率<2%，重复运行稳定；
- P3：跨段 ID 稳定≥90%，向量检索可用；
- P4：延迟与 token 预算在阈内；无 OOM；
- P5：E2E 脚本一键验证，运营面板数据齐全。

---

## 9) 阶段记录（执行后逐次补充）

> 本节在每个阶段完成后更新，包含：变更摘要、关键参数、测试结果、指标截图、风险评估与是否达成阶段目标。

- P0（进行中）：
  - 代码实现：
    - 图存储修复：Neo4j 写边统一使用大写白名单关系（APPEARS_IN/SAID_BY/…），读侧白名单一律 upper()，批量写入路径与单写路径一致使用规范化，避免关系类型大小写不一致导致图扩展为 0（infra/neo4j_store.py）。
    - 服务层安全：/link 关系白名单校验改为大小写不敏感（application/service.py）。
    - 取消 face_processing 的“全局 Top-K 截断”，避免分段覆盖被削弱（ops/face_processing.py）。
    - 在 step_probe 注入 processing_config；配置新增 slice_duration=8.0（pipeline_steps.py、config/processing_config.json）。
    - 统一语音向量：normalize bytes→List[float]；并在 VideoGraph 相似度中解码 bytes（ops/voice_processing.py、ops/videograph.py）。
    - 增加基础指标计数（episodic_nodes_total、face_links_total）。
    - 在 step_fusion 按时间区间把 voice 节点挂接到 episodic（为 said_by 铺路），并计数 voice_links 指标（application/pipeline_steps.py）。
  - 测试验证：
    - 新增自检：Notebook 中的“写边自证”单元可通过 /write + /link 写入小图并 expand 验证 1 跳邻居。
    - 新增 test_videograph_voice_bytes_similarity：验证 bytes 向量能正确匹配。
    - 新增 test_processing_config_slice_duration：验证 processing_config 含 slice_duration 且有效。
    - 新增 test_step_fusion_said_by_mapping：验证在已存在 voice 节点的情况下，step_fusion 会产生指向 voice 的边（后续映射为 said_by）。
    - 结果：本轮单测通过（4 passed）。
  - 文档：本记录更新；未改公共 API。
  - 预期影响：
    - 分段级 appears_in 覆盖率显著提升（由取消全局截断带来）。
    - co_occurs 通过缩短分段或增大窗口可显著增加（本阶段通过配置 slice_duration=8.0 辅助）。
    - said_by 铺路完成：启用 diarization 后，可在映射层看到 said_by 关系（当前测试通过模拟 voice 节点验证了挂接链路）。
  - 待用户线下实验确认：若需 E2E 可视化验证，请按“实验指引”运行 watch_and_run 或现有脚本，并观察 /metrics_prom 与 .artifacts。

  - 实验结果（来自 Experiment/.artifacts/visual）：
    - VG：node_count=254，by_type={img:3, episodic:251}
    - Memory（最新一次）：entries=254，rel_types={appears_in:3, temporal_next:250, co_occurs:20}
    - 评估：co_occurs 已生效（20 条），appears_in 仍为 3（受旧 faces 缓存影响或检测覆盖不足）。
    - 诊断：
      1) 共现窗与分段粒度不匹配问题已通过将 time_window_s=12.0 解决，co_occurs 已出现。
      2) appears_in 低：可能命中旧 faces.json 缓存或检测覆盖仍不足。已将 faces 缓存文件版本化（含 face_cluster_min_size），可通过 routing_ctx.refresh_faces=true 触发刷新，或清理 .cache/memorization 下旧缓存后重跑。
    - 动作：
      - 已将 memorization.config.yaml 的 pipeline.co_occurs.time_window_s 调整为 12.0（与 slice_duration=8.0 对齐放宽），请重跑实验以观察共现数量变化。
      - 采用默认 face_cluster_min_size=3 再跑一次实验，观察 appears_in 覆盖是否显著提升。
- P1（待执行）：——
- P2（待执行）：——
- P3（待执行）：——
- P4（待执行）：——
- P5（待执行）：——

---

## 10) 后续（Next）

若本提案获批，将生成对应阶段的 TODO 清单（实现项/测试项/文档项），并以小步快跑的方式提交。
