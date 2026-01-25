# mem 主流程 bug 复盘与 AB 测试计划

## 0. 目标与口径
- 目标：提升“学费/价格/费用/tuition/fee/price/早鸟”等关键事实的召回与排序可见性。
- 评估口径：
  - 命中标准：desc / knowledge / utterance 任一包含关键事实即算命中。
  - 主要指标：hit@1 / hit@3 / hit@5、E_vec/K_vec 参与率、summary 偏题率、recency 生效率、Judge 分数（可选）。

## 0.1 时间优先级原则（必须体现）
- 原则：**最新写入的记忆必须优先级更高**，时序应参与排序与去噪。
- 落地手段：
  - 确保写入时补齐 `timestamp_iso`，使 `t_abs_start`/`recency` 生效；
  - 在融合中显式提高 recency 权重（或在配置中单独暴露）。
- 验证口径：
  - 同一主题下，新写入 session 必须在 top-k 中优先出现；
  - `recency > 0` 的样本比例显著提高。

## 1. 问题定位结论（源码映射）
### 1.1 向量阈值过滤导致 E_vec/K_vec 断路
- 现象：bug 场景只有 E_event_vec 参与；E_vec/K_vec 为空。
- 源码位置：
  - `modules/memory/config/memory.config.yaml`：`memory.search.ann.threshold = 0.1`
  - `modules/memory/application/service.py`：阈值来自配置，默认不触发“空命中兜底”
  - `modules/memory/retrieval.py`：dialog_v2 的 E_vec/K_vec 调用 `store.search` 未显式传 threshold
- 结论：阈值导致向量候选被清空，RRF 无法补救。

