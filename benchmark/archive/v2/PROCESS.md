# PROCESS — Benchmark V2 (TKG-first experiment)

本目录是 **实验管线**，目标是在不破坏 `benchmark/scripts/*`（V1：LoCoMo → MemoryEntry 图）前提下，新增一条并行的 **V2：TKG-first** 路径，用于验证：

- 对话事实抽取如果直接以 TKG v1.0 认知层（`Knowledge`）为目标 schema，会不会在 LoCoMo 上更自然、更可解释；
- TKG 主图 + utterance index 的检索闭环是否成立；
- 在少量样本（1–2 个 sample）上，端到端 QA/J-Score 能否跑通并可对比。

---

## Cycle 1（2025-12-17）— V2 管线骨架落地（可测试、可并行）

### Why
- V1 benchmark 的 Step2/3/4 实际上是 **FactItem → MemoryEntry + links → /write** 的老范式；这能跑 LoCoMo，但不等于验证了 **TKG v1.0 主图**。
- 我们需要一条“并行实验”路径：**抽取 schema 直接面向 TKG**，写图走 `/graph/v0/upsert`，检索走 Memory 模块高级 API 的 `dialog_v1(backend="tkg")`，从而验证 TKG-first 的闭环。

### What（Files）
- 新增：`benchmark/archive/v2/step2_extract_knowledge_tkg_v1.py`
  - LLM 输出 `{"knowledge":[...]}`，每条必须包含 `source_turn_ids`（可回溯硬约束）。
  - Prompt：`benchmark/archive/v2/prompts/tkg_knowledge_extractor_system_prompt_v1.txt`
  - 解析与 schema：`benchmark/archive/v2/schema.py`
- 新增：`benchmark/archive/v2/step3_build_tkg_graph.py`
  - 读取 Step1 events.jsonl + V2 knowledge.jsonl
  - 输出：
    - `tkg_graph_upserts.jsonl`（GraphUpsertRequest JSON）
    - `tkg_utterance_index_entries.jsonl`（MemoryEntry JSON，`source="tkg_dialog_utterance_index_v1"`）
  - 复用 Memory 模块的纯构图函数：`modules/memory/domain/dialog_tkg_graph_v1.py`
  - 复用 utterance index builder：`modules/memory/domain/dialog_tkg_vector_index_v1.py`
- 新增：`benchmark/archive/v2/step4_import_tkg_to_db.py`
  - `/graph/v0/upsert` 写入主图
  - `/write` 写入 utterance index entries（用于 TKG 检索向量召回）
- 新增：`benchmark/archive/v2/step5_run_benchmark_highlevel.py`
  - 调 `modules.memory.retrieval(strategy="dialog_v1", backend="tkg", with_answer=True)` 做端到端
  - 可选启用 `LLMJudge.evaluate(...)` 输出软 J-Score
- 新增：`benchmark/tests/test_tkg_v2_graph_build.py`
  - 离线单测：验证 V2 Step3 能构造 TKG graph + utterance index 两类输出

### Test
- `python -m pytest -q benchmark/tests/test_tkg_v2_graph_build.py` → passed

### Status / Gaps
- 本 cycle 只保证“离线构图与导入脚本骨架可用、可测试”。
- 端到端跑 1–2 个 sample 的“真实 J-Score”仍依赖：
  - 可用的 LLM API key（抽取 + QA + Judge）
  - 本地 Memory API（Neo4j/Qdrant）可用
  - 网络访问（在受限环境下需要显式授权）

---

## Cycle 2（2025-12-17）— TKG-first 端到端基线（直连 Neo4j + Qdrant）

### Why
- V1/V2 原有 benchmark 流程在“写入侧”仍通过 Memory API 的 `/write` + 旧 MemoryEntry 图，TKG 只作为附属结构；
- 我们需要一条**真正 TKG-first** 的实验路径：  
  - 抽取：直接以 TKG 认知层 schema 为目标（Knowledge + source_turn_ids 等）；  
  - 写入：直接调用 `GraphService + Neo4jStore` 写 TKG 主图，`QdrantStore` 写 utterance 向量索引；  
  - 检索：使用 `retrieval(strategy="dialog_v1", backend="tkg", with_answer=True)`，而不是 `/search + MoyanMemoryQAAdapter`。

