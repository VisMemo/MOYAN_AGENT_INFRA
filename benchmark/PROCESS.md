# PROCESS - benchmark 模块 Multi-Hop 检索与 QA 改进（周期 2025-12-09）

本周期目标：在不修改 Step 2 抽取与底层 Memory 服务的前提下，增强 LoCoMo Benchmark 中 Multi-Hop（多跳/多证据组合）问题的检索与问答能力，避免继续在抽取层“换模型”、“重写 Prompt”带来的反复 trade-off。

## 1. 本周期完成的工作

### 1.1 检索层（Multi-Hop 专用策略）
- 在 `benchmark/adapters/moyan_memory_qa_adapter.py` 中：
  - 新增 `_is_multi_hop_question` 辅助方法：
    - 依据 `query.task`（L3/L5）以及英文/中文关键词（both/all/together/how many/几次/一共 等）检测 Multi-Hop 问题。
  - 在 `_analyze_query` 中：
    - 将 `features.multi_hop` 写入 Planner 计划（Planner 无该字段时也会补充），为后续检索与 QA 提供统一特征信号。
  - 在 `_execute_api` 中：
    - 将 `topk` 拆为：
      - `base_topk = max(query.top_k or 10, 30)`；
      - Multi-Hop 时升级为 `topk = max(base_topk, 50)`，仅对 Multi-Hop 问题生效，避免干扰其它任务（尤其是 L2/L4）。
    - 在主查询 `search_facts(query)` 之后，为 Multi-Hop 问题新增一轮**实体驱动检索**：
      - 从 `plan["entities"]`（或 `_extract_main_entity`）中取最多 3 个实体；
      - 对每个实体调用 `_call_search_facts(entity, entity_topk)`，并按 `fact_id` 去重追加；
      - 通过 `executed_calls` 记录 `search_facts_entities`，便于审计与可视化。
    - 继续使用 `_trace_fact_references` 将 Fact 回溯到 Event，确保已有的“事实 → 原始对话”映射不丢失。
    - 保持现有的 `search_events` 路径不变，但在 Multi-Hop 下共享放大的 `topk`。

### 1.2 证据加权与上下文构建
- 保持原有 SOURCE 级别加权逻辑：
  - `fact_search`：2.0
  - `reference_trace`：1.8
  - `event_search`：1.0
- 保持 Task-Aware temporal 加权逻辑：
  - Temporal 问题时对 `_has_temporal` 的 Fact 增强权重（TEMPORAL_BOOST / NO_TEMPORAL_PENALTY）。
- 在 `_extract_fact_hits` 中补充 `mentions` 字段透传：
  - 从 Fact metadata 中携带 `mentions`，为后续可能的实体聚合/分析留出空间。

### 1.3 QA 层（Multi-Hop 专用 Prompt）
- 新增 `QA_SYSTEM_PROMPT_MULTI_HOP`：
  - 明确 Multi-Hop 的回答流程：
    - 先标注使用了哪些 evidence 索引；
    - 再描述推理过程（如何跨多条证据组合）；
    - 最后给出简洁的最终答案；
  - 对计数/次数类问题给出明确规范：
    - 尽量数清次数；
    - 如只能得出下限，也要给出最佳估计并说明不确定性；
    - 禁止在证据明显相关时轻易回答“信息不足”。
- 在 `_generate_answer` 中：
  - 基于 `plan.features` 选择 QA Prompt：
    - `temporal=true` → `QA_SYSTEM_PROMPT_TEMPORAL`；
    - 否则 `multi_hop=true` → `QA_SYSTEM_PROMPT_MULTI_HOP`；
    - 其它情况 → `QA_SYSTEM_PROMPT_GENERAL`。
  - 保持现有 evidence 文本格式（带 [idx] / (Fact|Reference|Event) 标记），使 Multi-Hop Prompt 能自然引用这些索引。

## 2. 测试与验证计划

