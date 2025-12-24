一、角色分工：你定目标和边界，我做拆解和落地

> 这是一套“人类架构师 + AI 工程助手”的协作范式：  
> 人类负责“要什么、为什么、到什么程度算合格”；AI 负责“怎么拆、怎么做、怎么自证正确”，并把全过程写进文档和测试里。

- **你（人类）负责的事情**
  - 定义阶段目标和长期方向：
    - 例如：“默认写 TKG + 默认搜 TKG”、“LLM fact 抽取是刚需不是可选”、“dialog_v1 直接迁到 TKG”；
    - 划清边界：哪些行为**绝不能破坏**（Never break userspace）、哪些是可以重构的内部实现。
  - 提供真实约束与评估口径：
    - 基于 L1–L5 检索/推理清单，而不是凭空想象 schema；
    - 指定 benchmark / harness / 真实问题场景作为验收标准。

- **我（AI）负责的事情**
  - 在你的目标和约束下：
    - 做系统化分析：先解释“现状在哪、目标在哪、差距是什么”；
    - 做分阶段拆解：按 Phase/Step 设计可执行路线（写入、检索、图、API、测试、文档）；
    - 做实现和自证：按“代码 → 测试 → 文档（PROCESS.md + 设计文档回写）”闭环推进。
  - 始终遵守 AGENTS 约束：
    - 模块边界清晰（domain / services / adapters / api）；
    - 不为了过测试去改测试语义，而是先判断“需求变了还是代码错了”；
    - 重要变更必须写入 `PROCESS.md` 与相关 docs，留下可追溯的技术决策。

---

二、顶层方法：先战略、后战术，再实现

- **1. 需求锚定：Linus 三问 + L1–L5 清单**
  - 每个阶段先回答三件事：
    1）这是来自真实场景的“真问题”，还是臆想出来的需求？  
    2）有没有更简单的实现路径（能否减少概念、减少分支）？  
    3）会不会破坏现有用法（Never break userspace）？
  - 用 L1–L5 检索/推理清单当“产品需求册”：  
    - 从“用户怎么回忆、怎么问问题”反推 schema / 图谱 / API，而不是先从 schema 空想。

- **2. 钱学森式分层：战略 → 战役 → 战术 → 实施**
  - 战略层：这一个大版本段解决哪一层问题？
    - v0.x：schema & graph 能力打基础；
    - v1.0：L1–L5 检索与推理场景端到端验收。
  - 战役层：拆成里程碑（v0.1–0.7–0.9–1.0），每个里程碑有清晰边界：
    - 本轮要补哪些节点/边；
    - 服务/API 需要具备什么能力；
    - L1–L5 里要覆盖到哪一层的问题。
  - 战术层：为每个里程碑列出“可落地验收条目”（具体脚本/测试），例如：
    - v0.2：真实 Neo4j 上 TimeSlice + CO_OCCURS 有脚本验证；
    - v0.5：TTL/门控有 API + 单测 + 软/硬 TTL 边界清晰；
    - v1.0：benchmark_v1 数据集 + L1–L5 查询脚本全部通过。
  - 实施层：每个任务严格走“实现 → 测试 → 文档（PROCESS.md）”闭环。

---

三、协作节奏：你控方向，我控收敛

- **1. 先共识，再开干**
  - 每当目标调整时（例如：  
    - “LLM fact 抽取从可选变为刚需”；  
    - “dialog_v1 不再和 TKG 并行，而是直接迁到 TKG 图上”），  
    我必须先用自己的话复述你的决策，直到你明确说“对，就是这个意思”为止。
  - 对重要主题（Memory 图 vs TKG 图、默认写 TKG、默认搜 TKG）：
    - 把“历史演进 → 现状 → 收敛路线”写入架构文档（比如 文本层设计路线图），避免以后再出现“看起来像两套路径”的歧义。

- **2. 小步实现，大步规划**
  - 规划层面：一次画到 v1.0 与长期收敛目标：
    - 写入侧：默认写 Memory + TKG + TKG 向量索引，长远以 TKG 为主真相源，Memory 图退化为兼容/缓冲层；
    - 检索侧：最终目标是 **dialog_v1 本身迁移到 TKG-first**，所有对话/视频/文本高阶检索都以 TKG 为基础。
  - 实现层面：每一步尽量只改一个关注点：
    - 先搞 Qdrant Filter 正确（tenant/user/domain/run/TTL），再搞 benchmark_v1 校验；
    - 先把 session_write 的 graph_upsert 做成可选能力，再改成默认开启，再加 TKG 向量索引。
  - 你负责兜底“别走过小步”：如果我只做了骨架没跑测试、没写 PROCESS，你会要求我收口后再进入下一步。

