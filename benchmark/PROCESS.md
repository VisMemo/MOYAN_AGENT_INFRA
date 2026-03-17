# PROCESS - benchmark

本文件记录 benchmark 模块的增量演进与验证情况。历史阶段性记录已归档在 `benchmark/archive/old/`。

## Cycle 2025-12-12 — LoCoMo 隔离修复 + Rerank 稳定化

目标：修复全量导入下的样本隔离错误，并确保启用 rerank 时行为可预期、可并发。

已完成：
- Step1 统一 `user_id` 生成规则为 `{user_prefix}_{sample_id}`，与 Step3/Adapter 过滤口径一致，避免 “Fact 能召回、Event 召回为 0” 的半残检索状态。
- `MoyanMemoryQAAdapter.answer` 的 rerank 流程不再修改共享 `RerankConfig`，改为每次调用使用独立配置与服务，消除并发竞态。
- `RerankService` 对 `base_score` 做 list-level 归一化，LLM rerank 分数与 base 分数在同一尺度融合；当 LLM 输出不可解析/空结果时回退为 noop 行为。

测试：
- 新增 `benchmark/tests/shared/test_rerank_service.py`：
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
  - `benchmark/tests/shared/test_isolation_filters.py` 断言 `/search` payload 在有 `sample_id` 时使用 `user_id=["locomo_user_{sample_id}"]` 过滤；
  - 无 `sample_id` 时不强制加 user 过滤。
- Step2 session header 的 `Reference Time` 规范化为 `YYYY-MM-DD HH:MM`：
  - 新增 `_normalize_reference_time`，对 LoCoMo 原始格式做解析/格式化，失败回退原字符串。
  - 新增 `benchmark/tests/shared/test_step2_reference_time.py` 做格式解析与回退验证。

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
- 新增回归测试 `benchmark/tests/shared/test_latency_metrics.py` 验证 runner 能采集并输出拆分指标。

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

## Cycle 2026-03-17 — LoCoMo Ablation 口径修复 + 并发脚本失败传播

目标：修复 `dialog_v2_test` ablation 记录/执行不一致的问题，并避免并发 ablation 套件误报成功。

已完成：
- `benchmark/locomo/run_e2e.py`
  - `aggregate/report` 的 `meta.route_toggles` 改为同时反映 `--dialog-v2-test-disabled-routes` 与旧的 `--disable-*` 标志。
  - `aggregate/report` 追加 `meta.dialog_v2_test_ablation`，保证 `dialog_v2_test` 实验产物可复现。
- `benchmark/locomo/ablation/scripts/run_locomo_ablation_parallel_5keys.sh`
  - 修复 `wait_all` 失败后被 `!` 反转吞掉退出码的问题，确保任一 spec 失败时套件整体非零退出。
- 新增测试：
  - `benchmark/tests/suites/locomo/test_run_e2e_qa_resilience.py` 覆盖 `dialog_v2_test` route_toggles / report 记录。
  - `benchmark/tests/suites/locomo/ablation/test_parallel_script.py` 锁定并发脚本失败传播逻辑。

测试：
- `pytest benchmark/tests/suites/locomo/test_run_e2e_qa_resilience.py benchmark/tests/suites/locomo/ablation/test_matrix.py benchmark/tests/suites/locomo/ablation/test_run_suite.py benchmark/tests/suites/locomo/ablation/test_report.py benchmark/tests/suites/locomo/ablation/test_parallel_script.py -q`

## Cycle 2026-03-17 — Benchmark 依赖盘点文档

目标：先把 `benchmark/` 当前真实依赖关系、活跃/实验/归档边界和 `docs/` 外部耦合梳理清楚，为后续结构调整提供事实底图。

已完成：
- 新增文档 `benchmark/docs/ARCHITECTURE_DEPENDENCY_MAP.md`
  - 盘点 `benchmark/` 主要组件的状态分层与代码规模
  - 记录顶层依赖图、入口脚本清单、`docs/` 对 benchmark 的外部耦合
  - 明确 `locomo` / `locomo_ablation` / `longmemeval` / `showcase` / `scripts` / `v2` / `old` 的实际边界
  - 总结当前混乱的结构性原因，但本轮不做目录调整

验证：
- 依赖关系来自对 `benchmark/**/*.py` import 的静态扫描
- 入口清单来自 `benchmark/**/*.py` / `benchmark/**/*.sh` 的可执行入口盘点

