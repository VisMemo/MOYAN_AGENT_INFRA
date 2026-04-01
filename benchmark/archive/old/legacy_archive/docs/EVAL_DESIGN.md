# benchmark 评测架构与方法说明

本文档说明当前 `benchmark/` 子系统的整体评测思路，重点区分：

- **Memory 内核级评测**：仅测试 `/search` + 图扩展的检索质量；
- **系统级 LoCoMo/LongMemEval 评测（规划中）**：在 Memory 解释性 API 之上叠一层 LLM 封装，获得可与 Mem0/Zep 同一张榜单对比的分数。

后续所有评测与打榜工作均以本设计为基线。

---

## 1. 两条评测路径：内核 vs 系统

### 1.1 Memory 内核级评测（已有）

**目标**：在不引入任何上层 LLM/Agent 的前提下，纯粹评估 MOYAN Memory 的“存储 + 检索 + 图扩展”能力，回答：

- 在相同 LoCoMo / LongMemEval 数据上，MOYAN 的「向量 + 图」检索质量能否优于纯向量 / 传统 RAG？
- 图结构（`TEMPORAL_NEXT / SAID_BY / OCCURS_AT` 等）是否显著提升 evidence 召回？

**数据链路**：

- 原始基准：LoCoMo / LongMemEval / BAMBOO / InfiniteBench 等；
- 转换：`benchmark/scripts/lifelog_converter.py` → 统一为 LifeLog 事件/查询 JSONL；
- 存储：
  - 事件写入 Qdrant：`memory_text` 集合（向量）；
  - 事件与关系写入 Neo4j：TimeSlice + Event + Person 节点；`TEMPORAL_NEXT/SAID_BY/OCCURS_AT` 边；
- 适配器：
  - `benchmark/adapters/moyan_adapter.py`：通过 `/write` 和 `/search` 调用 live Memory 服务；
  - `mem0_adapter.py` / `zep_adapter.py` / `local_adapter.py`：分别对接 Mem0 / Zep / 本地 baseline。

**评测流程**（runner 已实现）：

1. `benchmark/scripts/runner.py` 读取配置（如 `locomo_full_offline.json`）；
2. 调用各系统适配器的 `ingest_events()` 导入事件；
3. 对每条 Query：
   - 使用 `adapter.retrieve_raw(query)` 执行检索（向量 + 图扩展）；
   - 使用 `adapter.answer(query)` 返回一个“检索 stub 答案”（通常是 top-1 文本拼接）；  
   - `benchmark/evaluation/metrics.compute_metrics()` 计算：
     - `exact_match / f1 / precision / recall`（answer vs expected_answer）；
     - `support_recall`（候选中命中 gold evidence 的比例）；
     - `has_answer`（是否给出非空答案）；
     - 外加 `latency_ms`（端到端延迟）。

**特点**：

- 强调 **Memory 内核能力**：embedding + 图扩展 + 过滤逻辑；
- 不依赖上层 LLM 做 Query 重写或答案生成；
- 对 L1 这类“问句 vs 陈述句”的 non-symmetric QA **刻意保持严格**——如果纯检索命不中，就直接反映在 `support_recall` 上。

> 这条路径对应“Memory 存储引擎”的竞调，用于证明：在相同数据和检索 budget 下，MOYAN 的图增强检索比纯向量更强。

---

### 1.2 系统级 LoCoMo / LongMemEval 评测（规划中）

**目标**：在 Memory 内核之上叠一层最小的 LLM 封装，模拟 Mem0 / Zep 论文中的端到端评测路径，获取可横向对比的 LoCoMo / LongMemEval 分数：

> LoCoMo/LongMemEval 问题 → （Memory 解释性 API + 图） → QA LLM → 答案 → 与官方标注/LLM Judge 对比。

这条路径评价的是**“MOYAN 记忆系统 + LLM”整体效果**，而不是仅限检索层。

**关键设计约束**：

- 仅使用 **Memory 模块公开的解释性 API（L1–L5 场景）**，不引入通用 control_agent；
- LLM 只负责两类工作：
  1. 把自然语言问题翻译成 Memory API 调用计划；
  2. 读 Memory 返回的结构化 evidence，生成最终答案。

---

## 2. Memory 解释性 API 与 L1–L5 场景

Memory 模块内部已经围绕 L1–L5 设计并测试了一批**解释性 API / Service 组合**（详见 `modules/memory/PROCESS.md`）：

