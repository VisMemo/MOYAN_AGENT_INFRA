# V7 后续提升方向（基于 conv-26 V2 Gemini Judge 结果）

本节基于 `conv26_v2_gemini_judge_50/summary.csv` 与逐题结果，重点聚焦 Multi-Hop (L1) 与 Open-Domain (L3) 分数偏低的问题，给出原因分析与下一步优化方向。

当前核心指标（conv-26, 50 题采样）：

- J-Overall (binary)：**75.6%**  
- Multi-Hop (L1)：**60.0%** (6/10)  
- Open-Domain (L3)：**66.7%** (2/3)  
- Single-Hop (L4)：86.7%  
- Temporal (L2)：88.9%  
- Adversarial (L5)：69.2%

---

## 1. Multi-Hop (L1) 分数偏低的原因与分析

### 1.1 错误样例类别拆分

在本次 10 道 L1 题里，有 4 题被 Judge 判为 WRONG，集中在三类问题：

1. **共现主题 / 交集型 Multi-Hop**  
   - 例：`conv-26_q55` – “What subject have Caroline and Melanie both painted?”  
   - 事实：  
     - Caroline 有 sunset 画作；  
     - Melanie 也有 sunset 画作；  
   - 现状：  
     - 检索能各自找到 “Caroline painted a sunset…” 和 “Melanie painted a sunset…”；  
     - QA 没做“交集”推理，只看到“她们都画画”，结论是“没有明确共同 subject”，答 “insufficient information”；  
   - 结论：**缺少真正的 Multi-Hop 聚合逻辑**（从多条 fact 求交集）。

2. **计数 / 聚合型 Multi-Hop**  
   - 例：`conv-26_q40` – “How many times has Melanie gone to the beach in 2023?”  
   - 事实：  
     - 有 “once or twice a year” 的偏好性描述；  
     - 有至少一次明确的 beach event；  
   - 现状：  
     - facts 中没有被规范化为「2023 年两次」这类精确计数；  
     - QA 在 evidence 不明确时选择保守：“at least once”；  
   - 对 LoCoMo Judge 来说，“at least once” 与 gold 的具体次数不等价 → WRONG；  
   - 结论：**Step2 抽取未给出结构化次数 + QA 不敢给明确数值**，导致计数题系统性偏低。

3. **实体粒度 / 过度抽象化**  
   - 例：`conv-26_q11` – “Where did Caroline move from 4 years ago?”  
   - 事实：包含 “Sweden” 和 “home country” 两种表述；  
   - gold：Sweden；  
   - 现状：QA 只回答 “her home country”，Judge 按严格等价视为 WRONG；  
   - 结论：**在有具体实体名时，QA 不应退回到抽象描述**，否则二元 Judge 会判错。

4. **答案过宽 / 噪声过多**  
   - 例：`conv-26_q56` – “What symbols are important to Caroline?”  
   - 现状：QA 把几乎所有象征性元素都堆上去（画、花、项链、自然…），与 gold 中的“关键 symbol 集合”不完全一致；  
   - Backboard Judge 只看是否对齐关键 fact，而不是覆盖尽可能多的背景 → 容易判 WRONG。  

### 1.2 总结：L1 低分的本质

- **Multi-Hop 能力本身仍偏“单跳 + 聚合不到位”**：
  - 检索能找回单条 fact，但没有在 QA 层做“交集 / 计数 / 规范实体”的组合；  
  - 结果是：  
    - 有证据，但只能回答 “insufficient information”；  
    - 或给出过于宽泛的答案，不符合 gold 的精确实体/次数。
- **样本数少放大了这几类问题的影响**：  
  - L1 只有 10 题，4 题集中在上述模式 → 直接把 Multi-Hop 压到 60%。

---

## 2. Open-Domain (L3) 分数偏低的原因与分析

当前 L3 只有 3 题，其中 1 题被判 WRONG（66.7%）：

- `conv-26_q59` – “Would Caroline be considered religious?”  
  - gold 倾向：LoCoMo 官方通常给 “Likely no” 一类的回答（基于她与宗教保守派的互动）；  
  - 我们答案：**“insufficient information”**，即拒绝判断；  
  - 在 Backboard 口径下，这是典型的 Open-Domain 推断题：  
    - 有明显倾向性证据，就算是“合理猜测”也应该给一个方向，而不是说信息不足；  
  - 结论：  
    - **问题不是 evidence 缺失，而是我们的 QA 策略刻意保守**；  
    - 在 LoCoMo 的标准中，这种保守会被视为错误。

另外两道 L3（Dr. Seuss 书 / 政治立场）都被 Judge 判为 CORRECT，说明抽取和 QA 基本有能力做合理推断。

