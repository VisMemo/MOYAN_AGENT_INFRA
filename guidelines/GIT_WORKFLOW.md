## 核心原则

1. **Main 是唯一的真理：** 所有的功能分支都是暂时的。
2. **以变基（Rebase）代替合并（Merge）：** 在本地同步代码时，永远使用 Rebase。
3. **一次性分支：** 分支合并即焚，绝不复用。

---

## 标准工作流六步法

### 1. 起步：切出新分支 (Start)

永远不要直接在本地 `main` 上开发，也不要复用旧分支。每次开始新任务，都从最新的 `main` 切分。

```bash
git checkout main
git pull origin main       # 保证基座是最新的
git checkout -b feat/user-login  # 命名建议：类型/功能名
```

**分支命名规范：**
- `feat/功能名` - 新功能开发
- `fix/问题描述` - Bug 修复
- `refactor/重构内容` - 代码重构
- `docs/文档主题` - 文档更新
- `chore/任务描述` - 杂项任务

---

### 2. 开发：小步提交 (Dev & Commit)

在本地进行代码编写，遵循"小步快跑"原则。

```bash
# ...写代码...
git add .
git commit -m "feat: 实现登录接口校验"
# ...再写一点...
git commit -m "fix: 修复校验逻辑漏洞"
```

**提交信息规范（遵循 Conventional Commits）：**
- `feat:` 新功能
- `fix:` Bug 修复
- `docs:` 文档变更
- `style:` 代码格式（不影响功能）
- `refactor:` 重构
- `test:` 测试相关
- `chore:` 构建/工具链相关

---

### 3. 同步：变基与测试 (Sync & Verify) —— **最关键的一步**

在准备 Push 之前，或者发现远程 `main` 有更新时，将你的代码"搬运"到最新的 `main` 之上。

```bash
git fetch origin               # 1. 获取远程最新状态
git rebase origin/main         # 2. 把你的积木挪到最新地基上
```

**如果有冲突：**
```bash
# 1. 解决冲突文件
# 2. 标记为已解决
git add .
# 3. 继续 rebase
git rebase --continue
```

**⚠️ 必做动作：** Rebase 完成后，**立即在本地运行测试/编译**。这是为了防止"逻辑冲突"（代码没冲突，但逻辑跑不通）。

```bash
# 根据项目类型选择合适的验证命令
pytest                          # Python 项目
npm test                        # Node.js 项目
make test                       # Makefile 项目
uv run pytest                   # 使用 uv 的 Python 项目
```

---

### 4. 推送：安全强推 (Push)

因为 Rebase 修改了历史，你需要强制推送。为了防止覆盖同事的代码，使用"带租约的强推"。

```bash
git push --force-with-lease origin feat/user-login
```

**`--force-with-lease` 的作用：**
- 如果远程分支被其他人修改过，推送会失败（防止误覆盖）
- 比 `--force` 安全得多，是团队协作的必备选项

**首次推送：**
```bash
git push -u origin feat/user-login
```

---

### 5. 合并：代码审查 (PR & Merge)

在 GitHub/GitLab 界面操作：

1. **发起 Pull Request**
   - 填写清晰的 PR 描述
   - 关联相关 Issue（如有）
   - 添加必要的 Reviewer

2. **等待 CI 流水线（自动化测试）变绿**
   - 确保所有测试通过
   - 确保代码质量检查通过
   - 确保构建成功

3. **Code Review 通过**
   - 响应 Review 意见
   - 必要时进行修改并重新推送

4. **点击 "Squash and Merge"（扁平化合并）**
   - Squash 会把你分支上的碎 commit 合成一个整洁的 commit 进入 main
   - 保持主干清爽，便于追溯和回滚

**⚠️ 重要：** 合并时选择 **Squash and Merge**，不要使用普通 Merge 或 Rebase Merge。

---

### 6. 闭环：清理与重启 (Cleanup)

PR 合并后，该分支使命结束。

```bash
git checkout main
git pull origin main              # 拉取包含你刚才合并代码的最新 main
git branch -d feat/user-login     # 删除旧分支
# 🔁 回到第1步，切出新分支 feat/next-feature
```

**如果需要删除远程分支（可选）：**
```bash
git push origin --delete feat/user-login
```

---

## 为什么这个流程是"稳健"的？

| 环节                  | 为什么稳健？                                                                                                              |
| :-------------------- | :------------------------------------------------------------------------------------------------------------------------ |
| **同步 (Rebase)**     | 确保你的代码是基于**此时此刻**最新的 `main` 开发的。你处理了所有历史包袱，而不是把包袱留给 Merge 节点。                   |
| **验证 (Local Test)** | 在 Push 前就在本地发现了"逻辑冲突"，而不是等到上线后才炸。                                                                |
| **推送 (Lease)**      | `--force-with-lease` 就像给枪加了保险，防止你误删队友刚才帮你改的代码。                                                   |
| **合并 (Squash)**     | `main` 分支只有功能维度的记录（"完成登录"、"完成支付"），没有开发过程的琐碎记录（"修复错别字"），回滚和排查问题非常容易。 |
| **生命周期**          | **分支用完即弃**。彻底根除了"长期分支"带来的合并地狱。                                                                    |

---

## 常见场景处理

### 场景1：Rebase 过程中遇到冲突