- **L1 基础事实检索**：
  - 例：`"上周五我去了哪些地方？" / "昨天下午跟我开会的人是谁？"`
  - API 示例：
    - `MemoryService.list_places_by_time_range(...)`；
    - `search(...) + SearchFilters(time_range, user_id, memory_domain)` 提取 meeting 参与者。
- **L2 时序与状态锚定**：
  - 例：`"回家后做的第一件事是什么？" / "出门前我锁门了吗？"`
  - API 示例：
    - `MemoryService.entity_event_anchor(entity, action)`；
    - `timeline_summary(...)` + 图扩展。
- **L3 多跳与间接关系**：
  - 例：`"经常和 Bob 一起出现的那个戴眼镜的男人是谁？" / "我和 Alice 是怎么认识的？"`
  - API 示例：
    - `search_graph(...)` 基于 `CO_OCCURS_WITH` / `NEXT_EVENT` 等关系展开邻居。
- **L4–L5 高阶/否定逻辑**（部分）：
  - 例：`"在那次聚会上，我有没有和李四说话？" / "上周我有哪天完全没有出门？"`
  - API 示例：
    - 图层面的 `TALK_TO` / TimeSlice 聚合 / “days without OUTDOOR” 查询；
    - `explain_*` 系列（首次相遇、事件证据链等）。

这些 API 已通过 InMem + Neo4j 小图测试验证“路径是可闭环的”。  
系统级评测的目标，是让 LLM 能够**自动选择并调用这些 API**，而不是只打一个 `/search`。

---

## 3. 规划中的 Memory QA Adapter（打榜专用）

为了和 Mem0 / Zep 在 LoCoMo / LongMemEval 上“同一张榜单”对比，我们将在 `benchmark/adapters/` 下新增一个高阶 Adapter（名称暂定）：

- `moyan_memory_qa_adapter.py`（示意）

其职责是：在 **不修改 Memory 服务** 的前提下，对外提供一个端到端 QA 能力：

```text
LoCoMo/LongMemEval 问题 Q
  → Planner LLM 生成 Memory 调用计划（L1–L5 工具）
  → 执行计划：调用 Memory HTTP API（/search, /timeline_summary, /graph/v0/*, /explain_* 等）
  → 收集结构化 evidence
  → QA LLM 读取 evidence + Q，生成答案 A
  → benchmark.runner 计算 EM/F1/support_recall + LLM Judge J-Score
```

### 3.1 规划：两段式 LLM 封装

为保持边界清晰，我们把 LLM 封装限制在 Adapter 内部的两步：

1. **Memory Planner（工具调用计划生成）**

   - 输入：
     - LoCoMo/LongMemEval 的 `query.text`；
     - `query.task`（L1/L2/L3/...）；
     - 一份极简的 Memory 工具说明（例如 JSON schema 或 prompt 内嵌表格），列出允许调用的操作：
       - `search_basic`（包装 `/search`）；
       - `search_temporal`（包装 `/search` + 时间过滤/排序）；
       - `list_places_by_time_range`；
       - `search_graph_neighbors`（包装 `/graph/v0/...`）；
       - 视需要扩展 L4/L5 专用 explain 工具。

   - 输出：一段 JSON 命令，例如：
     ```json
     {
       "calls": [
         {
           "op": "search_temporal",
           "args": {
             "query": "Caroline LGBTQ support group",
             "time_hint": "before 2023-05-08",
             "topk": 20
           }
         }
       ]
     }
     ```

   - Adapter 解析该 JSON，并根据 `op` → 调用对应的 Memory HTTP 端点。

2. **QA LLM（答案生成）**

   - 输入：
     - 原始问题 Q；
     - Planner 执行后的所有调用结果（结构化 evidence：事件文本、时间、参与者、图关系等）；
     - 简要任务说明（L1/L2/L3...，期望输出形式：短语/日期/是非/集合等）。
   - 输出：
     - 文本答案 A（用于 EM/F1）；
     - 可选解释/推理链（供 LLM Judge 评分）。

Adapter 对外仍然遵守 `BenchmarkAdapter` 协议：

- `ingest_events(events)`：可直接重用 `MoyanAdapter` 的逻辑或在评测中用 `--skip-ingest` 依赖预导入；
- `retrieve_raw(query)`：根据 Planner 的第一个/主调用返回“原始检索结果”（便于 offline retrieval 指标对比）；
- `answer(query)`：走完整的 Planner+QA 流程，返回系统级答案。

### 3.2 与现有 runner / metrics 的集成

在配置层面，新系统仅需在 `configs/*.json` 中新增一个 system 条目，例如：

