# 当前分支 `feat/mem-agent` 相对 `main` 的文件级差异清单

> 目标：把“基于 rebase main 之后、本分支相对 `main` 的全部文件变更”按模块/目录边界分类列出。
>
> 你关心的点很明确：除了我们在 `modules/memorization_agent` 里改的功能点之外，其它功能点分别落在哪些文件上。

**日期**: 2025-12-14  
**分支**: `feat/mem-agent`  
**基准命令**: `git diff --name-status --no-renames main...HEAD`

## 0. 需求理解确认（Linus 版）

基于现有信息，我理解您的需求是：把当前分支相对 `main` 的所有变更文件，按“模块/目录（作为上下文单元）”分类汇总在本文件里，并且重点把“非 memorization_agent 功能点”的文件位置点出来。  
如果这个理解没错，我就按下面的清单作为“事实索引”（file index）来用。

## 1. 变更范围总览（按模块/目录统计）

统计口径：`git diff --name-only main...HEAD`（仅 Git 跟踪变更；不含本地 ignore 产物）。

- `modules/memorization_agent`: 101 files（本次核心功能改动区）
- `modules/memory`: 3 files（Memory 服务契约/配置/LLM 适配）
- `modules/shared`: 7 files（新 shared 模块：S3/blob_store + image_hash）
- `shared/`（legacy）: 4 files（兼容层/测试调整）
- `modules/control_agent`: 2 files（E2E 测试文档/压测用例调整）
- `modules/demo`: 10 files（新增前端 demo 工程骨架）
- `tools`: 2 files（可视化工具）
- `scripts`: 1 file（SGLang 启动脚本）
- repo root: 7 files（依赖/流程/脚本/计划/报告）
- `.github`: 1 file（CI）
- `.agent`: 3 files（Agent 工作流/规则）
- `.cursor`: 2 files（Cursor 规则/命令）
- `docs/*/node_modules`: 23552 + 555 files（仅删除：清理被提交的前端依赖）
- `docs`（非 node_modules）: 4 files（部署与可视化文档）

## 2. “非 memorization_agent 功能点”对应的文件

这部分就是你要的“除了我们改的功能点之外，还有哪些功能点动了哪些文件”。下面都按模块边界列，避免你在一堆 diff 里盲找。

### 2.1 Memory Service：`modules/memory`（3）

- `M modules/memory/application/llm_adapter.py`
- `M modules/memory/config/memory.config.yaml`
- `M modules/memory/contracts/graph_models.py`

### 2.2 Shared（新模块）：`modules/shared`（7）

- `A modules/shared/PROCESS.md`
- `A modules/shared/__init__.py`
- `A modules/shared/infra/__init__.py`
- `A modules/shared/infra/blob_store.py`
- `A modules/shared/lib/__init__.py`
- `A modules/shared/lib/image_hash.py`
- `A modules/shared/tests/unit/test_s3_blob_store_pagination.py`

### 2.3 Shared（legacy 兼容层）：`shared/`（4）

- `A shared/__init__.py`
- `A shared/infra/__init__.py`
- `M shared/infra/tests/test_blob_store_retention.py`
- `M shared/infra/tests/test_blob_store_s3_stub.py`

### 2.4 Control Agent：`modules/control_agent`（2）

- `M modules/control_agent/tests/integration/README_E2E.md`
- `M modules/control_agent/tests/integration/test_glm_stress_e2e.py`

### 2.5 Demo：`modules/demo`（10）

*已删除*: `modules/demo` 目录已被移除。

### 2.6 工具与脚本：`tools/`、`scripts/`（3）

- `A tools/visualization/generate_graph_viz.py`
- `A tools/visualization/viz_config.json`
- `A scripts/start_sglang_5070.sh`

### 2.7 仓库工程化/治理：repo root + CI + IDE/Agent 规则（14）

- `M .gitignore`
- `A .github/workflows/ci.yml`
- `A .agent/command/review.md`
- `A .agent/rules/linus.mdc`
- `A .agent/workflows/review.md`
- `A .cursor/commands/review.md`
- `A .cursor/rules/linus.mdc`
- `M AGENTS.md`
- `M PROCESS.md`
- `A BRANCH_REVIEW_REPORT.md`
- `A kg.plan.md`
- `M pyproject.toml`
- `M uv.lock`
- `A run_real_pipeline.py` (已移动至 `modules/memorization_agent/scripts/`)

### 2.8 文档/静态资源清理：`docs/*/node_modules`（仅删除）

这不是“功能点”，但它会影响仓库体积、CI、以及任何依赖这些目录的文档/示例构建方式。

- `D docs/BP/react-bp/node_modules/**`（23552 files）
- `D docs/visual-structured-memory/node_modules/**`（555 files）

### 2.9 文档（非 node_modules）：`docs/`（4）

- `A docs/deployment/LLM_PROVIDER_CONFIG.md`
- `A docs/deployment/RTX5070_SGLANG_SETUP.md`
- `A docs/visualizations/README.md`
- `A docs/visualizations/pipeline_viz.html`

## 3. Memorization Agent：`modules/memorization_agent`（101）

这部分是“我们修改的功能点”本体。

### 3.1 模块级流程/说明

- `M modules/memorization_agent/PROCESS.md`
- `A modules/memorization_agent/TEST_FAILURE_ANALYSIS.md`

... (其余已列出的 90+ 文件省略，参见原 diff)

## 4. 清理与迁移记录 (Cleanup & Migration Log)

为保证 PR 干净与工程规范，在提交前执行了以下清理与迁移操作：

### 4.1 废弃/移除文件
*   **Demo Frontend**: 移除了 `modules/demo` 目录（未完成的前端骨架，无业务价值）。
*   **IDE/Git 配置**: 从 Git 索引中清理了 `.agent/`, `.cursor/`, `.github/` (部分临时配置) 以及 `modules/demo/`，确保它们被 `.gitignore` 正确规则拦截，不再污染代码库。

### 4.2 迁移与重构
*   **Run Pipeline Script**: 将根目录下的 `run_real_pipeline.py` 迁移至 `modules/memorization_agent/scripts/run_real_pipeline.py`，并修正了内部导入路径和资源引用，使其成为模块内的标准工具脚本。

---

## 5. 当前测试状态与下一步 (Current Test Status & Next Steps)

**主要挑战**: `modules/memory` 服务端模块测试全通过 (✅)，但 `modules/memorization_agent` 核心模块目前存在大量单元测试失败 (❌)。

**失败概况 (51 Failed)**:
1.  **Event Loop Issues**: `RuntimeError: There is no current event loop` (pytest-asyncio 配置与代码异步调用混用导致)。
2.  **Mock Mismatches**: `DummyMemoryAdapter` 等测试替身滞后于最新的 TKG v1.0 数据契约变更。
3.  **Environment**: 刚刚修复了 `pydub` 缺失问题，但仍需排查其他环境依赖。

**下一步行动 (Test Engineering)**:
1.  **修复 Event Loop**: 统一 `pytest-asyncio` 的 scope 配置，确保异步测试夹具正确注入。
2.  **更新 Mocks**: 升级 `DummyMemoryAdapter` 以匹配 `VideoGraphMapper` 和 `step_write_memory` 的最新调用签名。
3.  **全量绿灯**: 目标是让 `modules/memorization_agent` 的测试通过率达到 100%，消除所有 `FAILED` 和 `ERROR`。
4.  **最终提交**: 在测试全绿且目录干净后，发起 PR。