- **3. 环境与依赖当一等公民，不当“偶发错误”**
  - 代理问题：在 Qdrant/Neo4j 相关脚本中统一 NO_PROXY + trust_env=False，写进代码，不靠人记。
  - 依赖问题：pytest 插件、pydantic v2 等版本冲突，不绕开；必要时更新脚本/配置，而不是默默改行为。
  - 异步测试：用 pytest-asyncio 支撑 async 测试，而不是把 async 改回 sync 暴力规避。

---

四、用测试和 benchmark 定义契约，而不是“代码觉得对就行”

- **1. 单元测试 = 行为说明书**
  - Memory/Graph 关键行为（TTL、门控、权重、缓存、scoping、等价流转、dedup）都要有 unit test；
  - 对 Qdrant Filter 这类复杂逻辑，单测明确预期结构：
    - user_any vs user_all；
    - tenant_id 硬过滤；
    - 必要时加入 must_not 排除内部索引源（例如 `tkg_dialog_utterance_index_v1`）。

- **2. 集成测试 = 预生产验收**
  - 对 Qdrant/Neo4j 真实后端：
    - 用独立脚本（`scripts/benchmark_v1_dataset_ingest.py` / `*_queries.py`），而不是只靠 mocks；
    - benchmark_v1 系列当成“预生产验收脚本”：数据写入 + 查询场景一条龙。
  - 对话接入：
    - 用 LoCoMo 样本 + `session_write`/`retrieval(dialog_v1)` 对齐 benchmark adapter 的行为；
    - 确认 prompt/schema/ID 完全一致，避免“跑通但不可解释”的偏差。

- **3. 不通过“弱化测试”来通过测试**
  - 先诊断失败原因：
    - 若是需求变了（例如 timeslice 默认 bucket 调整）：  
      → 更新测试反映新的产品决策；
    - 若是实现 bug（tenant 下推缺失、threshold 没传、CO_OCCURS/TKG 边错误）：  
      → 改实现，而不是改测试规避。
  - 始终把测试当“用户空间的一种表达”：随意弱化，就是在破坏 userspace。

---

五、文档与过程记录：PROCESS.md 当“黑匣子”和时间线

- 每一轮重要变更，都要做到：
  1）在 `PROCESS.md` 写清楚：版本号/日期、变更范围、技术决策、测试方法和结果；  
  2）如果是架构级决策（例如：  
     - Qdrant user_any 策略调整、  
     - tenant_id 硬过滤、  
     - explain 缓存策略、  
     - dialog_v1 迁移到 TKG-first、  
     - LLM fact 抽取从可选升级为刚需），  
     要解释：为什么之前不行、现在改成什么、对用户空间的语义影响是什么；  
  3）把对应的测试文件和脚本名写清楚，让后来的 AI/人能从文档跳到代码，从代码跳回文档。

---

六、长期收敛目标：写入统一、检索 TKG-first

- **写入侧**  
  - 对话接入统一经 `session_write`：
    - 默认写 MemoryEntry + Edge（兼容、索引层）；
    - 默认写 TKG 图（GraphUpsertRequest → GraphService.upsert）；
    - 默认写 TKG UtteranceEvidence 向量索引（source 明确标记、默认在 /search 中被排除）；  
    - LLM fact 抽取视为“认知层刚需能力”，而不是可有可无的附加项。

- **检索侧**  
  - 短期：保持 `retrieval(strategy="dialog_v1")` 行为与 benchmark 完全一致，继续以 Memory 图为主，在此基础上站稳测试与指标。  
  - 中期：为 TKG-first 检索补齐桥接与索引（本次已实现 UtteranceEvidence 向量索引）；  
  - 长期：**直接把 dialog_v1 本身迁移到 TKG 图上**：
    - 向量召回 → TKG 节点（Event/UtteranceEvidence/TimeSlice）映射；
    - 证据扩展、重排、解释全部跑在 TKG 上；
    - Memory 图的 expand_graph 逐步退化成只读兼容/历史轨迹，最终可以封存。

---

一句话重述我们的协作方法论：

> 你用真实问题和长期目标拉着方向盘，我用分阶段规划、代码 + 测试 + 文档做“收敛器”；  
> 所有重大决策都要在测试和 PROCESS 里留下可追踪的证据，最终让写入与检索统一在 TKG 上，既不破坏 userspace，也不脱离 benchmark。 