### 1.2 Summary 主题坍缩（证据展示偏题）
- 现象：summary 偏向“报名流程/材料”，而学费事实存在于 desc/knowledge/utterance。
- 源码位置：
  - `modules/memory/retrieval.py`：E_event_vec 路由只用 summary 作为证据文本
  - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`：summary 必填，desc 可选
  - `modules/memory/domain/dialog_tkg_graph_v1.py`：summary 被截断，desc 存储但不参与展示
- 结论：当 E_vec/K_vec 断路时，summary 偏题被放大。

### 1.3 绝对时间戳缺失（recency / time route 无效）
- 现象：timestamp/t_abs_* 为空，recency 恒为 0，时间路由不生效。
- 源码位置：
  - `modules/memory/domain/dialog_tkg_graph_v1.py`：t_abs 依赖 `turn.timestamp_iso` 或 `reference_time_iso`
  - `modules/memory/session_write.py`：不补 timestamp_iso
  - `modules/memory/retrieval.py`：recency 依赖 timestamp
- 结论：时间维度不能参与排序与去噪。

## 2. 任务清单（按优先级）

### P0｜向量候选兜底（阈值问题）
**目标**：确保低置信/冷启动时 E_vec/K_vec 不会被清空。  
**改动**：
- 文件：`modules/memory/config/memory.config.yaml`
  - 添加或开启：`memory.search.ann.relax_threshold_on_empty: true`
- 文件：`modules/memory/application/service.py`
  - 保持现有逻辑：阈值为空且命中为空时可回退 `threshold=None`
**验收**：
- bug 场景 E_vec/K_vec 均能产生命中
- `retrieval_debug_probe` 中 `vec_hits > 0`

### P0｜证据展示修正（summary + desc）
**目标**：避免 summary 偏题掩盖关键事实。  
**改动（两条路线，可叠加）**：
- 方案 A（检索端拼接）  
  - 文件：`modules/memory/retrieval.py`  
  - E_event_vec 路由 `text = summary + " " + desc`（desc 存在时）
- 方案 B（抽取端约束）  
  - 文件：`modules/memory/application/dialog_tkg_unified_extractor_v1.py`  
  - Prompt 增加规则：若 desc 有费用/价格等关键信息，summary 必须包含
**验收**：
- top1 evidence 文本包含费用关键词比例显著提升

### P1｜时间通道补齐（recency 生效）
**目标**：让 recency / 时间路由参与排序。  
**改动**：
- 文件：`modules/memory/session_write.py`
  - 若 turn 缺 timestamp_iso 且未传 reference_time_iso，则补 session-level 参考时间
- 文件：`modules/memory/domain/dialog_tkg_graph_v1.py`
  - 复用 reference_time_iso 作为 fallback 生成 t_abs_start
**验收**：
- recency > 0 的样本比例明显提升
- time route 能产生候选

## 3. AB 测试方案

### 3.1 版本定义
- A（Baseline）：当前 main，不做改动
- B（New）：应用 P0/P1 改动

### 3.2 数据与场景（分阶段：单集验证 + 混合干扰）
- **目的**：既要控制样本量，又要覆盖“混合干扰/污染”这一真实问题。
- **阶段 A（单集验证，快速迭代）**：每组只选一个数据集（smoke / bug / conv-26）。
  - **功能验证阶段**：优先 `bug`（问题最明显）
  - **稳定性回归**：使用 `smoke`
  - **规模验证**：使用 `conv-26`
- **阶段 B（混合干扰验证，真实压力）**：每组选择 2~3 个数据集组合，专测污染/干扰。
  - 推荐组合：
    - `smoke + bug`
    - `bug + conv-26`
    - `smoke + conv-26`
  - 观察指标：命中率下降幅度、跨 session 证据错位比例、E_event_vec 过载比例。

### 3.3 指标
- 召回：hit@1 / hit@3 / hit@5
- 通道参与：E_event_vec / E_vec / K_vec 命中比例
- 证据质量：top1/前3 evidence 是否含“学费/费用/价格”等关键词
- 时间有效性：recency > 0 的比例
- Judge（可选）：总体准确率与分项

### 3.4 通过标准（建议）
- bug 场景 hit@1 至少命中 1 条关键事实
- E_vec/K_vec 参与率 > 50%
- summary 偏题率下降 ≥ 50%
- Judge 分数提升 ≥ +0.1

## 4. 参数优化策略

### 阶段 1｜阈值兜底
参数网格：
- threshold ∈ [None, 0.0, 0.05, 0.1]
- relax_threshold_on_empty ∈ [false, true]

### 阶段 2｜排序融合（强调时序优先）
参数网格：
- dialog_v2_weights（graph / vec / knowledge / recency）
- graph_cap ∈ [8, 12, 15]
- recency weight ∈ [0.2, 0.3, 0.4]

搜索策略：
1) 固定最优阈值组合
2) 逐步调权重与 graph_cap（坐标下降）

## 4.1 时序权重的平衡测试（recency vs relevance）
**目标**：保证“新写入优先”成立，但不让相关性被完全压制。

### 测试设计（分三类 Query）
1) **时间敏感型**（含“最新/最近/刚才/上周”）：新数据必须排在前列  
2) **时间中立型**（无时间表达）：相关性优先，recency 不能盖过语义  
3) **时间冲突型**（同主题多版本事实）：  
   - 查询“当前价格/最新费用” → 必须命中新版本  
   - 查询“当时/之前/历史” → 旧版本不能被完全淹没  

### 评价指标（用于选权重）
- **Relevant@k**：关键事实命中率（语义相关性）
- **Fresh@k**：新写入事件在 top-k 的比例（时序优先）
- **Bias 平衡指标**：当 query 为“时间中立型”时，Fresh@k 不得过高（避免时间压制语义）

### 选权原则
- 对时间敏感型 query：优先提高 recency 权重
- 对时间中立型 query：recency 权重不能显著降低 Relevant@k
- 最终选择在“Relevant@k 与 Fresh@k 同时优于 baseline”的权重组合

## 5. 执行顺序（建议）
1) 先做 P0：阈值兜底  
2) 再做 P0：summary + desc  
3) 最后做 P1：时间补齐  
4) 跑 AB → 产出对比报告  
5) 在最优参数下固化配置

## 6. 产出物
- AB 对比表（含 hit@k、通道参与、证据质量、时间生效）
- 参数最优组合记录（含搜索范围与最终选择）
- 结论与下一步优化方向

---

## 7. 执行记录（2026-01-24）
### 7.1 混合库基线结果（smoke + bug + conv-26）
- smoke：hit@1/3/5 = 1.0 / 1.0 / 1.0
- bug：hit@1/3/5 = 1.0 / 1.0 / 1.0
- conv-26：hit@1/3/5 = 0.030 / 0.075 / 0.131

### 7.2 初步网格结果（smoke + bug）
- 搜索范围：threshold ∈ {None, 0.0, 0.05, 0.1}；graph_cap ∈ {8, 12, 15}；recency ∈ {0.1, 0.2, 0.3}
- 结果：recency=0.1 时 smoke 的 hit@1 会掉到 0；recency≥0.2 后稳定满分
- 代表性“最优组合”（非唯一）：threshold=None + graph_cap=8 + recency=0.2
- 说明：该组合对 smoke/bug 有效，但 **conv-26 命中率无改善**

### 7.3 关键诊断
- 混合库下 **图路由会引入跨样本污染**：conv-26 查询的 top-k 中出现 smoke/bug 事件（示例：`smoke_abtest_t2`）。
- 结论：conv-26 命中率低的核心原因不是阈值/小幅权重，而是 **图路由在混合库中过强、且缺少限制**。

### 7.4 补充实验（图路由降权 / 融合权重 / gating）
- 基线（混合库）：  
  - smoke hit@1/3/5 = 0 / 1 / 1  
  - bug hit@1/3/5 = 1 / 1 / 1  
  - conv-26 hit@1/3/5 = 0.025 / 0.116 / 0.161  
  - 污染率 ≈ 0.142  
- 图路由降权/限流（graph_cap=0~15 + graph 权重 0.6~1.1）：  
  - conv-26 hit@1 仍维持 0.05 左右，**无显著提升**  
  - 污染率基本不变（≈0.142）  
  - smoke hit@1 始终为 0  
- 融合权重 + rrf_k（vec/k 上调 & graph 降权）：  
  - conv-26 hit@1 仍在 0.05 左右  
  - smoke hit@1 仍为 0  
- gating（time_only / time_or_entity）：  
  - time_only 明显降低 conv-26 hit@3/5  
  - 未改善污染率  

**结论**：  
仅靠 graph_cap / 权重 / rrf_k / gating 无法提升命中率；瓶颈可能转移到 **证据文本质量、route 合并策略或 run_id 隔离不足**。

---

## 9. 现阶段总结（问题/尝试/效果/下一步）

### 9.1 当前问题（最核心）
- **混合库检索命中低**：conv‑26 hit@1 长期维持在 0.02~0.05 区间；
- **top1 偏题**：smoke/bug 的费用问题，top1 仍可能被无关证据占据（hit@1=0）；
- **污染未被压住**：top‑k 中混入非本样本证据，污染率≈0.14。

### 9.2 已尝试的方案
- 图路由降权 / graph_cap 限流；
- 融合权重网格（vec/k 上调 + graph 降权）；
- rrf_k 调整；
- graph gating（time_only / time_or_entity）。

### 9.3 效果如何
- **conv‑26 hit@1 无实质提升**；
- **污染率基本不变**；
- **smoke hit@1 仍为 0**（排序顶层问题未解决）。

### 9.4 潜在原因与下一步验证
1) **图路由缺少 run_id/session 过滤** → 跨样本污染无法靠权重解决  
   - 下一步：graph_search 增加 run_id 过滤；验证污染率是否接近 0  
2) **graph-only 候选过强** → 缺少 E_vec/K_vec 支撑却能占 top‑k  
   - 下一步：graph-only 候选降权/剔除，验证 top1 是否回归语义相关  
3) **E_event_vec 证据文本质量偏题** → summary/desc 与 query 语义不匹配  
   - 下一步：E_event_vec evidence 拼接/替换为 utterance 原文，提高语义一致性  
4) **向量/知识通道召回能力不足** → 向量质量或索引策略问题  
   - 下一步：检查 E_vec/K_vec 参与率、阈值策略与向量索引构建方式

---

## 8. 下一步 AB（图路由降权/限制）
目标：在混合库中减少图污染，同时保证 smoke/bug 不退化。

### 8.1 固定控制项
- threshold：None（或保持 relax_threshold_on_empty=true）
- recency：0.2
- rrf_k：60
- 数据集：混合库（smoke + bug + conv-26）

### 8.2 试验组设计
- A（当前）：graph_cap=15，graph 权重=1.1（默认）
- B1：graph_cap=0（图路由完全关掉）
- B2：graph_cap=3，graph 权重=0.6
- B3：graph_cap=5，graph 权重=0.8
- B4：graph_cap=8，graph 权重=0.9

### 8.3 评价指标
- conv-26 hit@1/3/5（核心）
- 污染率：top-k 中非 conv-26 的证据占比
- smoke/bug hit@1（回归门槛）

### 8.4 通过标准
- conv-26 hit@1 提升明显，且 smoke/bug hit@1 不退化
- 污染率显著下降（top-k 非目标样本占比下降）

---

## 10. 新发现：E_event_vec=0 的原因定位（2026-01-25）

### 10.1 现象（检索侧）
- 隐式语义测试中 `event_vec` 路由得分恒为 0（`route_scores.event_vec=0`），说明 **E_event_vec 没有任何候选进入**。
- 同时 `E_vec / K_vec` 仍有命中，但 final score **高度压缩**（0.37~0.39 区间）。

### 10.2 证据（向量库侧）
- Qdrant `memory_text` 中 **确实存在** `tkg_dialog_event_index_v1` 点：
  - `(tenant=local, user_mix) count=121`
  - `(tenant=local, u:local) count=66`
- 直接用同一 query 在 Qdrant 上检索，**event_index 命中正常**（top score > 0.3）。
- event_index 点 payload 显示：`published = False`。

### 10.3 根因（检索管线）
- **Event 向量索引是 GraphService 写入**，不在 `entries_to_write` 中；
- `session_write` 的 `publish_entries` 只发布了 **facts + utterance index**；
- 因此 event_index **始终保持 unpublished**；
- MemoryService.search 默认加 `published=True` 过滤 → event_index 被过滤掉；
- 结果：`E_event_vec` 路由在检索层 **全部为空**。

### 10.4 结论
- **event_vec=0 不是“event 没抽到”**，而是 **事件向量未被 publish** 导致检索过滤；
- 这会使“事件语义召回”失效，排序只能依赖 E_vec/K_vec。

### 10.5 待确认的修复方向（仅记录，不在此处实施）
- 在 `publish_entries` 中补发 TKG Event 向量的 publish；
- 或在 event_vec 路由调用 `store.search` 时显式 `published=None`；
- 或将事件向量纳入 `entries_to_write` 统一发布。
