# MOYAN LoCoMo Benchmark 方法论说明

> 目标：统一这套 Benchmark 是“如何算分、如何看分、如何解释分数”的共识，方便后续所有版本对比与问题定位。

本文分两部分：
- 第一章：评分链路与维度映射（方法论）  
- 第二章：如何解读综合 J 分与当前版本的整体状态  

不包含逐题 QA 回溯（那些放在分析报告和调试笔记里处理）。

---

## 第一章：这套 Benchmark 到底在干什么？

### 1.1 L1–L5 与官方维度如何对应？

LoCoMo 的 Query 标注使用 L1–L5 任务类型，而公开报告与竞品对比使用的是“题型维度”。两者映射关系在 `P0_official_standard_report/benchmark_summary.json` 的 `category_mapping` 中定义：

- `L1` → **Multi-Hop**（多跳 / 跨 Session 组合）
- `L2` → **Temporal**（时序推理）
- `L3` → **Open-Domain**（开放域 / 常识推断）
- `L4` → **Single-Hop**（单跳检索）
- `L5` → **Adversarial**（对抗题，官方 Overall 中不计入得分）

因此：

- 官方报告中的：
  - `Single-Hop` 分数 = 所有 L4 题的平均 J 分；
  - `Multi-Hop` 分数 = 所有 L1 题的平均 J 分；
  - `Temporal` 分数 = 所有 L2 题的平均 J 分；
  - `Open-Domain` 分数 = 所有 L3 题的平均 J 分；
  - `Adversarial` 仅用于展示，不参与官方 `j_overall` 总分计算。
- 官方 `j_overall`（0–100）本质上是：
  - 将 per-query 的 `j_overall`（0–10）按题目平均，再乘以 10。

在我们的内部 JSON（如 `conv-26_20251209_193700/benchmark_results.json`）中：

- 每条结果记录的 `task` 字段即 L1–L5；
- 顶部 `summary.aggregated_metrics.j_overall` 是**全部 50 题**的平均 `j_overall`（0–10），直接乘以 10 即可对齐官方口径。

### 1.2 三层评分链路：Metrics → Judge → 汇总

每条 Query 的评估分三层：

#### （1）轻量指标（不需要 LLM）

实现：`evaluation/metrics.py` 的 `compute_metrics`。

输入：
- `query`: 包含 `text, task, metadata.ground_truth, metadata.evidence_ids`（LoCoMo 的 `evidence_ids`）；
- `retrieval`: 当前系统给出的候选 evidence 列表；
- `answer`: 系统最终答案（`adapter.answer()` 的输出）。

输出的核心字段：

- `exact_match`: 答案与 ground truth 是否文本完全一致（大小写 + 空格无关）；  
- `precision/recall/f1`: 将答案和 ground truth 按 token 拆分后计算 F1；  
- `has_answer`:  
  - 如果答案非空且不包含以下模式，则为 1，否则为 0：
    - `"insufficient information"`, `"cannot answer"`, `"unable to answer"`, `"no relevant information"`, `"信息不足"` 等；
  - 用来衡量系统是否“敢回答”而不是一味说“信息不足”；  
- `retrieval_success`:  
  - 只要 `retrieval.candidates` 非空就为 1，否则 0；  
  - 表示检索层是否返回了任何候选；  
- `support_recall`: evidence 召回率：
  - `metadata.evidence_ids` 中的每个 gold event_id，去当前 `candidates.event_id` 里按：
    - 直接匹配：`"conv-26_D7_8"` == `"conv-26_D7_8"`  
    - 或者模糊匹配：`"D7:8"` / `"D7_8"` 出现在 `"conv-26_D7_8"` 中；
  - `hits / len(gold_evidence)` 即为 support_recall。

这个层面只告诉我们：
- 检索有没有把该命中的 evidence 命中；  
- 答案和 Ground Truth 的文本重合度如何；  
- 系统是“尽量作答”还是“经常说信息不足”。

#### （2）LLM Judge：J-Factuality/J-Completeness 等（0–10）

实现：`evaluation/llm_judge.py`。

对于每条题目 chúng ta 构造一个 Judge 输入：

- 问题（query）  
- 任务类型（task=L1–L5）  
- evidence：取检索到的前若干段文本，组合成 bullet list：  
  `- evidence1`  
  `- evidence2`  
- 系统答案（answer）  
- 标准答案（ground_truth，如存在）

系统 Prompt（简化）要求裁判模型（默认通过 OpenRouter 调用 gpt‑4o 或兼容模型）：

1. 给出四个维度评分（0–10）：
   - `j_factuality`：答案是否忠实于 evidence，是否有幻觉；
   - `j_completeness`：是否覆盖了问题所有约束（人名、时间、条件等）；
   - `j_temporality`：时间关系是否正确（之前/之后/日期等）；
   - `j_reasoning`：对于需要推理的问题，推理过程是否合理；
