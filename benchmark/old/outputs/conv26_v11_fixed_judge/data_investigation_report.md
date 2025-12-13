# V11 Fact Pipeline 深度数据调研报告：TimeSlice 与 粒度分析

## 1. 核心结论
经过对数据链路、图结构及提取质量的深度审计，我们发现：

1.  **TimeSlice 节点缺失（严重）**：虽然统一数据转换脚本（`convert_locomo_unified.py`）生成了 TimeSlice 节点，但由于当前 pipeline **只导入了 Fact（语义层），未导入 Event（情节层）**，导致 TimeSlice 节点及其与 Fact 的 `CONTAINS` 边完全不存在于数据库中。
    *   后果：无法进行基于时间的切片检索，所有 Temporal 问题只能依赖 Fact 文本中的模糊描述。

2.  **抽取粒度存在显著差距**：
    *   **时间粒度丢失**：原始对话中的相对时间（"Last Friday"）在抽取为 Fact 时被概括化或直接丢失，导致无法回答精确时间问题。
    *   **实体细节丢失**：部分具体实体（如书名 "Nothing is Impossible"）在抽取过程中被 LLM 忽略，导致回答 "Completeness" 失分。

3.  **Prompt 设计缺陷**：当前的抽取 System Prompt 侧重于“长期记忆”和“概括”，未强制要求保留“时间锚点”或“具体实体清单”，导致信息在源头丢失。

---

## 2. TimeSlice 节点排查

### 2.1 现状确认
*   **设计预期**：`TimeSlice` 节点代表一个 Session（如 `conv-26 Session 1`），通过 `CONTAINS` 边关联该会话中产生的所有 Fact。
*   **实际检查**：
    *   `locomo_fact_to_graph.py` 试图创建 `CONTAINS` 边，依赖 `events_unified.jsonl` 中的 TimeSlice ID。
    *   **但是**，`events_unified.jsonl` 中的 TimeSlice 节点 **从未被写入数据库**。
    *   因此，Neo4j 中 **TimeSlice 节点数量为 0**，`CONTAINS` 边数量为 0。

### 2.2 影响
没有任何结构化的时间信息可供检索器使用。Planner 即使想按时间过滤（如 "What happened in June?"），也无法通过图谱实现。

---

## 3. 抽取粒度与 Raw Data 对比

我们选取了两个典型场景进行对比分析：

### 场景 A：Caroline 的收养会议（时序丢失）
*   **Query**: "When did Caroline go to the adoption meeting?"
*   **Raw Event (D8:9)**: "Last Friday I went to a council meeting for adoption." (基准时间: 2023-07-15 → Last Friday = 7月7日或14日)
*   **Extracted Fact**: "Caroline went to a council meeting for adoption and it strengthened her determination to adopt."
*   **问题**：**"Last Friday" 被丢弃**。Fact 变成了无时间的陈述。
*   **结果**：LLM 无法回答具体日期，J-Temporality 得分 0。

### 场景 B：Melanie 读的书（细节丢失 + 检索失败）
*   **Query**: "What books has Melanie read?"
*   **Ground Truth**: "Nothing is Impossible", "Charlotte's Web"
*   **书名 1 "Charlotte's Web"**:
    *   **Raw**: "I loved reading 'Charlotte's Web' as a kid."
    *   **Fact**: "Melanie's childhood favorite book was 'Charlotte's Web'..."
    *   **状态**：**抽取成功**，但 **检索失败**（Top-30 未召回，可能是 Embedding 语义匹配问题）。
*   **书名 2 "Nothing is Impossible"**:
    *   **Raw (D7:8)**: (上下文中提到此书)
    *   **Fact**: **无**。没有任何 Fact 覆盖 `D7:8` 这一轮次。
    *   **状态**：**抽取漏失**。LLM 认为此细节不重要而忽略。

---

## 4. Benchmark vs. System Prompt 差距分析

### 4.1 Benchmark 要求 (Ground Truth)
LoCoMo 的 Ground Truth 设计具有**极高的细粒度**：
*   **精确时间**: "The friday before 15 July 2023"
*   **微小实体**: 特定书名、具体的短期计划。
*   **推理依赖**: 需要结合多个 turn 的线索（如 "Last Friday" + Session Date）。

### 4.2 当前抽取 Prompt (System Prompt)
*   **指令**: "Extract ALL long-term useful memories... facts, preferences, tasks, rules"
*   **缺陷**:
    1.  **未强调时间**: 没有指令要求保留 "when" 或 "temporal anchors"。
    2.  **未强调细节**: "concise natural-language description (1-2 sentences max)" 的要求可能导致 LLM 倾向于过度概括，丢弃"琐碎"但关键的实体名。
    3.  **Missing "Micro-Time"**: 只有 Session 级别的粗粒度时间（通过 metadata），没有 Fact 内部的时间细粒度。

---

## 5. 改进建议

### 5.1 修复 TimeSlice (P0)
*   **操作**：将 `events_unified.jsonl` 中的 `TimeSlice` 节点导入 Neo4j。
*   **预期**：支持按 Session 时间范围检索。

### 5.2 优化 Prompt (P1)
修改 `locomo_fact_extractor.py` 中的 Prompt：
1.  **显式要求保留时间状语**：
    > "If a fact is associated with a specific time (e.g., 'last Friday', 'in 2022'), YOU MUST include that time detail in the statement."
2.  **强制实体保留**：
    > "Preserve specific names of books, places, events, and people. Do not generalize 'Charlotte's Web' to 'a book'."

### 5.3 引入 Event (P2)
即使优化了 Prompt，LLM 也难以完美保留所有细节。
**终极方案**：同时检索 **原始 Event**。Event 保留了 100% 的原始信息（包括 "Last Friday"），QA LLM 可以结合 Event 和 Fact 进行精确回答。
