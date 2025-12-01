# CI/CD 与 AI 代码审查实施指南

## 1. 核心概念解析

### 什么是 CI/CD？
*   **CI (Continuous Integration, 持续集成)**：每次代码提交后，自动运行构建和测试，确保新代码没有破坏现有功能。
*   **CD (Continuous Deployment, 持续部署)**：测试通过后，自动将代码构建为制品（如 Docker 镜像）并部署到生产环境。

### 误区澄清
*   **误区**："CI 只能在本地运行，因为 GitHub 没有环境。"
*   **真相**：**GitHub Actions 提供完整的云端虚拟机环境**（Ubuntu/Windows/macOS）。它预装了 Python, Docker, Node.js 等。CI 流程完全在云端运行，不依赖开发者本地环境，确保了"环境一致性"。

### CI 测试 vs 本地测试
| 特性     | 本地测试 (`pytest`)    | CI 云端测试 (GitHub Actions)    |
| :------- | :--------------------- | :------------------------------ |
| **环境** | 开发者个人电脑 (macOS) | 干净的云端虚拟机 (Ubuntu)       |
| **状态** | 可能有残留数据/缓存    | 每次都是全新环境                |
| **范围** | 通常只跑单元测试       | 单元测试 + 集成测试 + E2E 测试  |
| **依赖** | 可能依赖本地配置       | 严格依赖 `pyproject.toml`       |
| **目的** | 开发时快速反馈         | 合并前的质量门禁 (Quality Gate) |

---

## 2. AI 驱动的代码审查 (AI PR Review) 方案对比

GitHub 本身不自带 AI 审查，但可以通过集成第三方工具实现。以下是主流方案对比：

| 维度         | **GitHub Copilot Enterprise**  | **CodeRabbit** (推荐)            | **Codium AI PR-Agent** (高性价比) |
| :----------- | :----------------------------- | :------------------------------- | :-------------------------------- |
| **性质**     | 官方原生集成                   | 第三方专业 SaaS                  | 开源项目 / GitHub App             |
| **核心功能** | 代码补全、Chat、PR 总结        | **深度代码审查**、交互式对话     | PR 描述生成、代码审查、改进建议   |
| **审查质量** | 侧重于总结和解释，审查能力较弱 | **非常深入**，能理解上下文和逻辑 | 良好，基于 OpenAI 模型            |
| **学习能力** | 中等                           | **强** (学习项目风格和历史反馈)  | 弱 (基于 Prompt)                  |
| **配置难度** | 简单 (开通即可)                | 简单 (安装 App)                  | 中等 (需配置 API Key)             |
| **价格**     | **$19/人/月** (Business版)     | **$15/仓库/月** (Pro版)          | **免费** (开源版) / Pro版付费     |
| **适用场景** | 已购买 Copilot 全家桶的团队    | 对代码质量要求极高的团队         | **预算有限的创业团队**            |

### 推荐方案：Codium AI PR-Agent (Phase 1) -> CodeRabbit (Phase 2)
对于当前阶段，建议使用开源免费的 **Codium AI PR-Agent** 配合 GitHub Actions，既能体验 AI 审查，又零成本。

---

## 3. 推荐实施路线图 (Roadmap)

我们采用**渐进式**策略，避免一次性引入过多复杂度。

### ✅ Phase 1: 基础 CI + 静态检查 (当前阶段 v0.6-v0.7)
*   **目标**：确保代码不崩，风格统一。
*   **动作**：
    1.  配置 GitHub Actions 运行 `pytest`。
    2.  配置 `ruff` 和 `black` 进行代码风格检查。
    3.  配置 `Dependabot` 监控依赖漏洞。
*   **Docker**：❌ 不构建。

### 📅 Phase 2: 引入 AI 审查 + 手动 Docker (v0.8-v0.9)
*   **目标**：提升 Code Review 效率，准备容器化。
*   **动作**：
    1.  集成 **Codium AI PR-Agent** 自动写 PR 描述和审查。
    2.  编写 `Dockerfile`。
    3.  本地手动构建镜像验证：`docker build -t moyan:v0.8 .`。
*   **Docker**：🟡 仅编写配置，手动构建。

### 🚀 Phase 3: 全自动 CD (v1.0 正式版)
*   **目标**：自动化发布流程。
*   **动作**：
    1.  配置自动构建 Docker 镜像（仅在打 tag 时触发）。
    2.  自动推送到 Docker Hub / 私有仓库。
    3.  (可选) 自动部署到测试环境。
*   **Docker**：✅ 自动化构建发布。

---

## 4. 实战配置 (Phase 1)

### `.github/workflows/ci.yml`

这是您现在就可以使用的配置，包含 Python 测试、代码风格检查和依赖安装。

```yaml
name: CI - Quality & Tests

on:
  push:
    branches: [main, feat/*]
  pull_request:
    branches: [main]

jobs:
  test:
    name: Test & Lint
    runs-on: ubuntu-latest
    
    steps:
      - name: Checkout code
        uses: actions/checkout@v3
      
      - name: Set up Python 3.11
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'
      
      # 使用 uv 极速安装依赖
      - name: Install uv
        run: |
          curl -LsSf https://astral.sh/uv/install.sh | sh
          echo "$HOME/.cargo/bin" >> $GITHUB_PATH
      
      - name: Install dependencies
        run: |
          uv sync --extra dev
      
      # 1. 代码风格检查 (Lint)
      - name: Lint with Ruff & Black
        run: |
          uv run black --check .
          uv run ruff check .
      
      # 2. 运行测试 (Test)
      # 运行真实的 pytest，和本地一样，但环境更纯净
      - name: Run Pytest
        run: |
          uv run pytest -v --cov=modules --cov-report=xml
      
      # 3. (可选) 上传测试覆盖率
      # - name: Upload coverage
      #   uses: codecov/codecov-action@v3
```

### `.github/dependabot.yml` (安全扫描)

```yaml
version: 2
updates:
  - package-ecosystem: "pip"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 10
```

---

## 5. 总结建议

1.  **立即行动**：在 `feat/memory-v0.7` 分支上添加 `.github/workflows/ci.yml`。这不需要任何成本，立即就能看到效果。
2.  **关于 Docker**：不要急于自动化构建。先在 v0.8 阶段手动跑通 Dockerfile，确保镜像可用，再在 v1.0 上线自动构建。
3.  **关于 AI**：如果想尝鲜 AI Review，可以申请 Codium AI 的免费 Token 并在 Actions 中配置，或者直接购买 CodeRabbit（体验最好）。

**Next Step**: 需要我为您直接创建 `.github/workflows/ci.yml` 文件吗？