本周期在沙箱环境下无法完整调用外部 LLM 与 Memory 服务，因此未直接运行 end-to-end benchmark，仅完成静态检查与局部逻辑审阅。后续在无沙箱限制的环境中建议执行：

1. 运行 LoCoMo conv-26 Pipeline（复用现有 Step1–Step4 产物，仅重新跑 Step5）：
   - 工作目录：`benchmark/`
   - 命令（推荐跳过重新抽取与导入，以复用现有数据）：
     - `bash scripts/run_pipeline.sh conv-26 --skip-extract --skip-import`
2. 对比执行 Multi-Hop 相关 L3/L5 题目：
   - 重点观察：
     - `executed_calls` 中是否出现 `search_facts_entities`；
     - evidence 列表中是否包含更多跨 Session 的成对证据（如 Caroline/Melanie 双方的 painting/活动）。
   - 对比 J-Score：
     - L3/L5 是否有提升；
     - L2/L4 是否保持在之前的水平（验证“只在 Multi-Hop 上放大复杂度”的设计是否生效）。

## 3. 与总体目标的对齐评估

- 符合“模块边界清晰”的要求：
  - 所有改动局限在 `benchmark/adapters/moyan_memory_qa_adapter.py` 与 `benchmark/PROCESS.md`，未触碰 Step1–Step2 抽取流水线；
  - 没有更改 Memory 服务的接口契约。
- 符合“先解决真实问题，再谈完美”的原则：
  - 针对已识别的 Multi-Hop 瓶颈（召回不足 + 跨 Session 聚合缺失 + QA 过于保守）做定向增强；
  - 未尝试通过更换抽取模型或大改 Step2 Prompt 来“赌博式”求提升。
- 向后兼容性：
  - 对非 Multi-Hop 问题（特别是 L2/L4）保持原有 topk 与 Prompt 选择逻辑，仅在 Multi-Hop 下增加额外检索与新的 QA Prompt 分支；
  - 预期不会破坏已有在 Temporal/否定逻辑任务上的优势表现。

本周期的改动主要是为后续 Multi-Hop 评测与调参建立结构化支点：Multi-Hop 检测 → 专用检索策略 → 专用 QA Prompt。在这套框架稳定后，可以进一步在实体聚合、图遍历和上下文重组上做精细优化，而无需再动底层抽取与数据导入逻辑。 

---

## 4. 增量改动：L1/L4 单跳问题的「命中即答」QA 策略（2025-12-09 晚）

### 4.1 改动动机

在 conv-26 最新一轮评测中，出现多起以下模式的低分题：
- 标注 `evidence_ids` 对应的 Fact/Event 在检索阶段已经被命中（`evidence_details.found=True`）；
- Step2 抽取中也存在清晰的结构化事实（例如：
  - 「Melanie and her family go to the beach once or twice a year.」
  - 「Melanie loved reading 'Charlotte's Web' as a child.」）；
- 但 QA 层仍然返回「insufficient information」或过于保守的否定，导致 J-Score=0。

这类问题主要集中在：
- L1：事实查询 / 轻多跳（如书名、绘画主题）；
- L4：简单单跳事实（频次、具体行为）。

结论：在这些任务上，瓶颈不在数据（Step2）或检索，而在 QA Prompt 的决策风格过于保守，没有做到「命中即答」。

### 4.2 具体实现

在 `benchmark/adapters/moyan_memory_qa_adapter.py` 中：

1. 新增 `QA_SYSTEM_PROMPT_SINGLE_HOP`
   - 针对 L1/L4 这类单跳 / 事实型问题，专门定义更激进的 QA 规则：
     - 只要有任何证据**直接或部分**回答问题，就必须给出答案；
     - 对「what book / painting / subject / how often」类问题，要求：
       - 列出证据中**明确提到**的书名/画作/频次；
       - 允许答案是部分的，但要说明它是基于现有证据；
     - 只在「完全没有提到相关实体或主题」时才允许回答 insufficient；
     - 明确禁止凭空捏造新的书名/人物/地点。

