# 快速开始 (E2E)

本指南旨在帮助开发者快速跑通一个端到端的 `Memorization Agent` 示例。

## 一、前置条件

- **Python 版本**: 3.11
- **安装依赖**: 在项目根目录执行 `pip install -e .[dev]`
- **多模态依赖**: 如需启用完整的视觉/音频处理能力，请遵循 `05-Multimodal_Dependency.md` 的指引安装相关依赖。

## 二、配置校验

在运行前，建议先校验配置文件，以确保所有参数正确无误。

- **校验开发环境配置**:
  ```bash
  python -m modules.memorization_agent.scripts.mema_validate_config --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml
  ```
- **校验生产环境配置**:
  ```bash
  python -m modules.memorization_agent.scripts.mema_validate_config --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.prod.yaml
  ```

## 三、运行端到端示例

- **处理单个视频**:
  ```bash
  python -m modules.memorization_agent.scripts.e2e_minimal_demo /path/to/video.mp4 --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml --summary-out .artifacts/mema_summary.json
  ```
  *注：在开发配置中，视觉/音频算子是懒加载的，并且 `diarization` (说话人分离) 默认关闭。*

- **监听模式 (单次运行)**:
  ```bash
  python -m modules.memorization_agent.scripts.watch_and_run --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml --once
  ```

## 四、实用技巧

- **跳过图像附件**: 设置环境变量 `MEMA_ATTACH_FRAMES=0` 可以在 LLM 提示中禁用图像附件，以减少请求体大小。
- **Memory API 鉴权**: 如果 `Memory` 模块的 HTTP 服务开启了鉴权，请确保已导出 `MEMORY_API_TOKEN` 环境变量。

## 五、E2E 检查清单

1.  **配置确认**:
    - **Memorization Agent**: 在 `memorization.config.yaml` 中，`pipeline.llm_semantic.enable=true` (如需语义增强)，`enable_diarization=true` (如需音频处理)。
    - **Memory Service**: 确保已选择支持多模态的 LLM (如 `gpt-4o`, `gemini-1.5-pro`, `qwen-omni`) 并配置了正确的凭据。
    - **Processing Config**: `processing_config.json` 中的参数保持默认或已根据 `06-Tuning_and_Troubleshooting.md` 进行微调。
2.  **运行产物**:
    - `e2e_minimal_demo.py` 脚本执行完成，并在指定的路径下生成 `summary.json` 文件，其中应包含 `vg_nodes` 和 `vg_edges`。
    - 运行日志中无持续性错误 (可通过 `/metrics_prom` 端点监控系统指标)。
3.  **数据核验**:
    - **视觉**: 在缓存目录中应生成 `faces.json`。在 `Memory` 后端应能查询到 `image` 类型的节点以及 `appears_in` 或 `located_in` 类型的边。
    - **音频**: 在缓存目录中应生成 `audios.json`。在 `Memory` 后端应能查询到 `voice` 类型的节点以及 `said_by` 类型的边。
    - **语义**: `semantic` 类型的文本条目应成功写入。如果启用了 `equivalence`，相关的候选关系应可通过 `/link` 接口进行确认。
