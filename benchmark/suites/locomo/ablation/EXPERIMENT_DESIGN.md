# LoCoMo 检索消融实验设计

## 实验目标

在 Tenant、QA 模型、QA prompt、Judge 模型都固定的前提下，衡量 retrieval 各条 route 的真实贡献。

这组实验要回答两个核心问题：

1. 当前结构化检索里，哪些 route 真正在提供增益
2. 如果退化成更简单的语义 RAG，效果会掉到什么程度

## 固定口径

以下条件在整套实验里保持不变：

- 与主 LoCoMo benchmark 相同的稳定 Tenant 和 `user_prefix`
- 相同的 `run_e2e.py` 入口
- 相同的 QA 模型：`openrouter/openai/gpt-4.1-mini`
- 相同的 Judge 模型：`openrouter/openai/gpt-4o-mini`
- 相同的 retrieval API 入口：`strategy=dialog_v2_test`
- 相同的 `topk=20`
- 相同的跳过注入模式：`--skip-session-write`
- 默认不跑全量 10 个对话，而是跑固定 5-dialog 子集
- 支持两种执行方式：
  - 串行：`run_locomo_ablation_suite.sh`
  - 并行：`run_locomo_ablation_parallel_5keys.sh`
    - 5 组 ablation 同时跑
    - 每组内部继续用 `run_e2e.py --concurrency` 做 QA 并发

默认 5-dialog 子集：

1. `conv-26`
2. `conv-30`
3. `conv-41`
4. `conv-44`
5. `conv-50`

说明：

- 每个 `sample_id` 会自动使用它自己对应的 query 集合
- 如果需要，也可以通过 `--sample-ids` 显式覆盖这 5 个对话

## 主要指标

- `accuracy`
  - 在固定 QA 与 Judge 口径下，衡量最终答案是否正确
- `j_overall_binary`
  - 更接近 LoCoMo 主评估口径
  - 按 `L1` 到 `L4` 的 judge binary accuracy 聚合
  - 默认排除 `L5`
- `gold_hit_at_topk`
  - 衡量 top-k evidence 中是否至少命中 1 条 gold evidence

这三个指标搭配使用，可以把问题拆开看：

- `gold_hit_at_topk` 更偏检索上限
- `accuracy` 更偏“检索 + QA”后的最终可用性
- `j_overall_binary` 更适合做与 LoCoMo 评测口径对齐的主比较

## 次要指标

- `official_overall_recall`
- `official_overall_f1`
- `query_failures`
- `qa_failures`
- `retrieval_failures`
- `run_errors`
- `retrieval_wall_mean_ms`
- `top_latency_apis`

这些指标主要用于补充诊断，不作为本轮最核心的比较口径。

## 执行建议

默认建议使用并行脚本，而不是串行脚本。

原因：

- 5 组 ablation 彼此独立
- 复用同一个稳定 Tenant，但使用 `--skip-session-write`
- 不存在需要串行保护的写入阶段

因此最合理的执行方式是：

- 组间并发：5 组 ablation 同时运行
- 组内并发：每组通过 `--concurrency` 并发执行 query 的 retrieval + QA

这样可以显著缩短总墙钟时间，同时不改变实验口径。

## Key 管理约定

并行脚本支持 5 个独立 OpenRouter key，并按以下优先级读取：

1. `OPENROUTER_API_KEY_1` ... `OPENROUTER_API_KEY_5`
2. `BENCHMARK_1` ... `BENCHMARK_5`
3. `benchmark_1` ... `benchmark_5`

推荐做法：

- 复制 `benchmark/suites/locomo/ablation/env.example`
- 保存为 `benchmark/suites/locomo/ablation/.env.local`
- 将真实 key 仅写入本地 `.env.local`

这样可以支撑 5 组实验并发，同时避免把敏感信息写入版本库。

## 实验矩阵

这一版 `dialog_v2_test` 使用的是统一的 strict ablation contract，而不是零散的 route bool。

每组实验都可以同时声明 4 类约束：

- `disabled_routes`
  - 直接关闭 route 的 seed 入口
- `disabled_backlinks`
  - 禁止候选再通过某类结构回挂
- `disabled_signals`
  - 禁止相应 route 或时间/图信号进入排序、rerank、QA 或最终 evidence
- `source_native_only`
  - 强制候选保持 source-native，不再按 event 归一化

### 1. `baseline_rerank_only`

- 所有 retrieval route 都开启
- Native reranker 开启
- reranker 使用 `rerank_only` 模式

用途：

- 作为整组实验的对照基线
- 定义当前结构化 retrieval 的效果上限

### 2. `no_event_route`

- `disabled_routes = {event}`
- `disabled_backlinks = {event}`
- `disabled_signals = {event, graph_signal}`
- `source_native_only = true`

用途：

- 严格切断 event seed、event backlink 和 event graph signal
- 观察 event 结构被拿掉以后，系统还能靠 source-native evidence 走到什么程度

### 3. `no_evidence_route`

- `disabled_routes = {evidence}`
- `disabled_signals = {evidence, graph_signal}`

用途：

- 严格切断 utterance semantic evidence 的入口和相关图信号
- 观察没有逐句语义命中后，结构化 route 还能撑住多少效果

### 4. `no_time_route`

- `disabled_routes = {time}`
- `disabled_signals = {time, timestamp, recency, graph_signal}`

用途：

- 严格切断 time route、timestamp leakage 和 recency
- 观察 temporal 信号被拿掉以后，系统还剩多少纯语义/结构能力

### 5. `plain_semantic_rag`

- `disabled_routes = {event, knowledge, entity, time}`
- `disabled_backlinks = {event}`
- `disabled_signals = {event, time, timestamp, recency, graph_signal}`
- `source_native_only = true`
- reranker 关闭

用途：

- 给出一条更干净的普通 semantic RAG 对照臂
- 只保留 utterance semantic search，不允许 event/entity/time/knowledge 再回挂
- 与结构化 retrieval 做直接比较

## 设计原则

- `baseline` 只保留一组，作为唯一对照
- 单 route ablation 一次只改一类结构变量
- `plain_semantic_rag` 单独作为“结构化 vs 普通 RAG”的对比臂
- 所有 ablation 都遵循统一的 strict contract：
  - 断 seed 入口
  - 断 backlink
  - 断 score/signals
- 汇总报告优先展示 `accuracy`、`j_overall_binary` 与 `gold_hit_at_topk`

## 预期产出

每组实验会在各自的 `sample_id` 子目录下生成 `aggregate_<sample_id>.json`，最终汇总为：

- `ablation_summary.md`
- `ablation_summary.csv`

主表重点展示：

- `Accuracy`
- `J-overall Binary`
- `Gold Hit@TopK`
- `Official Recall`
- `Official F1`
- `Retrieval Mean`
- `Query Failures`
- `QA Failures`
- `Retrieval Failures`
- `Run Errors`

此外，汇总报告会显式标出：

- `status`
- `partial`
- `warnings`
- `top_latency_apis`

这样如果某组实验中断、缺题或者失败数异常，不会被静默折叠成一个模糊的低分。