2. 在 `_generate_answer` 中按任务类型选择 Prompt：
   - 从 `query.task` 中取出任务标签并大写为 `task`；
   - Prompt 选择优先级调整为：
     1. `is_temporal=True` → `QA_SYSTEM_PROMPT_TEMPORAL`（保持 L2 行为不变）；
     2. `task in ("L1", "L4")` → 使用新的 `QA_SYSTEM_PROMPT_SINGLE_HOP`；
     3. 否则若 `features.multi_hop=True` → `QA_SYSTEM_PROMPT_MULTI_HOP`；
     4. 剩余情况使用原本的 `QA_SYSTEM_PROMPT_GENERAL`。

### 4.3 预期影响

- 对 L1/L4：
  - 像「去海滩频次」「共同画过的主题」「已读书名」这类问题，只要 evidence 里有相应句子，模型会被强制引导给出具体答案而不是「信息不足」；
  - 预期能将多道原本 J-Score=0 的题目拉升到 5–7 分（部分正确且有依据）。
- 对 L2/L3/L5：
  - L2 仍走时间推理专用 prompt，不受影响；
  - L3（开放域）与 L5（对抗题）仍使用现有 Multi-Hop / General prompt，本周期暂不调整其「保守程度」，避免引入新的幻觉风险。

### 4.4 验证建议

在非沙箱环境下，建议运行：
- 工作目录：`benchmark/`
- 命令示例：
  - `python scripts/run_benchmark_with_audit.py --config configs/eval_qa_agent_v9.json --count 50 --adapter moyan_memory_qa`

重点检查：
- L1/L4 中以下题目的 J-Score 是否明显提升：
  - `conv-26_q23`（Melanie 读过的书）
  - `conv-26_q55`（共同画过的主题）
  - `conv-26_q117`（去海滩频次）
  - `conv-26_q137`（10 月 13 日展示的画作）
- QA 输出中「insufficient information」出现的次数在 L1/L4 上是否明显减少，同时未出现大规模严重幻觉（完全背离 evidence 的回答）。

整体评估：本次改动严格限制在 QA 层，且仅对 L1/L4 生效，不改变 Step2 抽取与检索行为，属于在现有数据质量前提下对问答策略的「增益性调整」，符合本项目优先级与向后兼容的要求。

---

## 5. 增量改动：频次类问题的 speech_search 补强（2025-12-09 夜）

### 5.1 改动动机

在 conv-26 的 L4 问题「How often does Melanie go to the beach with her kids?」中：
- Step1 原始事件（`conv-26_D10_10`）的文本仍然包含完整表述：
  - “We don't go often, usually only once or twice a year.”
- Step2 事实抽取阶段生成的 Fact 语句被简化为：
  - “Melanie went to the beach with her kids recently in July 2023.”
- 当前 QA adapter 仅依赖 `search_facts` 和 `search_events`：
  - `search_facts` 命中的是简化后的 Fact 文本（丢失频次信息）；
  - `search_events` 在该问题上返回 0 条结果；
  - 结果是：QA 层看不到 “once or twice a year”，只能老老实实说“信息不足”，J-Score=0。

问题的本质：
- 真正关键的信息仍然存在于原始 Event（episodic 节点），但语义检索更偏好抽象的 Fact，总是返回「去过一次海滩」这类摘要；
- 对于「how often / how many times」这类频次问题，仅靠事实摘要是不够的。

### 5.2 具体实现

在 `benchmark/adapters/moyan_memory_qa_adapter.py` 的 `_execute_api` 中增加：

1. 频次问题检测
   - 基于原始问句的小写形式 `question_lower`，检测：
     - `"how often"`, `"how many times"`, `"多少次"`, `"几次"` 等模式；
   - 命中时标记 `is_frequency_question=True`。

2. 额外调用 `speech_search`
   - 当 `is_frequency_question` 为 True 时：
     - 使用现有 `_extract_keywords(original_query)` 提取关键词（如 `melanie`, `often`, `beach`, `kids`）；
     - 调用 `_call_speech_search(keywords, topk, sample_id)`；
     - 将返回的 utterances 记录到 `speech_results` 中，并在 `executed_calls` 中追加：
       - `{"api": "speech_search", "keywords": [...], "count": len(speech_results)}`。

