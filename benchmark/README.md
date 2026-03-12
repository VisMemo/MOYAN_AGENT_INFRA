# LoCoMo Benchmark Pipeline

## 0. Memory Showcase (Product Demo)

如果你要的是“给外部用户快速试一下 Memory 到底有没有效果”，不要先跑 LoCoMo benchmark，直接用展示脚本：

```bash
python benchmark/showcase/memory_showcase.py --api-token <YOUR_TOKEN>
```

这个脚本会：

1. 自动加载内置的中文多会话记忆包；
2. 自动执行 ingest；
3. 自动跑一组预设 QA；
4. 用内置标准答案做确定性评分；
5. 只输出一份 `showcase_report.md`。

设计目标不是“跑 CI”，而是让第一次试用的人在几分钟内建立直觉：

- 记忆有没有写进去；
- 问答能不能答对；
- 在偏好更新 / 时间变更 / 跨会话问题上是否稳定。

> 注意：这份 showcase 报告是产品化体验报告，不是论文 benchmark。
> Showcase 相关脚本和体验包统一放在 `benchmark/showcase/` 目录下。

## 0. E2E HTTP Benchmark (Recommended)

这是最新的端到端测试工具，直接调用 Memory Service HTTP API (`/ingest/dialog/v1` 和 `/retrieval/dialog/v2`)，模拟真实集成场景。

它不依赖手动分步脚本，而是直接完成：
1.  **Ingest**: 将 LoCoMo 对话通过 HTTP API 推送给 Service。
2.  **Execute**: 等待 Service 后台处理完成（Graph + Vector 构建）。
3.  **Retrieval & QA**: 对 LoCoMo 问题进行 HTTP 检索测试。
4.  **Judge**: 使用 LLM Judge 计算准确率。

### 运行方式

```bash
# 进入项目根目录
source .venv/bin/activate

# 启动 Server (如果尚未启动)
python modules/memory/api/server.py &

# 运行 E2E Benchmark (自动生成 output 目录)
python benchmark/scripts/e2e_http_benchmark.py \
  --sample-id conv-26 \
  --memory-policy user \
  --overwrite-existing \
  --with-answer \
  --judge \
  --concurrency 5 \
  --timeout-seconds 600
```

### 0.1 SaaS 模式适配 (Cloud Benchmark)

该脚本支持直接对云端 SaaS 服务进行压测。当 `--api-token` 以 `qbk_` 开头时，脚本会自动切换为 SaaS 模式：
*   **API 路径**：自动使用短路径 `/ingest`, `/retrieval`。
*   **Header**：自动使用 `x-api-key`，并在提供 `--tenant` 时附带 `X-Tenant-ID`（可选）。
*   **执行逻辑**：Ingest 后自动跳过显式 `execute` 步骤，改为轮询等待云端自动执行完成。

**SaaS 运行示例**：

```bash
# 确保环境中有 Judge 所需的 Key (如 OPENROUTER_API_KEY 或其他配置)
export DASHSCOPE_API_KEY="sk-..."  # 视本地配置而定

python benchmark/scripts/e2e_http_benchmark.py \
  --base-url "https://zdfdulpnyaci.sealoshzh.site/api/v1/memory" \
  --api-token "qbk_874576a0933445908668b2e31b13abb3" \
  --sample-id conv-26 \
  --skip-session-write \
  --with-answer \
  --judge \
  --concurrency 5 \
  --run-tag "saas_test"
```

> **注意**: SaaS 模式下的 Judge 仍然是在**本地运行**的。请确保本地环境配置了 `memory.config.yaml` 中指定的评测模型 Provider (如 OpenRouter/Gemini) 所需的 API Key。脚本已放宽启动检查，但如果 Key 无效，Judge 可能会在运行时报错。

### 常用参数

*   `--sample-id`: 指定测试样本，如 `conv-26`。用 `0` 跑所有样本。
*   `--concurrency`: 并发检索数（建议 5-10）。
*   `--query-retries`: 检索失败重试次数（默认 2）。
*   `--fail-fast`: 首次失败即停止（用于调试）。
*   `--skip-session-write`: 如果数据已导入，跳过 Ingest 阶段，直接跑检索。
*   `--output-dir`: 指定输出目录（默认自动生成 `benchmark/outputs/run_<seq>_<ts>_<sample>_<tag>`）。
*   `--run-tag`: 为自动生成的目录添加自定义标签（如 `baseline`, `fix-bug`），方便识别。