2. 并给出一个 `explanation`（解释评分原因）。

然后我们在 `_parse_judge_response` 中按照固定权重计算 `j_overall`：

```python
j_overall =
    j_factuality * 0.30 +
    j_completeness * 0.25 +
    j_temporality * 0.25 +
    j_reasoning * 0.20
```

额外的防御逻辑：

- 如果 **没有 evidence**（检索失败）或者答案本身是“信息不足/无法回答”类：
  - 对四个子项和整体 `j_overall` 上限设为 6 分，
  - 防止裁判在“信息不足”的回答上给出 8–10 分的不合理高分。

这使得：
- 单条题目上的 J-Score **不是绝对真理**（LLM 本身有噪声），但  
- 在 50 题平均之后，趋势仍然是有参考价值的。

#### （3）汇总与官方报告

在一次完整 run（如 `conv-26_20251209_193700/benchmark_results.json`）中：

- `results` 数组里，每个元素对应一条题目，包含：
  - `task`（L1–L5）、`question`、`ground_truth`；  
  - `retrieval`（候选 evidence）、`answer`、`j_score`（裁判评分）；
- `summary.aggregated_metrics` 是对 50 题的平均值：
  - `j_factuality/j_completeness/j_temporality/j_reasoning`（0–10）；  
  - `j_overall`（0–10）；  
  - `recall/precision/has_answer/retrieval_success` 等。

在官方 `P0_official_standard_report` 里：

- `moyan_scores.j_overall` 已经是 **0–100 标准分**；
- `by_category.Single-Hop/Multi-Hop/Temporal/Open-Domain` 等就是按 `category_mapping` 把 L1–L5 聚合之后乘以 10 的结果。

因此：

- 日常调参时，我们可以直接用 0–10 的 `j_overall`；  
- 对外展示或者对接官方报告时，则乘以 10 对齐 0–100 的口径。

---

## 第三章：如何解读综合 J 分与当前版本状态？

这里用一个具体版本（`conv-26_20251209_193700`）和官方标准报告 `P0_official_standard_report` 做对比，说明“这套分数在告诉我们什么”。

### 3.1 整体 J 分：从 74.8 → 68.5，说明了什么？

官方 P0 标准报告中：

- `moyan_scores.j_overall = 74.8`（已经是 0–100）

最新内测版本 `conv-26_20251209_193700`：

- `summary.aggregated_metrics.j_overall = 6.85`（0–10）  
  → 换算为 68.5/100

**差异约 -6.3 分**。  
从趋势来看，这代表：

- 相比官方 P0 标准版（也就是我们之前选定的“参考 SOTA 配置”），当前版本**整体略有回落**，但仍保持在行业一线区间；
- 进一步拆解维度，才能看出“强项更强、短板更短”的细节。

### 3.2 按题型维度的表现变化

以官方报告中的维度（Single-Hop/Multi-Hop/Temporal/Open-Domain）为准，将最新版本的 per-task J 分乘以 10 对齐：

| 维度         | 映射任务 | 官方 P0 | 最新版本 | 变化      |
|--------------|----------|---------|---------|-----------|
| Single-Hop   | L4       | 86.0    | ~75.3   | **-10.7** |
| Multi-Hop    | L1       | 59.0    | ~59.2   | ≈ 0       |
| Temporal     | L2       | 79.4    | ~91.4   | **+12.0** |
| Open-Domain  | L3       | 50.8    | ~33.3   | **-17.5** |
| Adversarial* | L5       | 82.9    | ~60.0   | -22.9     |

\*Adversarial 不计入官方 overall，但能体现系统的鲁棒性。

**解读：**

- **Temporal（时序推理）是绝对强项，且比官方标准版更强**  
  - L2 平均 J 分从 79.4 提升到 ~91.4/100。  
  - 这说明当前的 Step2 抽取 + temporal_grounding + timeline_summary + QA 时间推理 prompt 是有效的。

- **Multi-Hop 基本持平**  
  - L1 从 59.0 → 59.2，可以视为无变化。  
  - 说明这几轮对 Multi-Hop 的改动更多是在“稳定现状”，没有明显提升也没有明显拉跨。

- **Single-Hop / Open-Domain / Adversarial 出现不同程度的回落**
  - L4（单跳事实）从 86 → ~75：部分易题被新逻辑影响，例如：
    - 检索加权对某些 summary fact 进行了降权；
    - QA 更倾向于“不胡猜”，在 evidence 不完美时给出更保守的回答。  
  - L3（开放域）从 50.8 → ~33：  
    - 许多需要“合理推断”的问题（例如：Dr. Seuss / 是否宗教 / 是否属于 LGBTQ 社群），  
      现在系统更倾向于诚实表达“不确定”，在当前 J 规则下会被算低分。  
  - L5（对抗题）从 82.9 → ~60：  
    - 对“标准答案为 None”的题型，我们更严格地要求 evidence 支持后才作答；  
    - 这让系统安全性更高，但在“激进答题 + 回答中尽量给一个说法”的评价标准下，就显得不够“聪明”。

