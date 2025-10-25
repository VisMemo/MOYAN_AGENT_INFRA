# 配置指南

本指南详细说明了 `Memorization Agent` 的配置体系，帮助用户理解和修改相关设置。

## 一、配置文件概览

- **`memorization.config.yaml`**: 主配置文件。包含了监听器 (`watcher`)、路由规则 (`routing`)、流水线 (`pipeline`) 和记忆模块 (`memory`) 的核心配置。
- **`profile.dev.yaml` / `profile.prod.yaml`**: 分别为开发和生产环境提供的预设配置文件，可作为参考或直接使用。
- **`processing_config.json`**: 专用于多模态处理的参数文件，定义了如人脸检测阈值、音频分段时长等底层算子的具体行为。

## 二、主配置 (`memorization.config.yaml`)

以下是一个示例配置，展示了各主要模块的常用参数。

```yaml
watcher:
  paths:
    - "/data/videos/work"
    - "/data/videos/home"
  patterns: ["*.mp4", "*.mov", "*.mkv"]
  ignore: ["*.partial", "*.tmp"]
  stability_window_sec: 5   # 文件大小在此秒数内无变化，则判为稳定
  dedup_cache_size: 1000    # 根据最近N个文件名进行去重

routing:
  # 定义路径到记忆域和用户的映射规则
  rules:
    - if_path_prefix: "/data/videos/work"
      memory_domain: "work"
      user_id_append: ["alice"]
    - if_path_prefix: "/data/videos/home"
      memory_domain: "home"

pipeline:
  concurrency: 2            # 同时处理的视频数量
  max_retries: 2            # 任务失败后的最大重试次数
  cache_dir: ".cache/memorization"   # 存放中间产物的缓存目录
  artifacts_dir: ".artifacts/memorization" # 存放最终产物 (如 summary.json) 的目录
  enable_ocr: true
  enable_object: true
  enable_scene: true
  enable_diarization: false # 是否启用说话人分离

memory:
  # Memory Service 的访问方式
  mode: "local"   # "local" 或 "http"
  base_url: "http://127.0.0.1:8000"  # mode=http 时必填
  batch:
    enabled: true
    max_items: 100 # 批量写入的最大条目数
```

## 三、多模态提供器配置

本模块的语义增强功能支持“附件式多模态”输入，允许将少量视频帧作为媒体附件与文本上下文一起提交给上游 LLM，以提升事实抽取的准确性。

### 关键点

- **模型要求**: 必须选用支持图像和文本输入的多模态模型。
- **统一配置**: LLM 提供商 (`provider`) 和 API 密钥 (`API Key`) 的配置统一在 `Memory` 模块 (位于 `modules/memory`) 的配置文件和 `.env` 文件中完成。`Memorization Agent` 只负责构建包含媒体附件的消息，具体的 API 对接由 `Memory` 模块的 `llm_adapter` 处理。

### 如何开启

1.  **在 Memory 模块中选择模型并配置凭据**:
    -   **选择模型**: 编辑 `modules/memory/config/memory.config.yaml`，在 `llm.multimodal` 部分指定 `provider` 和 `model`。
        ```yaml
        memory:
          llm:
            multimodal:
              provider: openai
              model: gpt-4o
        ```
    -   **配置凭据**: 在项目根目录的 `.env` 文件中，提供所选 `provider` 需要的 API 密钥。例如：
        ```
        OPENAI_API_KEY=sk-...
        ```

2.  **在 Memorization Agent 中开启语义增强**:
    -   编辑 `modules/memorization_agent/config/memorization.config.yaml`，确保 `llm_semantic.enable` 为 `true`。
        ```yaml
        pipeline:
          llm_semantic:
            enable: true
        ```

### 常见 Provider 填写示例

| Provider | `provider` 值 | `model` 示例 | .env 文件中的凭据 |
| :--- | :--- | :--- | :--- |
| OpenAI | `openai` | `gpt-4o` | `OPENAI_API_KEY=sk-...` |
| OpenRouter | `openrouter` | `openai/gpt-4o` | `OPENROUTER_API_KEY=sk-or-...` |
| Gemini | `gemini` | `gemini-1.5-pro` | `GOOGLE_API_KEY=...` |
| Qwen | `qwen` | `qwen-omni` | `DASHSCOPE_API_KEY=...` |
| GLM | `glm` | `glm-4v` | `ZHIPUAI_API_KEY=...` |

## 四、配置校验

使用以下脚本来验证配置文件的语法和参数是否正确：

```bash
python -m modules.memorization_agent.scripts.mema_validate_config --config <your_config.yaml>
```