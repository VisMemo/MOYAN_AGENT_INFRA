# PROCESS

## 2025-12-24（Cycle 1）— GNN 层概念架构与落地设计

### 目标
- 在 `TKG-Graph-v1.0-Ultimate.md` 的节点/边设计基础上，明确 GNN/GAT/Temporal GNN 能做什么、最先做什么、以及如何与 Neo4j + Qdrant 共存。
- 特别处理三个现实约束：
  - `tenant_id ≈ user`，对话围绕 Self Entity 高度中心化。
  - 文本入口 Entity 数量大、身份弱、短寿命。
  - 视觉人脸 Person Entity 必须以人脸/声纹为主信号，图上下文只能辅助消歧。

### 实现（文档产出）
- 新增设计文档：`docs/时空知识记忆系统构建理论/7. GNN层设计/GNN层-概念架构与落地设计.md`
  - 说明 GNN 层定位：图为 truth source，向量为 cache/index。
  - 给出可落地的 4 类形态：图增强向量、软 TTL、Temporal 预测、实体对齐建议。
  - 明确写入与索引策略：raw 先写入（Neo4j+Qdrant），GNN 近线回填 enhanced（版本化，永不覆盖 raw）。
  - 给出线上检索的回退与解释性要求（Never break userspace）。
  - 补齐验收指标：质量/成本/风险三类指标，便于后续做灰度与回归。

### 测试验证（用户导向用例）
> 本周期无可执行代码变更；验证以“可操作的验收用例”形式给出，供后续实现阶段落地为自动化测试/回归集。

- 召回质量：时效压制、证据去噪
- 软 TTL：闲聊噪声降权、周期性事件不被误删
- 视觉身份：相似脸不误合并（主信号必须来自 face embedding）
- 回退机制：GNN 向量不可用时回退 raw 向量检索

### 结论与风险
- 结论：第一阶段应只做 `Event` 粒度的 Graph-Enhanced Embedding（ROI 最高、可回退、易解释），并用检索日志驱动 importance/TTL。
- 风险：
  - 如果不做版本化与回退，GNN 的一次训练失误会直接破坏线上体验。
  - 如果让图上下文主导人脸合并，将快速制造不可修复的伪身份。

---

## 2025-12-24（Cycle 2）— Graph‑Native AI Memory 执行版 Roadmap

### 目标
- 将“Graph‑Native AI Memory 双轮驱动（Macro Steering + Micro Refining）”从概念白皮书压实为**可执行的阶段路线图**，明确每阶段交付物、验收指标、回退策略与风险护栏。

### 实现（文档产出）
- 新增路线图：`docs/时空知识记忆系统构建理论/7. GNN层设计/Road map.md`
  - 明确目标/非目标（禁止“单向量承载全库事实”的错觉）。
  - 给出 Phase 0~5 的落地顺序（按风险收益排序），并定义每阶段验收指标。
  - 给出决策矩阵：全图单向量 vs Self‑centered ego‑subgraph。
  - 发散提出 Life Context 的多尺度/多分面/节律/硬约束构建方式。

### 测试验证（验收口径）
> 本周期无代码变更；采用“可操作的线上/离线指标”作为验收测试标准。

- 质量：nDCG@K、Recall@K、Freshness@K、冲突压制率
- 成本：GNN 回填延迟、回查比例、归档误杀率
- 风险：视觉 Person 误合并率、预测污染率（应为 0，靠流程隔离）

### 结论与风险
- 结论：第一阶段胜利定义应是 `vec_event_gnn_v1 + importance 重排 + 可回退`，先把检索质量做出硬提升，再推进 Macro state 与注入。
- 风险：若不做灰度与一键回退，注入/向量替换会把“局部改进”变成“全局事故”。

---

## 2025-12-29（Cycle 3）— TKG‑GAT 自监督训练指南（V2.1）对齐代码库与落地 TODO

### 目标
- 基于当前仓库真实实现，修正 `TKG-GAT 自监督训练实战指南.md` 中的 Schema/边方向/训练循环漂移问题，避免“能讲不能跑”的假方案。
- 明确为三大目标（Reaper/Oracle/StateMachine）落地必须补齐的最小工程前置：训练快照导出、访问日志、动作/工具字段。

### 实现（文档修订）
- 更新：`docs/时空知识记忆系统构建理论/7. GNN层设计/TKG-GAT 自监督训练实战指南.md`
  - **Schema 对齐**：边类型与方向与 `modules/memory/domain/dialog_tkg_graph_v1.py` 精确一致；删除/更正不存在的 `GROUNDED_BY`（知识证据边仍用 `SUPPORTED_BY` 三元组区分）。
  - **训练视图补齐反向边**：明确存储视图 vs 训练视图；加入 `*_REV` 反向边生成规则，避免 Event 表征退化为“时间序列平滑器”。
  - **Event‑centric Backbone**：Phase 0 推荐只保留 `dst_type=Event` 的边做消息传递，降低复杂度并直指三任务的预测锚点。
  - **代码片段一致性**：补齐 build_hetero_graph 的节点字段（TimeSlice/MediaSegment/Knowledge）、空边占位、防止 HeteroConv KeyError；修正 model.forward 两层时保留 src 节点特征；训练循环改为 V2 版本函数并传入 edge_attr_dict。
  - **工程规范对齐**：Quickstart 中的依赖安装命令从 `pip` 改为 `uv`（符合项目依赖治理规则）。
  - **落地 TODO**：新增“基于当前代码库的最小 TODO”段落（导出快照、访问日志/负信号、Oracle 的 action/tool 字段、StateMachine 边界信号、软删除与回退）。

### 测试验证（文档一致性校验）
> 本周期无可执行代码变更；验证以“与仓库事实对齐”为主。

- Schema 校验：对照 `modules/memory/domain/dialog_tkg_graph_v1.py` 的 `rel_type/src_type/dst_type`，文档边表与示例代码保持一致。
- 风险校验：确认文档明确区分“训练反向边（仅训练视图）”与“Neo4j 存储边（不写回）”，避免破坏用户空间。
- 工程规则校验：确认文档不再引导使用 `pip`，改为 `uv`。

### 结论与风险
- 结论：该文档现在能作为“架构+工程落地”的统一蓝图使用，关键坑点（边方向/缺边/KeyError/训练循环漂移）已被显式处理。
- 风险：若不补齐训练快照导出与访问日志（曝光/采纳），Reaper/Oracle 的离线指标必然虚高，上线会被反馈回路拖死。