总结一下维度变化：

- **强项更强**：时序推理（L2）已经超出 P0 标准版；  
- **多跳持平**：Multi-Hop 没有明显变化；  
- **部分维度为安全性/保守性付出了一定分数**：
  - Single-Hop 简单题中，少数 case 因为 evidence 不完美/抽取缺失被“连坐”；  
  - Open-Domain/Adversarial 上，有意识地压制幻觉和过度猜测，导致 J 分看起来变低。

### 3.3 分数波动真正的“责任人”是谁？

结合我们对数据和代码的检查，可以把整体误差拆给四个“责任人”：

1. **Step2 抽取（数据可用性）**
   - 决定了一件事“有没有被记录进内存”：  
     - 如 `"Nothing is Impossible"` 这本书在当前 facts 版本中完全缺失；  
     - beach 频次 `"once or twice a year"` 没有结构化；  
     - “from Sweden” 被抽成 “from her home country”，缺少显式解读为 Sweden 的桥。
   - 在这些 case 上，检索和 QA 再聪明也无法凭空创造 ground truth，J 分自然会在 factuality/completeness 上给低分。

2. **检索排序（embedding + 手工加权）**
   - 决定“正确事实是否出现在 Top-K（尤其 Top-3）”：  
     - Sunsets 问题中，“Both Caroline and Melanie ...” 这种泛化 summary fact 被 embedding 排得很高；  
     - 具体的 sunset painting facts（D14:5/D8:6）虽然存在，但经常被压在第 8、9 名之后；
   - 当前的调整方向是：
     - 在绘画类问题里，对以 “Both ... and ...” 开头的泛化描述做轻微降权；  
     - 同时在 Multi-Hop 情况下引入“实体 + 主题”的补充检索（例如 `"Caroline painting"`, `"Melanie painting"`），尽量把对应 painting facts 拉到前面。

3. **QA Prompt / 策略（怎么用 evidence 回答）**
   - 决定在 evidence 不完美时，是“给出最合理的推断”，还是“诚实说信息不足”：  
     - 对 L2（时间问题），我们强调“不要乱猜时间”，宁可回答不确定，也不要胡造年份 → 这在 Temporal 维度反而是加分项；  
     - 对 L3/L5（开放题/对抗题），我们最近几版 prompt 更偏保守，这让幻觉减少，但也会让一部分题的 J-Reasoning/J-Completeness 看起来偏低。

4. **LLM Judge（评分器本身的不确定性）**
   - LLM-as-a-Judge 本身也有偏差和噪声：
     - 有时 evidence_hit=0 却给出较高 factuality；  
     - 有时对“信息不足”回答评分过高。  
   - 我们通过审计（`audit_judge_score`）记录这些异常，但不直接改分：
     - `HIGH_FACTUALITY_NO_EVIDENCE`  
     - `HIGH_COMPLETENESS_FOR_INSUFFICIENT` 等。
   - 因此：**单条题目的 J 分不该被过度解读**；  
     但在 50 条题目平均之后，趋势仍然是可以信的。

### 3.4 如何用这套方法论指导下一步工作？

根据以上拆解，后续调优可以按以下顺序思考：

1. **先看“数据有没有”**（Step2 抽取）  
   - 若 GT 完全不存在于 facts/graph 中：不要期待靠检索/QA 解决，这是抽取/数据补充的问题；
2. **再看“正确事实排在第几名”**（检索排序）  
   - 若 facts 存在，但常驻 Top-10 之外：优先考虑 re-rank 策略（例如减少 “Both ...” 泛化句的权重）；
3. **然后看 QA 行为**  
   - 若 evidence 足够且排序靠前，但 QA 仍回答错误或“信息不足”：这是 prompt/策略的问题，可以用 Multi-Hop/Safe QA prompt 做更细分的路由；
4. **最后才是 Judge 噪声**  
   - 若 local metrics 与人类 judgement 明显一致，但 J 分异常，可以通过 `judge_issues` 审计信息校正我们对单条题目的解读。

这样，我们在面对“综合 J 分变化”时不会盲目“调来调去”，而是能明确地回答：

- 这是因为**事实抽不到**，还是  
- 因为**检索排序错了**，还是  
- 因为**QA 太保守/太激进**，还是  
- 因为**Judge 自己的波动**。

这就是这份方法论说明的核心价值：  
当你看到 “j_overall 从 7.4 → 6.8” 时，能在 5–10 分钟内定位到**是哪一层出了问题**，而不是笼统地说“系统退步了”。  

