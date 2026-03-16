# LoCoMo Benchmark

这套实现位于 `benchmark/locomo/`，用于：

- 复用 Memory ingest / retrieval 链路完成 LoCoMo 端到端评测；
- 支持多种本地 QA 协议（`omnimemory` / `memos` / `ever_memos`）；
- 支持 `dialog_v2` reranker A/B；
- 输出官方 F1 / Recall 与 Judge 指标。

## 目录

- `dataset.py`
  - 直接读取 `benchmark/data/locomo/raw/locomo10.json`
  - 构造 ingest turns
  - 生成官方 category / evidence / query 元数据
- `official_protocol.py`
  - QA prompt 选择与 evidence 组装
  - `category 2` 的日期提示
  - `category 5` 的问法和选项映射
- `official_metrics.py`
  - 按 LoCoMo 官方 `evaluation.py` 复刻 token-level F1 与 category 5 规则
- `run_e2e.py`
  - 端到端入口脚本
- `step1_convert_events.py`
  - 将 `locomo10.json` 标准化为 `benchmark/locomo/data/<sample_id>/events.jsonl|queries.jsonl`
- `replay_qa_from_results.py`
  - 复用既有 retrieval 结果，仅重做 QA / Judge / 聚合
- `RETRIEVAL_REMEDIATION_PLAN.md`
  - 当前 LoCoMo 检索诊断、修复顺序、实验规范和验收标准
- `OPTIMIZATION_EXECUTION_PLAN.md`
  - 最终评审版优化执行方案
  - 包含当前实现成因、最终确定的修复方向、baseline 对比要求和参数优化原则

## 推荐用法

先安装 benchmark 依赖：

```bash
uv sync --extra benchmark
```

先生成标准 step1 输出：

```bash
python benchmark/locomo/step1_convert_events.py \
  --input benchmark/data/locomo/raw/locomo10.json \
  --output-dir benchmark/locomo/data
```

然后运行单个 sample 的端到端评测：

```bash
python benchmark/locomo/run_e2e.py \
  --sample-id conv-26 \
  --overwrite-existing \
  --backend tkg \
  --topk 20 \
  --qa-prompt-style omnimemory \
  --concurrency 5
```

如果只复用已写入数据，不重新 ingest：

```bash
python benchmark/locomo/run_e2e.py \
  --sample-id conv-26 \
  --skip-session-write \
  --backend tkg \
  --topk 20 \
  --qa-prompt-style omnimemory
```

如果需要显式开启 `dialog_v2` reranker 实验：

```bash
python benchmark/locomo/run_e2e.py \
  --sample-id conv-26 \
  --skip-session-write \
  --backend tkg \
  --topk 20 \
  --qa-prompt-style omnimemory \
  --dialog-v2-reranker-enabled \
  --dialog-v2-reranker-engine native \
  --dialog-v2-reranker-stage preselect \
  --dialog-v2-reranker-score-mode rerank_only \
  --dialog-v2-reranker-pool-size 80
```

## 输出

默认输出到 `benchmark/locomo/outputs/run_<seq>_<timestamp>_<sample>/`：

- `results_<sample>.jsonl`
- `aggregate_<sample>.json`
- `report_<sample>.md`

## 默认口径

- 默认 `qa-prompt-style` 为 `omnimemory`
- 默认从 retrieval 结果本地生成答案，并计算：
  - `official_overall_f1`
  - `official_overall_recall`
  - `accuracy`
  - `j_overall_binary`
- 默认配置中 `dialog_v2` reranker 关闭；如需实验，显式通过 CLI 开启