### 结果分析

运行结束后，脚本会自动生成详细报告（Markdown）和聚合数据（JSON）。
你也可以使用分析工具手动分析：

```bash
python benchmark/scripts/analyze_benchmark.py benchmark/outputs/run_YYYYMMDD_HHMMSS_conv-26/results_conv-26.jsonl
```

---

## 1. 目标与范围

- 针对 LoCoMo 数据集，评估 **记忆系统 + 检索 + QA** 的端到端效果。  
- 所有评分 **对齐官方 LoCoMo / Backboard 口径**：  
  - 每题只判 `CORRECT` / `WRONG`；  
  - 对所有题求平均得到各类 J‑Score（准确率）。  
- 本 README 只描述当前生效的实现；旧版 text pipeline / 软 J‑Score 已视为历史。

---

## 2. 数据与任务类型

### 2.1 数据路径

- 原始数据：`benchmark/data/locomo/raw/locomo10.json`  
- 预处理产物（以 `conv-26` 为例）：
  - Step1：`benchmark/data/locomo/step1_events/conv-26/`
    - `events.jsonl`：Event + TimeSlice 节点
    - `queries.jsonl`：LoCoMo QA 题目
  - Step2：`benchmark/data/locomo/step2_facts/<tag>/facts.jsonl`
  - Step3：`benchmark/data/locomo/step3_graph/<tag>/all_entries.jsonl` / `all_links.jsonl`

### 2.2 任务类型映射（L1–L5 → 官方维度）

LoCoMo 的题目带有任务标签 L1–L5，我们按官方定义映射为：

| Task | 官方名称      | 说明                           |
|------|---------------|--------------------------------|
| L1   | Multi-Hop     | 多跳 / 跨 Session 组合         |
| L2   | Temporal      | 时间/日期相关推理             |
| L3   | Open-Domain   | 需要常识/世界知识             |
| L4   | Single-Hop    | 单 Session 简单事实检索       |
| L5   | Adversarial   | 对抗题（官方 overall 中不计分） |

在 `queries.jsonl` 中：

- `task`: `"L1"…"L5"`；
- `metadata.category`: `1…5`，与上表一一对应；
- `ground_truth`: 官方 gold answer；
- `evidence_ids`: gold evidence 的 event_id。

---

## 3. Pipeline 分步说明

### 3.1 Step1：对话 → Event / TimeSlice / Query

脚本：`benchmark/scripts/step1_convert_events.py`

- 输入：`raw/locomo10.json`，可通过 `--sample-filter conv-26` 只处理一个样本。  
- 输出：
  - `events.jsonl`：  
    - `kind="event"`：逐轮对话，包含文本、时间戳、speaker、sample_id 等；  
    - `kind="timeslice"`：按 session 生成时间片节点；  
    - `user_id` 默认为 `{user_prefix}_{sample_id}`（如 `locomo_user_conv-26`），用于全量导入后的按对话隔离检索；  
  - `queries.jsonl`：  
    - 每条包含 `query_id / text / ground_truth / evidence_ids / task / metadata`。  

### 3.2 Step2：LLM 抽取 Facts（Temporal-Aware）

脚本：`benchmark/scripts/step2_extract_facts.py`

- 模型：`google/gemini-2.5-flash`（通过 OpenRouter 调用）。  
- 核心 Prompt 特性：
  - 从多 Session 对话中抽取 `fact / preference / task / rule`；  
  - 对所有相对时间表达（yesterday/last Friday/next month…）计算**绝对日期**；  
  - 在 `statement` 中写入完整时间，并在 `temporal_grounding` 中附结构化信息；  
  - 使用真实人名（Caroline/Melanie），保留书名、地点等实体。  
- 输出：`facts.jsonl`，每行一个结构化 fact 记录。

### 3.3 Step3：构建图谱（Entries + Links）

