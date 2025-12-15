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

**最新进展 (2025-12-15)**:
*   ✅ **Event Loop 问题已彻底解决**: 所有的同步测试用例 (`asyncio.run`/`run_until_complete`) 均已迁移为原生 `async def test_...`，消除了所有 `RuntimeError: There is no current event loop`。
*   ❌ **剩余错误 (52 Failed)**: 在解决了运行环境问题后，暴露出了真正的逻辑与接口不匹配问题。

**具体错误分类**:

1.  **Adapter 接口缺失 (`AttributeError`)**:
    *   `step_write_memory` 等管线步骤调用了 Adapter 的新方法（如 `set_routing_headers` 或 Graph API），但测试用的 `FakeAdapter`/`DummyAdapter` 是旧版的，未实现这些方法。
    *   涉及文件: `test_voice_face_cooccurrence.py`, `test_write_memory_with_vectors.py` 等。

2.  **逻辑断言失败 (`AssertionError`)**:
    *   在 `test_voice_face_said_by_mapping.py`, `test_step_slice_streaming.py` 等文件中，业务逻辑的输出与预期不符。
    *   这可能源于 TKG v1.0 的数据结构变更导致的映射逻辑变化。

3.  **Collection Errors**:
    *   `test_orchestrator_sampling_log.py` 曾出现语法错误，已修复。

**下一步行动 (Test Engineering)**:
1.  **修复 Mock Adapter**: 统一升级所有单元测试中的 `FakeAdapter`，为其补充缺失的方法（`set_routing_headers`, `graph_upsert_v0` 等）。
2.  **修复业务逻辑**: 逐个分析 `AssertionError`，确认是代码逻辑错误还是测试期望过时。如果是代码逻辑错误，依据 TKG v1.0 标准进行修正。
3.  **全量回归**: 确保持续集成通过，无隐患。
4.  **最终提交**: 代码库干净，测试全绿 --> 发起 PR。

---

### 5.1 进一步更新：测试“收敛与标准化”落地 (2025-12-15)

> 说明：上面的 “52 Failed” 是我们最初暴露问题时的快照；目前已经把“契约漂移/测试基础设施”类问题收敛掉了，剩下的是需要你拍板的设计/逻辑边界问题。

**阶段成果（A 类：契约/基础设施问题）**

- ✅ **私房 Mock 退出历史舞台**：新增标准化测试替身 `modules/memorization_agent/tests/mocks.py`，集中实现 `MockMemoryAdapter`（覆盖 `set_routing_headers/write/link/update/rollback_version` 等当前接口面），并在 `modules/memorization_agent/tests/conftest.py` 里统一接管注入，避免几十个测试文件各写各的过期 `_FakeAdapter`。
- ✅ **测试工具链对齐新消息格式**：新增 `modules/memorization_agent/tests/llm_testkit.py`，专门处理 LLM “content parts” 结构（文本/图片混合），让 LLM 相关测试不再对底层消息结构做脆弱假设。
- ✅ **API/依赖注入契约修复**：`modules/memorization_agent/api/saas_server.py` 修复 `Depends(auth)` 导致的 422（改为显式 `_tenant_id(Request)->str`），把“测试参数错位”问题消掉。
- ✅ **LLM 结构化输出的防御性规范化**：`modules/memorization_agent/application/llm_provider.py` 修复缩进错误并增强 `_validate_structured()`：过滤掉纯数字噪声（例如 `"123"`），避免写入无意义的语义条目；同时修正 “attach_frames 被 images_per_batch 意外覆盖” 导致的图片数量异常问题。
- ✅ **ASR 接口对齐**：`modules/memorization_agent/ops/voice_processing.py` 补齐 `asr_transcribe_with_adapt` 的模块级导出，解决测试侧 `AttributeError`。
- ✅ **配置兼容**：`modules/memorization_agent/application/config_validation.py` 放行历史遗留 key（`pipeline.semantic` / `pipeline.llm_semantic.fallback_from_tags`），避免配置校验把旧 profile 直接判死刑。
- ✅ **导入时副作用收敛**：`modules/memorization_agent/__init__.py` 调整为 lazy exports，降低 import-time 副作用（例如 Neo4j schema ensure 噪声）对测试启动的干扰。

**当前测试结论（你本机最新一次跑出来的结果）**

- ✅ 通过：220
- ❌ 失败：4
- ⏭️ 跳过：7

**剩余 4 个失败（B 类 / AB 边界：需要对齐“设计目标 vs 测试期望”）**

- `modules/memorization_agent/tests/unit/test_cooccurs_hot_reload.py::test_hot_reload_cooccurs_params`：默认配置时间窗与测试预期不一致（偏“配置/设计选择”）。
- `modules/memorization_agent/tests/unit/test_image_hash_utils.py::test_average_hash_and_distance`：当前 aHash 对纯色图像不可区分（偏“算法/测试夹具选择”）。
- `modules/memorization_agent/tests/unit/test_step_slice_streaming.py::test_step_slice_applies_dedup_and_cap`：测试期望 dedup+cap，但默认配置倾向不做 dedup（偏“产品默认策略”）。
- `modules/memorization_agent/tests/unit/test_voice_face_said_by_mapping.py::test_voice_face_cooccurrence_yields_character_and_said_by`：测试期望在 `step_fusion` 阶段就产出 `character_mappings`，但当前实现更偏向在后续写入阶段生成（偏“管线职责边界”）。

我已经把这 4 个失败用“选择题”形式整理在 `modules/memorization_agent/tests/FAILURE_DECISIONNAIRE.md`：每个失败给出 A/B/C 选项（改代码 / 改测试 / 改默认配置）和影响面，等你拍板后我们再进入 B 类修复周期。

**7 个 skip 的原因**

同样已整理在 `modules/memorization_agent/tests/FAILURE_DECISIONNAIRE.md` 的末尾（典型原因：缺少 `hypothesis`、缺少 demo 视频 `demo/data/Jian.mp4`、未开启 `RUN_REAL_BACKENDS_E2E=1`、torchaudio ABI 不匹配等）。另外，你本机图/向量库在后台“挂着”并不必然会让这些用例自动跑——有些 skip 是被显式的环境变量/依赖检查短路的。