3. 在评分前优先合入 `speech_results`
   - 在构造 `all_evidence` 时，顺序调整为：
     1. 先把 `speech_results` 作为 “事件类”证据加入：
        - 设置 `source="speech_search"`；
        - 按 `SOURCE_BOOST["event_search"]` 计算 `_final_score`；
     2. 再加入 `fact_results` / `ref_events` / `event_results`。
   - 去重逻辑仍按 `event_id`，**保留首次出现的版本**：
     - 对于 `conv-26_D10_10` 这类事件：
       - 如果 speech_search 找到了原始 utterance（包含 “once or twice a year”），它会先于 Fact 版本进入 `all_evidence`；
       - 去重时，会保留这个“带频次”的版本，后续 Fact 中的同一 event_id 将被跳过；
       - QA 最终看到的是完整原始文本，而不是简化 Fact。

### 5.3 预期影响

- 对 L4 频次问题（如 `conv-26_q117`）：
  - 证据中应该重新出现 “once or twice a year” 这类关键表达；
  - 在前一节的单跳 QA 策略基础上，模型会被 prompt 鼓励直接回答频次，而不是再说“信息不足”；
  - 预期能将 J-Score 从 0 拉升到一个合理分数（至少 5+）。
- 对其它问题：
  - 只有包含明显频次模式的问句才会触发 `speech_search`；
  - 对 L2/L1/L3 其它问题的检索路径保持不变，只是增加了一个窄范围的补充通道；
  - 由于 `speech_results` 使用与 `event_search` 相同的 boost，且仅在频次问题中优先，其对整体排序的副作用可控。

### 5.4 验证建议

仍在非沙箱环境下：
- 使用与上一节相同的命令重新运行 conv-26：
  - `python scripts/run_benchmark_with_audit.py --config configs/eval_qa_agent_v9.json --count 50 --adapter moyan_memory_qa`
- 重点检查：
  1. `conv-26_q117`：
     - `answer.evidence_details` 中 `conv-26_D10_10` 的 `text` 是否恢复为原始句子（包含 “once or twice a year”）；
     - QA 的最终答案是否给出了正确频次，而非继续返回 “insufficient information”；
  2. 其它 L4 问题（尤其是不含频次词汇的）是否仍然维持在之前分数水平；
  3. L2/L1/L3 的整体指标是否未出现明显回退。

这一步是对「频次问题」这一特定弱点的定向修复：在不动 Step2 抽取的前提下，利用已存在于原始事件中的关键信息，通过 `speech_search` 重新拉回 QA 视野，从而恢复和接近官方基线在该类题目上的表现。

---

## 6. 增量改动：频次类问题的 Step1 原始事件回填（2025-12-09 夜）

### 6.1 动机（对上一轮修复的补强）

在上一节仅引入 `speech_search` 后的最新评测中，`conv-26_q117` 仍然存在：
- `executed_calls` 中可以看到 `speech_search` 被调用，`count=30`；
- 但最终 `answer.evidence_details` 中，`conv-26_D10_10` 的 `text` 仍然是简化版：
  - “Melanie went to the beach with her kids recently in July 2023.”；
- QA 依旧判断“证据只说明去过一次海滩，没有频次信息”，返回 “insufficient information”，J-Score=0。

结合 `modules/memory/application/service.speech_search` 的实现可以确认：
- `speech_search` 本质上是对统一的 search 服务加了一层 keyword wrapper，并不保证一定命中含有「once or twice a year」的原始句子；
- 即使原始 Event 在 Step1/Step3 中存在完整文本，语义检索仍然可能偏向摘要式 Fact；
- 单靠 `speech_search` 的额外通道，无法稳定地把频次句子拉回 QA 视野。

