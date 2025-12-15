# PROCESS

本文件记录仓库级工程化变更的“实现 → 验证 → 结论”闭环，避免无意义的大文件/生成物污染版本库与 CI。

## 2025-12-14 — Repo hygiene: remove generated data from Git

### 目标
- 把本地运行产生的后端数据与前端依赖（`qdrant_storage/`、`node_modules/`）从 Git 历史中移除，避免仓库膨胀与 CI 传输浪费。
- 让这些目录在本地仍可用（不破坏开发者环境），但不会再被 Git 跟踪。

### 实现
- 更新 `.gitignore`：
  - 新增 `**/node_modules/`。
  - 新增 `infra_context.md`（本地上下文/草稿文件）。
- 使用 `git rm -r --cached` 从索引移除：
  - `qdrant_storage/`
  - `docs/BP/react-bp/node_modules/`
  - `docs/visual-structured-memory/node_modules/`
- 删除误入版本库的 `infra_context.md`（超大、无引用）。

### 验证
- `git status`：移除的目录不再以“修改/新增”形式污染工作区（由 `.gitignore` 兜底）。
- 变更集中为“忽略规则 + 从索引移除生成物”，不涉及业务代码路径。

### 结论
- 版本库体积与噪音显著降低；后续 CI/PR diff 更可读，历史更干净。

---

## 2025-12-14 — Branch diff index: classify changes by module

### 目标
- 把 `feat/mem-agent` 相对 `main` 的变更文件做成“模块/目录级索引”，让审查者能快速回答：除 `modules/memorization_agent` 之外，哪些功能点动了哪些文件。

### 实现
- 更新 `diff_summary_feat_mem_agent.md`：
  - 以 `git diff --name-status --no-renames main...HEAD` 作为唯一事实来源。
  - 按模块/目录边界拆分清单，并对 `docs/*/node_modules` 这种超大规模删除做目录级归并（避免 2W+ 行噪音）。
  - 单列“工作区额外文件/ignored 产物”，避免把本地生成物误当成分支 diff。

### 验证
- 用脚本对比：`git diff --name-only --no-renames main...HEAD`（剔除 `docs/*/node_modules`）与文档内列出的路径集合一致（0 missing）。

### 结论
- 文档现在是可审计的 file index：既不丢文件，也不被生成物淹没，审查成本可控。