## Cycle 2026-03-17 — Benchmark 文件架构重组方案

目标：在不影响现有运行入口的前提下，给 `benchmark/` 设计一套更清晰的目标文件架构，并明确迁移顺序与兼容策略。

已完成：
- 新增文档 `benchmark/docs/ARCHITECTURE_REORG_PROPOSAL.md`
  - 明确 `benchmark/scripts` 保持为稳定 operator toolkit，不迁走、不降级
  - 设计 `shared / locomo / longmemeval / showcase / archive` 的目标分层
  - 规定 `locomo_ablation -> locomo/ablation` 的归属关系
  - 规定 `adapters / evaluation -> shared` 的迁移方向与兼容 wrapper 策略
  - 给出 `old / v2 / outputs_legacy_archive` 收入 `archive/` 的方案
  - 给出按 Phase 分步落地的低风险迁移顺序

验证：
- 方案基于当前目录入口、静态依赖和 `benchmark/scripts` 实际 import 关系梳理得出
- 本轮只产出设计文档，不做目录迁移

## Cycle 2026-03-17 — Benchmark 首轮非破坏式目录重组

目标：按重组方案完成第一轮真实目录整理，在不打断现有入口的前提下，把活跃层、共享层、归档层和 LoCoMo ablation 子系统归位。

已完成：
- 新增 `benchmark/shared/`
  - `benchmark/adapters` -> `benchmark/shared/adapters`
  - `benchmark/evaluation` -> `benchmark/shared/evaluation`
  - 原 `benchmark/adapters` / `benchmark/evaluation` 保留兼容 `__init__.py` wrapper
- 新增 `benchmark/archive/`
  - `benchmark/old` -> `benchmark/archive/old`
  - `benchmark/v2` -> `benchmark/archive/v2`
  - `benchmark/outputs_legacy_archive` -> `benchmark/archive/outputs_legacy_archive`
  - 原 `benchmark/old` / `benchmark/v2` 保留兼容 package wrapper
- 新增 `benchmark/locomo/ablation/`
  - 将 `locomo_ablation` 的主代码、脚本、测试、设计文档迁入 LoCoMo suite 内
  - 原 `benchmark/locomo_ablation/` 保留兼容 README、env 示例、shell wrapper 与 import wrapper
- 新增 `benchmark/docs/`
  - 收纳架构盘点与重组方案文档
- 重写 `benchmark/README.md`
  - 改为导航式入口页
  - 补充 `benchmark/scripts/README.md`、`benchmark/longmemeval/README.md`、`benchmark/archive/README.md`
- 兼容性修正
  - `benchmark/scripts/e2e_http_benchmark.py` 对 `llm_judge.py` 改为优先读取 `benchmark/shared/evaluation`
  - `benchmark/shared/evaluation/metrics.py` 同时兼容 `adapters.base` 与 `benchmark.adapters.base` 两种导入方式

验证：
- `pytest benchmark/tests/suites/locomo/ablation/test_matrix.py benchmark/tests/suites/locomo/ablation/test_run_suite.py benchmark/tests/suites/locomo/ablation/test_report.py benchmark/tests/suites/locomo/ablation/test_parallel_script.py benchmark/tests/shared/test_rerank_service.py benchmark/tests/shared/test_latency_metrics.py benchmark/tests/shared/test_isolation_filters.py benchmark/tests/archive/v2/test_tkg_v2_graph_build.py benchmark/tests/suites/locomo/test_run_e2e_qa_resilience.py -q`

## Cycle 2026-03-17 — Benchmark 测试目录归类 + 空目录清理

目标：把分散的 suite 测试统一收敛到 `benchmark/tests/` 分类目录下，并清理首轮重组后遗留的空目录。

已完成：
- `benchmark/tests/` 新增分类层级：
  - `benchmark/tests/suites/locomo/`
  - `benchmark/tests/suites/locomo/ablation/`
  - `benchmark/tests/suites/longmemeval/`
  - `benchmark/tests/shared/`
  - `benchmark/tests/archive/v2/`
- 将原先散落在根 `benchmark/tests/` 和 `benchmark/locomo/ablation/tests/` 的测试迁入上述分类目录
- 新增 `benchmark/tests/README.md` 说明测试分类
- 修复目录迁移后测试里的相对路径注入逻辑：
  - `test_latency_metrics.py`
  - `test_step2_reference_time.py`
  - `test_tkg_explain_hit_pool.py`
  - `test_parallel_script.py`