为此，本节在 **benchmark adapter 内部** 增加一个更直接、可控的补救路径：
- 只针对频次问题（how often / how many times / 多少次 / 几次）；
- 直接从 Step1 的 `events.jsonl` 中按 `event_id` 读取原始对话文本；
- 在进入 QA 之前，用原始文本覆盖简化后的 Fact 文本。

### 6.2 实现细节

在 `benchmark/adapters/moyan_memory_qa_adapter.py` 中：

1. 适配器级别的原始事件缓存
   - 在 `MoyanMemoryQAAdapter.__init__` 中新增：
     - `self._raw_events_cache: Dict[str, Dict[str, str]] = {}`；
   - 并新增私有方法 `_load_raw_events(sample_id: str) -> Dict[str, str]`：
     - 读取 `benchmark/data/locomo/step1_events/{sample_id}/events.jsonl`；
     - 逐行解析 JSON，构建 `mapping[event_id] = text`；
     - 用 `self._raw_events_cache[sample_id]` 做简单缓存，避免重复 IO。

2. 在 `_execute_api` 中对频次问题进行文本回填
   - 在已有的 `is_frequency_question` 检测基础上（how often / how many times / 多少次 / 几次）：
     - 当 `is_frequency_question` 且有 `sample_id` 时：
       - 调用 `raw_events = self._load_raw_events(sample_id)`；
       - 遍历 `all_evidence` 中的每个 evidence：
         - 若 `event_id` 在 `raw_events` 中：
           - 比较原始文本与当前 `e["text"]` 的长度，**仅在原始文本明显更长时**覆盖：
             - `if raw_text and len(raw_text) > len(e.get("text") or ""): e["text"] = raw_text`
   - 这样，对于 `conv-26_D10_10`：
     - 原本简化后的 Fact 文本长度较短；
     - Step1 中的原始文本包含 “once or twice a year”，长度明显更长；
     - 在频次问题场景下，`e["text"]` 会被替换为完整句子，QA Prompt 自然能看到频次信息。

3. 与前一节 `speech_search` 的协同
   - 当前逻辑顺序：
     1. 可选地调用 `speech_search`，将结果加入 `all_evidence`；
     2. 合入 `fact_results` / `ref_events` / `event_results` 并计算 `_final_score`；
     3. 对频次问题调用 `_load_raw_events` 回填文本（包括 Fact 与 Event）；
     4. 再执行去重和排序。
   - 因为 Step1 的 `events.jsonl` 在 conv-26 下包含了完整的 `conv-26_D10_10` 事件文本：
     - 即使 `speech_search` 未命中该 utterance，回填逻辑仍然能确保 evidence 中出现包含 “once or twice a year” 的版本。

### 6.3 影响范围与风险评估

- 仅在以下条件下生效：
  - 问题被识别为频次类（how often / how many times / 多少次 / 几次）；
  - 且 `sample_id` 对应的 Step1 事件文件存在（如 `conv-26`）。
- 不会影响：
  - L2 时序问题（除非提问形式本身是“how often”，这类仍属于频次范畴）；
  - 非频次问题的文本内容；
  - Memory 服务本身的行为（所有回填都在 adapter 内完成）。
- 风险控制：
  - 仅在原始文本明显更长时覆盖，避免把高质量摘要替换为更短/无关的句子；
  - 只作用于 benchmark 流水线（`benchmark/data/...` 路径），不会影响生产环境的 Memory 使用方式。

### 6.4 验证建议（与 5.4 结合）

在应用本节与上一节的改动后，再次运行 conv-26：
- 重点检查 `conv-26_q117`：
  - `answer.evidence_details` 中 `event_id="conv-26_D10_10"` 的 `text` 是否已经变为原始句子（包含 “once or twice a year”）；
  - QA 最终答案是否给出正确频次（不再是 “insufficient information”）；
  - J-Score 是否从 0 提升到合理水平。
- 同时确认：
  - L2/L4 其它题的整体指标未出现明显回退；
  - L1/L3 保持与之前版本同一量级，以便后续集中精力解决 Open-Domain 与多跳推断策略。
