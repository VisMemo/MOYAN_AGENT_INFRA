# LoCoMo Ablation 运行器

这个目录用于承载 LoCoMo 的检索侧消融实验，不和主 `benchmark/suites/locomo` 目录下的常规脚本混用。

## 适用范围

这套实验默认固定 benchmark 主干口径，只改变 retrieval 配置。

- 数据集：LoCoMo 5-dialog 固定子集
- QA 模型：`openrouter/openai/gpt-4.1-mini`
- Judge 模型：由 memory 配置决定，并在运行前做一致性检查
- Retrieval 策略：`dialog_v2_test`
- 默认 `topk`：`20`
- 默认 Tenant：继承自 `benchmark/suites/locomo/locomo_defaults.env`
- 默认 `sample_ids`：`conv-26,conv-30,conv-41,conv-44,conv-50`

## 目录结构

- `matrix.py`
  - 定义 5 组 ablation 实验及其 strict ablation contract
  - 每组实验显式声明：
    - `disabled_routes`
    - `disabled_backlinks`
    - `disabled_signals`
    - `source_native_only`
- `run_suite.py`
  - 构造并执行实验命令
  - 支持 smoke check
  - 支持 `--print-only` 干跑
  - 支持 `--spec-names` 单独跑某一组实验
  - 支持 `--summary-only` 仅重写汇总报告
- `report.py`
  - 读取每组实验的 `aggregate_<sample_id>.json`
  - 汇总生成 `ablation_summary.md` 与 `ablation_summary.csv`
  - 显式输出 `partial / query_failures / qa_failures / run_errors`
- `scripts/run_locomo_ablation_suite.sh`
  - 串行 shell 入口
- `scripts/run_locomo_ablation_parallel_5keys.sh`
  - 5 组实验并发入口
  - 需要 5 个 OpenRouter API Key
- `tests/`
  - 最小测试架构
  - 用于锁定实验矩阵、命令构造与汇总逻辑

## 一键运行

```bash
OPENROUTER_API_KEY=... \
bash benchmark/suites/locomo/ablation/scripts/run_locomo_ablation_suite.sh
```

如果要让 5 组实验同时并发，并且每组内部继续使用 `run_e2e.py --concurrency` 做 QA 并发：

```bash
OPENROUTER_API_KEY_1=... \
OPENROUTER_API_KEY_2=... \
OPENROUTER_API_KEY_3=... \
OPENROUTER_API_KEY_4=... \
OPENROUTER_API_KEY_5=... \
bash benchmark/suites/locomo/ablation/scripts/run_locomo_ablation_parallel_5keys.sh
```

更方便的做法是使用本地 env 文件：

1. 复制 [env.example](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/locomo/ablation/env.example) 为 `benchmark/suites/locomo/ablation/.env.local`
2. 填入 5 个真实 key
3. 直接运行并发脚本

并发脚本会按以下优先级解析 5 个 key：

1. `OPENROUTER_API_KEY_1` ... `OPENROUTER_API_KEY_5`
2. `BENCHMARK_1` ... `BENCHMARK_5`
3. `benchmark_1` ... `benchmark_5`

## 常用覆盖项

```bash
BASE_URL=http://127.0.0.1:18080 \
TENANT_ID=locomo_bench_20260316_all_3a9887 \
USER_PREFIX=locomo_user \
QA_PROMPT_STYLE=ever_memos \
TOPK=20 \
CONCURRENCY=5 \
bash benchmark/suites/locomo/ablation/scripts/run_locomo_ablation_suite.sh
```

如果要改成你自己指定的 5 个对话：

```bash
bash benchmark/suites/locomo/ablation/scripts/run_locomo_ablation_suite.sh \
  --sample-ids conv-26,conv-41,conv-42,conv-44,conv-50
```

## 输出内容

默认输出到：

```text
benchmark/suites/locomo/ablation/outputs/<suite_dir>/
```

其中包含：

- 每组实验各自的 run 目录
- `ablation_summary.md`
- `ablation_summary.csv`
- 并发模式下还会包含独立日志目录 `_parallel_logs_*`

汇总报告除了效果指标，还会补充检索侧延迟分析：

- `retrieval_wall_mean_ms`
- `top_latency_apis`

其中 `top_latency_apis` 会按 API/阶段输出平均每条 query 的耗时贡献，便于定位 reranker、向量检索或其他 retrieval 子步骤的工程瓶颈。

当前主表的主要指标是：

- `accuracy`
- `j_overall_binary`
- `gold_hit_at_topk`

其中：

- `gold_hit_at_topk` 更偏检索上限
- `accuracy` 更偏最终答案是否答对
- `j_overall_binary` 更贴近 LoCoMo 的主评估口径，且默认排除 `L5`

## 当前实验矩阵

当前默认一共 5 组：

1. `baseline_rerank_only`
2. `no_event_route`
3. `no_evidence_route`
4. `no_time_route`
5. `plain_semantic_rag`

这些实验不再是“只关一个 seed 开关”的弱消融，而是统一走 `dialog_v2_test` 的 strict ablation contract。

也就是说，每组实验都可以同时声明：

- 断哪些 route 入口：`disabled_routes`
- 断哪些 backlink：`disabled_backlinks`
- 断哪些排序/时间/图信号：`disabled_signals`
- 是否强制候选保持 source-native：`source_native_only`

这样可以避免实验口径被 event canonicalization、timestamp leakage、graph signal 等隐性路径污染。

当前默认使用的 5 个对话是：

1. `conv-26`
2. `conv-30`
3. `conv-41`
4. `conv-44`
5. `conv-50`

更详细的实验意图与指标说明见：

- [EXPERIMENT_DESIGN.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/locomo/ablation/EXPERIMENT_DESIGN.md)