- 清理空目录与测试缓存目录，`find benchmark -type d -empty` 结果已为空

验证：
- `pytest benchmark/tests -q`
- `python -m py_compile benchmark/scripts/e2e_http_benchmark.py benchmark/locomo/ablation/run_suite.py benchmark/locomo/ablation/report.py benchmark/shared/evaluation/metrics.py benchmark/adapters/__init__.py benchmark/evaluation/__init__.py benchmark/locomo_ablation/__init__.py benchmark/v2/__init__.py benchmark/old/__init__.py`
- `bash -n benchmark/locomo/ablation/scripts/run_locomo_ablation_suite.sh benchmark/locomo/ablation/scripts/run_locomo_ablation_parallel_5keys.sh benchmark/locomo_ablation/scripts/run_locomo_ablation_suite.sh benchmark/locomo_ablation/scripts/run_locomo_ablation_parallel_5keys.sh`

## Cycle 2026-03-17 — 根层兼容壳目录收口

目标：把已经完成迁移、但仍残留在根层的兼容壳目录彻底收掉，避免 `benchmark/` 根目录继续被历史路径噪声污染。

已完成：
- 删除根层兼容壳目录：
  - `benchmark/adapters`
  - `benchmark/evaluation`
  - `benchmark/locomo_ablation`
  - `benchmark/old`
  - `benchmark/v2`
- 代码入口全部切到规范路径：
  - 活跃共享层统一使用 `benchmark/shared/...`
  - LoCoMo ablation 统一使用 `benchmark/locomo/ablation/...`
  - 归档实验统一使用 `benchmark/archive/...`
- 包导入层补齐：
  - `benchmark/__init__.py` 不再导出已删除的 `adapters` / `evaluation`
  - `benchmark/scripts/step2_extract_facts.py` 改为使用 `benchmark.scripts.schema`，避免 `benchmark.archive.v2.*` 包导入链因裸 `schema` import 失败
- 同步清理认知层引用：
  - 更新 `benchmark/__init__.py`
  - 更新 `benchmark/README.md` / `benchmark/docs/*` / `modules/memory/*` 中仍指向旧路径的活文档
- 保守处理历史产物：
  - 旧 `outputs/`、归档报告里的路径字符串保持原样，不重写实验产物本身

验证：
- `find benchmark -maxdepth 1 -type d | sort`
- `rg -n "benchmark\\.(adapters|evaluation|locomo_ablation|old|v2)\\b|benchmark/(adapters|evaluation|locomo_ablation|old|v2)" benchmark modules/memory --glob '*.py' --glob '*.sh' --glob '!**/outputs/**' --glob '!**/__pycache__/**'`
- `python - <<'PY' ... import benchmark.archive.v2.run_end_to_end_two_samples ... PY`

## Cycle 2026-03-17 — 活跃套件统一收纳到 `benchmark/suites`

目标：把仍散落在 `benchmark/` 根层的活跃套件与体验入口统一收口到同一层，进一步降低根目录噪声，同时保持运行链路可用。

已完成：
- 物理迁移：
  - `benchmark/locomo` -> `benchmark/suites/locomo`
  - `benchmark/longmemeval` -> `benchmark/suites/longmemeval`
  - `benchmark/showcase` -> `benchmark/suites/showcase`
- 新增入口说明：
  - `benchmark/suites/__init__.py`
  - `benchmark/suites/README.md`
- 代码与脚本切换到新规范路径：
  - Python import 统一改为 `benchmark.suites.locomo...`
  - LoCoMo / ablation shell 脚本默认路径改为 `benchmark/suites/locomo/...`
  - LoCoMo / LongMemEval / Showcase 的 repo-root 计算按新层级修正
- 活文档同步收口：
  - 更新根 `benchmark/README.md`
  - 更新 suite README、`benchmark/scripts/README.md`、`benchmark/archive/README.md`
  - 更新 `modules/memory/docs` 中引用 showcase 输出的路径

验证：
- `rg -n "benchmark\\.locomo|benchmark/locomo|benchmark\\.longmemeval|benchmark/longmemeval|benchmark\\.showcase|benchmark/showcase" benchmark modules --glob '*.py' --glob '*.sh' --glob '!**/outputs/**' --glob '!**/__pycache__/**'`
- `find benchmark -maxdepth 2 -type d | sort`