脚本：`benchmark/scripts/step3_build_graph.py`

- 输入：
  - `events.jsonl`（Step1）
  - `facts.jsonl`（Step2）
- 输出：
  - `all_entries.jsonl`：统一的 Memory entries：
    - Event → `kind="episodic"`，`metadata.event_id` 保留逻辑 ID；
    - TimeSlice / Fact → `kind="semantic"`，包含 `fact_type / importance / temporal_grounding` 等。  
  - `all_links.jsonl`：关系边（已映射为 Memory API 支持的类型）：
    - `Event → TimeSlice`: `OCCURS_AT`
    - `Fact → Event`: `REFERENCES`
    - `Fact → TimeSlice`: `PART_OF`

### 3.4 Step4：导入 Memory API

脚本：`benchmark/scripts/step4_import_to_db.py`

- 目标服务：本地 Memory API（Qdrant + Neo4j），默认 `http://127.0.0.1:8000`。  
- 行为：
  - 先批量写入 `entries`（文本会通过 Memory 的 embedding 配置写向 Qdrant）；  
  - 再批量写入 `links`（图关系写入 Neo4j）。  

### 3.5 Step5：运行 Benchmark（检索 + QA + Judge）

脚本：`benchmark/scripts/step5_run_benchmark.py`

- 适配器：`benchmark/adapters/moyan_memory_qa_adapter.py`  
  - 固定 3 路检索：
    - `search_facts`（semantic，源自抽取的 Facts）  
    - `trace_references`（Fact → Event 回溯）  
    - `search_events`（episodic，原始对话事件）  
  - 融合策略：
    - `fact_search` 权重最高，其次 `reference_trace`，最后 `event_search`；  
    - 去重后形成候选 evidence 列表。  
  - QA 模型：`qwen-plus`（DashScope 兼容模式），通用 QA prompt，鼓励在有 evidence 时尽量回答。  
- 评估：
  - 使用 `evaluation/metrics.compute_metrics` 计算检索与文本匹配指标；  
  - 使用 `LLMJudge.evaluate_binary` 做二元 CORRECT/WRONG 判定（见下一节）。

---

## 4. LLM-Based Scoring（核心评分逻辑）

### 4.1 轻量指标（非 LLM）

每条题目，我们先计算一组轻量指标（不需要 Judge LLM）：

- `support_recall`：gold evidence 是否被检索命中；  
- `evidence_precision`：候选 evidence 中有多大比例是真正的 gold evidence；  
- `has_answer`：答案是否为非空且不是“信息不足”类表述；  
- `retrieval_success`：是否有任意检索结果；  
- `exact_match / f1 / precision / recall`：答案文本 vs gold answer 的 token 重叠度；  
- `latency_ms / retrieval_latency_ms`：整体与纯检索延迟。

这些指标主要用于诊断“数据/检索/QA”层面的表现，不直接用于 J‑Score 计算。

### 4.2 LLM Judge（二元 CORRECT/WRONG）

实现：`benchmark/evaluation/llm_judge.py::LLMJudge.evaluate_binary`

- **Judge 模型**：
  - 后端：`backend="openrouter"`  
  - 默认模型：`openai/gpt-4o-mini`（可通过环境变量 `OPENROUTER_JUDGE_MODEL` 覆盖）。  
- **输入内容**：
  - Question: LoCoMo 题目文本；  
  - Gold answer: 官方 `ground_truth`（可为空）；  
  - Generated answer: 系统最终回答。  
- **Judge Prompt（Backboard LoCoMo 通用版）** 摘要：

  ```text
  Your task is to label an answer to a question as 'CORRECT' or 'WRONG'.
  You will be given:
    (1) a question,
    (2) a 'gold' (ground truth) answer,
    (3) a generated answer.

  Be generous: as long as the generated answer clearly touches on the same topic
  (or the same date/time period for temporal questions), it should be counted
  as CORRECT. Different surface forms like "May 7th" vs "7 May" are treated as
  the same date.

  First, provide a short one-sentence explanation of your reasoning, then finish
  with CORRECT or WRONG. Do NOT include both CORRECT and WRONG.

  Return JSON:
  {
    "reasoning": "...",
    "label": "CORRECT" | "WRONG"
  }
  ```