### 2.1 总结：L3 低分的本质

- L3 的主要问题不在检索，而在**“是否敢猜”**：  
  - 对宗教、身份这类问题，我们现在倾向说 “insufficient information”；  
  - 而 LoCoMo / Backboard 的评估，希望模型在证据有明显倾向时给出一个 plausible answer。  
- 样本太少（3 题），只要有 1 题保守，就会被放大成 66.7%。

---

## 3. 下一步优化方向（针对 L1 / L3）

### 3.1 Multi-Hop (L1)：让“多条 fact 组合”真正发生

**方向 A：显式 Multi-Hop 聚合逻辑**

- 在 adapter 或 QA 前增加一个轻量级的 Multi-Hop 聚合模块，针对典型模式做显式处理：
  1. **共同 subject（交集）**：
     - 从 evidence 中抽出 `(speaker, subject)` 对（如 “Caroline – sunset painting”，“Melanie – sunset painting”）；  
     - 对同一 subject 计数 >= 2 的，作为 “双方都出现的主题”；  
     - 若存在唯一 subject，直接输出该 subject 作为答案。  
  2. **计数问题**：
     - 检测问题中 “how many times / how often”等模式；  
     - 从 facts 中抽取 `event_type="beach_visit"` 等事件，按年份过滤；  
     - 计数后给出明确数字（或很接近的范围，如 “twice”），避免 “at least once”。  

**方向 B：加强 Step2 抽取对次数/交集的支持**

- 对像 “once or twice a year”“every summer” 这类描述，要求抽取模型生成：
  - 明确的 `count` 字段（可选）；  
  - 或额外的 fact，如 “Melanie typically goes to the beach twice a year”。  
- 这样在 QA 时就有更结构化的依据，而不是只靠一句模糊描述。

**方向 C：实体优先级与规范化**

- 对于 “home country” vs “Sweden” 这种 case：  
  - 在 facts/QA 中明确偏向实体名（country name）而不是泛化描述；  
  - 可以通过一个简单规则：  
    - 若同一 fact 中同时出现具体国家名和 “home country”等泛词，回答时优先使用具体名。

### 3.2 Open-Domain (L3)：策略对齐 Judge 期望

**方向 A：为 L3 提供专用 Open-Domain QA Prompt**

- 当前 QA 使用统一 GENERAL prompt，对 L3 没有特殊策略；  
- 建议增加 L3 专用 QA Prompt，规则包括：
  - 如果 evidence 中对某个倾向（Dr. Seuss / political leaning / 是否宗教）有明显 signal：  
    - **不要轻易说“insufficient information”**，给出 “Likely yes/no” 这类答案；  
  - 对明显缺乏依据的题，才使用 “insufficient information”；
  - 引导模型在解释中说明依据（方便人工审阅）。

**方向 B：L3 判定时可加入额外规则（可选）**

- 在评估或分析阶段，单独统计：
  - L3 中回答 “insufficient information” 的比例；  
  - 其中有多少其实存在明显倾向性 evidence。  
- 如果发现模型在 L3 上过于保守，可以选择：  
  - 进一步强化 prompt；  
  - 或者在后续版本中引入一个“Open-Domain 专用 Judge”，接受保守回答为“部分正确”（这属于研究向实验，不影响当前 LoCoMo 对齐版）。

---

## 4. 总结：V7 的 Multi-Hop/Open-Domain 下一站

1. **Multi-Hop 的 60%** 主要暴露的是：  
   - 交集/计数型题目缺少真正的 Multi-Hop 聚合逻辑；  
   - 有 evidence 但不敢给精确答案，或者给了过于泛化/宽泛的实体描述。

2. **Open-Domain 的 66.7%** 更多是策略问题：  
   - Judge 希望模型在有明显倾向时敢于给 “likely yes/no”；  
   - 我们当前的 QA 在敏感话题上选择保守，从评测角度看就是“漏答”。

3. **下一步 V8/V9 优先事项**（针对这两个维度）：

- V8：  
  - 在 adapter 里加一层轻量 Multi-Hop 聚合（交集 + 计数 + 实体规范化）；  
  - 为 L3 配置专用 Open-Domain QA Prompt，降低“保守拒答”比例。
- V9：  
  - 结合更多 sample（不止 conv-26）跑全量评测，确认这些改动在 10 个 LoCoMo 会话上的泛化效果；  
  - 再根据新的 Multi-Hop/Open-Domain 曲线决定是否需要更强的 Planner 或专门 Multi-Hop 模块。

这份 IMPROVEMENT_PLAN 作为 V7 的“问题清单 + 改进方向”，建议与 `COMPETITIVE_COMPARISON.md` 一起保存，用于后续版本评审与回归对比。 