```json
{
  "benchmarks": [
    {
      "name": "LoCoMo_System_QA",
      "dataset_path": "benchmark/datasets/converted/locomo/events.jsonl",
      "queries_path": "benchmark/datasets/converted/locomo/queries.jsonl"
    }
  ],
  "systems": [
    {
      "name": "moyan_memory_qa",
      "adapter": "moyan_memory_qa_adapter",
      "options": {
        "base_url": "http://localhost:8000",
        "planner_model": "…",
        "qa_model": "…"
      }
    }
  ],
  "output": {
    "dir": "benchmark/outputs/locomo_system_qa",
    "plot_metrics": ["exact_match", "f1"]
  }
}
```

`benchmark/scripts/runner.py` 的主流程无需修改：

- 对每条 Query，照常调用 `retrieve_raw` / `answer`；
- 使用原有 offline metrics（EM/F1/support_recall/latency）；
- 结合 `evaluation/llm_judge.py` 计算 J-Score（J-Factuality / J-Completeness / J-Temporality / J-Reasoning）。

这样，我们在 **同一套 runner + metrics 基础设施** 上，获得两类分数：

1. 纯 Memory 内核分数（当前的 `moyan_adapter` 轨道）；
2. Memory+LLM 工具分数（未来的 `moyan_memory_qa_adapter` 轨道）。

---

## 4. 与竞品评测的对齐关系

### 4.1 与 Mem0 / Zep 的一致性

从公开资料和 `benchmark/evaluation/published_scores.py` 收集到的信息：

- **Mem0**：
  - 在 LoCoMo 上展示的是“Mem0 + 上层 LLM”的整体表现（Accuracy/F1/LLM Score/Token/Latency），而非单纯向量搜索；
  - 论文和 README 中都强调“比 OpenAI Memory 高 26% 准确率”等系统级指标。
- **Zep**：
  - 使用 LoCoMo / LongMemEval / DMR 等基准，评估其 Bi-Temporal Graph Memory；
  - 评测脚本通过 Zep 的 cloud client ingest 数据，再用 GPT 系列 LLM 进行 QA 和打分。

我们的规划与之对齐方式：

- **数据基准**：同样采用 LoCoMo / LongMemEval，并通过 `lifelog_converter.py` 投影为 LifeLog 事件流；
- **系统边界**：
  - Memory 内核层：用现有 `/search` + 图扩展路径，对应“Mem0/Zep 内部 memory”的能力；
  - 系统级 QA 层：通过 `moyan_memory_qa_adapter` + LLM，实现与 Mem0/Zep 同类的端到端 LoCoMo/LongMemEval 分数；
- **差异化**：
  - 我们会额外保留“纯 Memory 内核指标”，展示图增强检索在 support_recall 等维度上的优势；
  - L1–L5 的解释性 API/查询路径在 `modules/memory` 中有明确测试与文档支撑，使得评测可回溯到具体检索/推理路径，而不仅是黑盒分数。

---

## 5. 后续落地 Checklist（针对 benchmark 子系统）

后续在 `benchmark/` 范围内的落地工作，可按如下顺序推进：

1. **Adapter 实现**  
   - 新增 `moyan_memory_qa_adapter.py`，内含：
     - Memory 工具 schema（op → Memory HTTP 端点）；
     - Planner LLM 调用与 JSON 解析；
     - QA LLM 封装。
2. **配置与脚本**  
   - 在 `configs/` 中新增 LoCoMo / LongMemEval system-qa 配置；
   - 保持现有脚本 `benchmark/scripts/runner.py` 不变，仅使用新 adapter。
3. **指标与报告**  
   - 使用现有 metrics + LLMJudge 生成系统级分数；
   - 在 `reports/` 层增加“内核 vs 系统级”对比视图（例如同一基准下两条曲线）。
4. **文档回链**  
   - 在 `benchmark/README.md` 中简要引用本文件，说明两条评测路径的用途；
   - 在 `docs/时空知识记忆系统构建理论/4. 竞调（compare with）` 中补充“实际实现路径已与 benchmark/EVAL_DESIGN.md 对齐”的记录。

完成以上步骤后，本仓库可以在同一套代码与配置下，同时：

- 精确衡量 MOYAN Memory 内核在 LoCoMo / LongMemEval 上的检索能力；
- 给出可与 Mem0 / Zep 公开数据直接对比的系统级 LoCoMo/LongMemEval 分数，为“打榜”与对外展示提供坚实的技术依据。