- **输出与映射**：
  - 我们从 Judge 响应 JSON 中读取 `label`；  
  - 映射为 `binary_correct = 1.0`（CORRECT）或 `0.0`（WRONG）；  
  - 写入 `metrics["binary_correct"]`，用于后续聚合。

Judge 不看检索 evidence，只看 Question / Gold / Answer 三者关系，完全对齐 LoCoMo 的 “Judge-as-a-binary-classifier” 设计。

### 4.3 聚合与 J‑Score 定义

在 `step5_run_benchmark.py` 中，我们按如下方式聚合：

1. **整体正确率**  
   - `binary_correct`：对所有题目的 `binary_correct` 取平均（0–1）。  
   - `summary.csv` 中的 `binary_correct` 即为本次 run 的 overall accuracy。

2. **按任务类型（L1–L5）正确率**  
   - 对每个 task ∈ {L1…L5}：
     - `binary_Lk = (# 该 task 题目中 CORRECT 数) / (该 task 题目总数)`。

3. **按官方维度正确率**  
   - 使用映射：
     - Multi-Hop = 所有 L1 题的平均 `binary_correct`  
     - Temporal = 所有 L2 题的平均 `binary_correct`  
     - Open-Domain = 所有 L3 题的平均 `binary_correct`  
     - Single-Hop = 所有 L4 题的平均 `binary_correct`  
     - Adversarial = 所有 L5 题的平均 `binary_correct`（仅展示，不计入 overall）  
   - 写入 `summary.csv` 中的：  
     - `binary_Multi-Hop / binary_Temporal / binary_Open-Domain / binary_Single-Hop / binary_Adversarial`。

4. **J‑Overall（binary, LoCoMo 风格）**  
   - 只取四个核心维度的平均：

   ```text
   J-Overall (binary) =
       (Single-Hop + Multi-Hop + Temporal + Open-Domain) / 4
   ```

   - 在 `summary.csv` 中以 `j_overall_binary` 存储（0–1）；
   - 乘以 100% 即可直接与 LoCoMo / Zep / Mem0 等报告中的 J‑Score 对齐。

> 总结：  
> **J‑Score = Judge 二元正确率**，而不是 0–10 连续软分。  
> 软 J‑Score（j_factuality/j_completeness 等）已从主链路移除，仅在需要时可单独启用做诊断。

---

## 5. 快速使用

### 5.1 一键运行完整 Pipeline

```bash
cd benchmark/scripts

# 完整运行（重置数据库 + 抽取 + 构图 + 导入 + 评测）
./run_pipeline.sh conv-26
```

常用参数：

- `--skip-extract`：跳过 Step2，复用已有 `facts.jsonl`；  
- `--skip-import`：跳过导入，直接在已有 Memory API 数据上跑评测；  
- `--skip-benchmark`：只做数据处理，不跑 Step5。

### 5.2 单独运行 Step5 Benchmark

当数据和 DB 都准备好后，可以只跑评测：

```bash
cd benchmark

python scripts/step5_run_benchmark.py \
  --queries data/locomo/step1_events/conv-26/queries.jsonl \
  --output-dir outputs/conv26_test_binary \
  --enable-judge \
  --count 50 \
  --concurrency 4
```

输出内容：

- `outputs/conv26_test_binary/benchmark_results_v2.json`：逐题结果（包含 binary label）；  
- `outputs/conv26_test_binary/summary.csv`：整体/分任务/分维度正确率与检索指标。

---

## 6. 模型选型一览

- 抽取（Step2）：`google/gemini-2.5-flash`（OpenRouter）  
- 检索 embedding：`openai/text-embedding-3-small`（OpenRouter，见 `modules/memory/config/memory.config.yaml`）  
- QA：`qwen-plus`（DashScope 兼容模式，通过 adapter 配置）  
- Judge：`openai/gpt-4o-mini`（OpenRouter，可通过环境变量覆盖）

这些模型可以通过命令行参数或环境变量调整，但本 README 描述的是当前默认、经过验证的配置。
