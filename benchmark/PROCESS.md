# PROCESS - benchmark

本文件记录 benchmark 模块的增量演进与验证情况。历史阶段性记录已归档在 `benchmark/old/`。

## Cycle 2025-12-12 — LoCoMo 隔离修复 + Rerank 稳定化

目标：修复全量导入下的样本隔离错误，并确保启用 rerank 时行为可预期、可并发。

已完成：
- Step1 统一 `user_id` 生成规则为 `{user_prefix}_{sample_id}`，与 Step3/Adapter 过滤口径一致，避免 “Fact 能召回、Event 召回为 0” 的半残检索状态。
- `MoyanMemoryQAAdapter.answer` 的 rerank 流程不再修改共享 `RerankConfig`，改为每次调用使用独立配置与服务，消除并发竞态。
- `RerankService` 对 `base_score` 做 list-level 归一化，LLM rerank 分数与 base 分数在同一尺度融合；当 LLM 输出不可解析/空结果时回退为 noop 行为。

测试：
- 新增 `benchmark/tests/test_rerank_service.py`：
  - Noop rerank 维持 base 排序。
  - LLM rerank 按 LLM relevance 调整顺序。
  - LLM 输出异常时回退为 base 排序。
  - Adapter 调用 rerank 前后不改变共享配置。

结果：
- `python -m pytest benchmark/tests`：9 passed

## Cycle 2025-12-12 — P1/P2: 检索可观测性 + 隔离回归 + Step2 时间规范化

目标：在不改 Memory API 的前提下提升 debug 能力与抽取稳定性。

已完成：
- `MoyanMemoryQAAdapter` 的 fact/event 两路检索在异常时不再静默吞掉：
  - `executed_calls` 追加 `error="<ExceptionType>: <msg>"`，便于区分“系统差”与“请求挂”。
- 增加按样本隔离的回归测试：
  - `benchmark/tests/test_isolation_filters.py` 断言 `/search` payload 在有 `sample_id` 时使用 `user_id=["locomo_user_{sample_id}"]` 过滤；
  - 无 `sample_id` 时不强制加 user 过滤。
- Step2 session header 的 `Reference Time` 规范化为 `YYYY-MM-DD HH:MM`：
  - 新增 `_normalize_reference_time`，对 LoCoMo 原始格式做解析/格式化，失败回退原字符串。
  - 新增 `benchmark/tests/test_step2_reference_time.py` 做格式解析与回退验证。

测试：
- `python -m pytest benchmark/tests`：9 passed

## Cycle 2025-12-12 — Overall 口径补全 + 通用倾向策略加强

目标：避免 overall 指标被 L5 拖偏，并降低判断类问题的保守拒答。

已完成：
- Step5 统计增加 `binary_correct_core`（按题目平均，排除 L5），并写入 `summary.csv`，同时保留原 `binary_correct` 以避免破坏旧口径；官方 J‑Overall 仍以 `j_overall_binary`（四维平均，排除 L5）为准。
- QA 通用 prompt 的倾向策略更明确：将“间接但一致的信号”视为可用证据，要求在存在方向性线索时给出谨慎 leaning，而非默认信息不足。

## Cycle 2025-12-12 — 延迟拆分统计恢复

目标：让 benchmark 输出可区分检索/QA/Judge 的耗时，解释全量跑延迟飙升原因。

已完成：
- `MoyanMemoryQAAdapter` 在 `debug.plan` 中补齐：
  - `retrieval_latency_ms`（固定 3 路检索耗时）
  - `qa_latency_ms`（LLM QA 生成耗时）
  - `total_latency_ms`（adapter 内部端到端耗时）
- Step5 runner 读取上述 plan（若存在）并写入 per‑question metrics：
  - `retrieval_latency_ms / qa_latency_ms / adapter_total_latency_ms`
  - 另外单独计 `judge_latency_ms`（二元 Judge 调用耗时）
- 新增回归测试 `benchmark/tests/test_latency_metrics.py` 验证 runner 能采集并输出拆分指标。

## Cycle 2026-01-09 — e2e_http_benchmark Stage2/Stage3 开关易用性修正

目标：避免 benchmark runner 误把 Stage3 抽取关闭（或误读默认行为），导致 ingest 性能与写入行为不可比。

已完成：
- `benchmark/scripts/e2e_http_benchmark.py` 的 stage toggles 改为 tri-state：
  - 不传 `--stage2-enabled/--stage3-extract` → 不下发该字段，使用服务端默认；
  - 传 `--stage2-enabled` 或 `--stage3-extract`（不带值）→ 等价 true；
  - 传 `--stage2-enabled false` / `--stage3-extract false` → 显式覆盖。
- CLI 帮助信息补齐服务端默认语义说明。

测试：
- `python -m py_compile benchmark/scripts/e2e_http_benchmark.py`
