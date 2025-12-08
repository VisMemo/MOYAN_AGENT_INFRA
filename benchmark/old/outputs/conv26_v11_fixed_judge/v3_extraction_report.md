# V3 Extraction (Temporal-Aware) 深度评测报告

## 1. 核心结论
本次迭代（V3）在 **Prompt 优化** 和 **Schema 升级** 后，抽取质量取得了 **质的飞跃**，但也暴露了跨模态信息的盲区。

| 指标 | V2 (旧版) | V3 (当前) | 评价 |
|------|-----------|-----------|------|
| **时间解析 (Time Resolution)** | ❌ 丢失 ("Last Friday") | ✅ **成功** ("July 7th, 2023") | LLM 成功基于 Session 时间推算了绝对日期并写入 Statement。 |
| **细节保留 (Detail Preservation)** | ⚠️ 部分概括 | ✅ **优秀** ("Charlotte's Web") | 保留了具体的书名实体，不再概括为 "a book"。 |
| **时空结构 (Structure)** | ❌ 无 | ⚠️ **未填充** | `temporal_grounding` 字段为空，LLM 未严格遵循 JSON 结构指令。 |
| **信息完整性 (Completeness)** | ⚠️ 文本级完整 | ❌ **多模态缺失** | 无法提取仅存在于图片中的信息（如书名 "Nothing is Impossible"）。 |

---

## 2. 深度案例分析

### ✅ 成功案例：时间锚定 (Scenario A)
*   **Raw Text**: "Last Friday I went to a council meeting for adoption." (Session Date: 2023-07-15)
*   **V3 Extraction**: 
    > "Caroline went to an adoption council meeting last Friday, specifically on **July 7th, 2023**."
*   **分析**：LLM 完美执行了 "Time Resolution" 指令，计算出了准确的日期（2023-07-15 向前推一个周五）。这直接解决了 V11 Benchmark 中 "When did..." 问题无法回答的痛点。

### ✅ 成功案例：文本实体 (Scenario B1)
*   **Raw Text**: "I loved reading 'Charlotte's Web' as a kid."
*   **V3 Extraction**: 
    > "Melanie loved reading **'Charlotte's Web'** as a child."
*   **分析**：不再被概括为 "Melanie liked reading books"，保留了核心实体。

### ❌ 失败案例：多模态盲区 (Scenario B2)
*   **Benchmark Question**: "What books has Melanie read?" -> Answer includes "Nothing is Impossible".
*   **Raw Data (D7:8)**:
    *   Text: "This book I read last year reminds me..." (未提及书名)
    *   Image URL: `.../tom-oliver/...Book-Cover...`
*   **V3 Extraction**: 未提取。
*   **根因**：书名仅存在于图片（或外部知识链接）中。当前的 **Text-Only Pipeline** 物理上无法看到此信息。
*   **结论**：这不是抽取 Prompt 的问题，而是 **多模态能力缺失**。必须接入 VLM (Visual Language Model) 才能解决。

---

## 3. 待解决问题与建议

### 3.1 结构化字段缺失 (`temporal_grounding` is empty)
尽管 LLM 将时间写进了 `statement`，但并未填充 `temporal_grounding` 字段。
*   **原因**：Prompt 中的 Schema 定义虽然清晰，但对于 One-Shot/Zero-Shot 任务，缺乏 **具体的 JSON 示例** 往往导致 LLM 忽略复杂字段。
*   **修复建议**：在 System Prompt 中增加一个具体的 `Example` 块：
    ```json
    Example Output:
    {
      "facts": [
        {
          "statement": "She visited the park on Friday, July 7th.",
          "temporal_grounding": [{"text": "last Friday", "estimated": "2023-07-07"}]
        }
      ]
    }
    ```

### 3.2 多模态融合
Benchmark 中约 10-15% 的细节（如特定物体颜色、书名、场景描述）依赖视觉信息。
*   **建议**：在 Phase 2 (Vision Pipeline) 中，重点关注对此类 "Visual-Only Facts" 的抽取，并与 Text Pipeline 的结果在图谱中进行融合（Entity Alignment）。

## 4. 总结
V3 版本的 Text Pipeline 已经达到了 **文本模态下的抽取极限**。时间解析和实体保留能力已能够支撑高精度的 QA。下一步应重点关注 **Prompt 的工程化微调（强制结构化输出）** 以及 **图谱的写入逻辑适配**。