### What（Files / Code）
- 更新：`benchmark/archive/v2/run_end_to_end_two_samples.py`
  - **抽取层**：  
    - 继续复用 `TKG_KNOWLEDGE_PROMPT` + `parse_knowledge_json_v2`，使用真实 LLM（OpenRouter/DashScope）对 LoCoMo 对话抽取 `knowledge_items`（包含 `source_turn_ids`、`temporal_grounding` 等）。  
  - **构图层**：  
    - 使用 `build_dialog_graph_upsert_v1(...)` 将 `turns + knowledge_items` 映射为 `GraphUpsertRequest`（TKG v1.0 schema）；  
    - 通过 `GraphService(Neo4jStore(settings))` 直接调用 `upsert(...)` 写入 Neo4j（不再经过 Memory API `/graph/v0/upsert`）。  
  - **向量索引层**：  
    - 使用 `build_dialog_tkg_utterance_index_entries_v1(...)` 生成 utterance 级索引 `MemoryEntry`（`source="tkg_dialog_utterance_index_v1"`）；  
    - 通过 `_TkgBenchPort.write(...)` → `QdrantStore.upsert_vectors(...)` 直接写入 Qdrant `memory_text` 集合。  
  - **检索+QA+Judge**：  
    - 构造 `_TkgBenchPort` 实现 `MemoryPort` 的最小子集：  
      - `search(...)`：调用 `QdrantStore.search_vectors(...)`，使用 `SearchFilters`（tenant_id/user_id/memory_domain/source="tkg_dialog_utterance_index_v1"）；  
      - `graph_upsert_v0(...)`：委托 `GraphService.upsert(...)`；  
      - `graph_explain_event_evidence(...)`：委托 `GraphService.explain_event_evidence(...)`；  
    - 检索调用：  
      - `retrieval_dialog_v1(port, ..., strategy="dialog_v1", backend="tkg", with_answer=True, tkg_explain=True)`，完全复用 Memory 模块的高层检索编排（fact_search + utterance_search_tkg + trace + 融合）；  
      - QA：通过 `qa_generate=lambda sp, up: _call_llm_text(...)`，内部仍使用 `QA_SYSTEM_PROMPT_GENERAL` + `build_qa_user_prompt(...)`，与 benchmark V1 口径对齐；  
      - Judge：使用 `LLMJudge.evaluate_binary(...)` 计算二元正确率（LoCoMo Backboard 风格），输出 `binary_label`/`binary_correct`。

- 更新：`modules/memory/domain/dialog_tkg_vector_index_v1.py`
  - 为 TKG utterance 索引条目补齐 LoCoMo 兼容字段：  
    - `metadata["event_id"] = make_event_id(session_id, dia_id)`（如 `conv-26_D1_3`）；  
    - `metadata["dia_id"] = "D1:3"`；  
  - 目的：保证基于 TKG 索引的检索在 benchmark 指标计算时，仍然使用与 V1 相同的 event_id 语义。

### Test
- 单元测试（离线，不依赖外部服务）：  
  - `python -m pytest -q benchmark/tests/test_tkg_v2_graph_build.py`  
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_vector_index_v1.py`  
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v1.py`  
    - 覆盖：  
      - TKG utterance 索引构造的字段结构（含 `tkg_event_id` / `event_id` 一致性）；  
      - `retrieval(dialog_v1, backend="tkg")` 的调用路径：fact_search + utterance_search_tkg + trace_references + 融合 + explain。

### Status / Next
- 当前状态：  
  - V2 e2e 脚本在代码层面已经完全符合“写入：TKG-first（GraphService+Neo4j + Qdrant）/ 检索：dialog_v1(TKG backend)”的设计；  
  - 所有不依赖外部服务的单测均通过。  
- 待你本地环境执行的步骤（真实 LLM + Neo4j + Qdrant）：  
  1. 设置环境变量：`NEO4J_URI` / `NEO4J_USER` / `NEO4J_PASSWORD`，以及 Qdrant 相关 `QDRANT_HOST` / `QDRANT_PORT`；  
  2. 确保 `OPENROUTER_API_KEY` / `DASHSCOPE_API_KEY` （或 `run_pipeline.sh` 中硬编码的默认值）可用；  
  3. 运行：  
     ```bash
     uv run benchmark/archive/v2/run_end_to_end_two_samples.py \
       --samples conv-26,conv-30 \
       --sessions 1 \
       --tenant locomo_bench
     ```  
  4. 检查 `benchmark/outputs/v2_tkg_experiment/` 下的 `*.knowledge.json`、`results.jsonl` 与 `aggregate.json`，评估 TKG-first 路径在 LoCoMo conv-26/30 上的二元正确率与证据链质量。  
- 后续：  
  - 在这一条路径验证稳定后，再考虑将 TKG Knowledge 抽取 + 构图逻辑整合进 Memory 模块的对话写入高级 API，并逐步让对话检索默认走 `backend="tkg"`。***