```bash
# 1. 查看冲突文件
git status

# 2. 手动编辑冲突文件，解决冲突标记
# <<<<<<< HEAD
# 你的代码
# =======
# 别人的代码
# >>>>>>> commit-hash

# 3. 标记为已解决
git add <解决的文件>

# 4. 继续 rebase
git rebase --continue

# 如果想放弃 rebase
git rebase --abort
```

### 场景2：推送时发现远程分支已更新

```bash
# 1. 先拉取远程分支的最新改动
git fetch origin

# 2. Rebase 到远程分支上
git rebase origin/feat/user-login

# 3. 再次推送
git push --force-with-lease origin feat/user-login
```

### 场景3：需要临时切换到其他分支

```bash
# 1. 暂存当前工作
git stash save "临时保存：正在开发的功能"

# 2. 切换到其他分支
git checkout other-branch

# 3. 完成其他工作后，切换回来
git checkout feat/user-login

# 4. 恢复暂存的工作
git stash pop
```

### 场景4：提交了错误的代码，想修改最近的 commit

```bash
# 修改最近一次提交的内容
git add <修改的文件>
git commit --amend

# 修改最近一次提交的消息
git commit --amend -m "新的提交消息"

# ⚠️ 如果已经推送到远程，需要强制推送
git push --force-with-lease origin feat/user-login
```

---

## 给架构师的建议 (Next Step)

作为一个创业团队的架构师，这套流程依赖于**"自觉"**（自觉 Rebase，自觉跑测试）。

为了进一步稳健，建议你在项目中配置 **Pre-push Hook**（使用 Husky 等工具）。

### 实施 Pre-push Hook

**效果：** 当开发者执行 `git push` 时，脚本自动在后台跑一遍单元测试。如果测试挂了，Push 直接失败。这能从物理上阻止"坏代码"进入 PR。

**示例实现（使用 Husky）：**

1. 安装 Husky（以 Node.js 项目为例）：
```bash
npm install --save-dev husky
npx husky install
```

2. 添加 pre-push hook：
```bash
npx husky add .husky/pre-push "npm test"
```

3. Python 项目可以使用 pre-commit：
```bash
pip install pre-commit
```

创建 `.pre-commit-config.yaml`：
```yaml
repos:
  - repo: local
    hooks:
      - id: pytest
        name: pytest
        entry: pytest
        language: system
        pass_filenames: false
        always_run: true
        stages: [push]
```

---

## CI/CD 集成建议

### GitHub Actions 示例

创建 `.github/workflows/pr-check.yml`：

```yaml
name: PR Check

on:
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.10'
      
      - name: Install dependencies
        run: |
          pip install uv
          uv sync
      
      - name: Run tests
        run: uv run pytest
      
      - name: Run linters
        run: |
          uv run black --check .
          uv run ruff check .
```

---

## 最佳实践总结

1. ✅ **永远从最新的 main 切分支**
2. ✅ **小步提交，写清晰的 commit message**
3. ✅ **Rebase 后必须本地测试**
4. ✅ **使用 `--force-with-lease` 而非 `--force`**
5. ✅ **PR 合并后立即删除分支**
6. ✅ **配置 CI/CD 自动化测试**
7. ✅ **使用 Git Hooks 强制执行规范**

---

## 团队协作约定

### Code Review 规范

1. **PR 描述必须包含：**
   - 背景：为什么要做这个修改
   - 改动：具体改了什么
   - 测试：如何验证改动是否正确
   - 截图：如果涉及 UI 改动

2. **Review 时限：**
   - 普通 PR：24 小时内完成初次 Review
   - 紧急 PR：4 小时内完成

3. **Approval 要求：**
   - 至少 1 人 Approve
   - 所有 CI 检查通过
   - 没有未解决的评论

### 分支保护规则

在 GitHub/GitLab 中为 `main` 分支设置保护规则：

- ✅ 禁止直接推送到 main
- ✅ 要求 PR 才能合并
- ✅ 要求至少 1 个 Approval
- ✅ 要求 CI 通过
- ✅ 要求分支是最新的（与 main 同步）
- ✅ 要求签名提交（可选）

---

## 参考资料

- [Trunk Based Development](https://trunkbaseddevelopment.com/)
- [Conventional Commits](https://www.conventionalcommits.org/)
- [Git Rebase vs Merge](https://www.atlassian.com/git/tutorials/merging-vs-rebasing)
- [GitHub Flow](https://docs.github.com/en/get-started/quickstart/github-flow)

---

## 问题排查

### Q: Rebase 后发现搞乱了，怎么办？

```bash
# 查看 reflog，找到 rebase 前的状态
git reflog

# 回退到 rebase 前的状态（假设是 HEAD@{2}）
git reset --hard HEAD@{2}
```

### Q: `--force-with-lease` 推送失败了？

说明远程分支被其他人修改过。正确处理：

```bash
# 1. 先拉取远程改动
git fetch origin

# 2. Rebase 到远程分支
git rebase origin/feat/user-login

# 3. 解决冲突（如有）

# 4. 再次推送
git push --force-with-lease origin feat/user-login
```

### Q: Squash Merge 后原分支的提交历史消失了？

这是正常的，Squash Merge 会将所有提交压缩成一个。如果需要保留详细历史：

- 在 PR 描述中详细记录改动
- 或者使用普通 Merge（但会使主干历史变复杂）

---

**Last Updated:** 2025-12-01  
**Maintained by:** MOYAN Team
