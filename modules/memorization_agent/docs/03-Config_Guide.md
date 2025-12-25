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

本模块的语义增强功能支持"附件式多模态"输入，允许将少量视频帧作为媒体附件与文本上下文一起提交给上游 LLM，以提升事实抽取的准确性。

### 关键点

- **模型要求**: 必须选用支持图像和文本输入的多模态模型。
- **统一配置**: LLM 提供商 (`provider`) 和 API 密钥 (`API Key`) 的配置统一在 `Memory` 模块 (位于 `modules/memory`) 的配置文件和 `.env` 文件中完成。`Memorization Agent` 只负责构建包含媒体附件的消息，具体的 API 对接由 `Memory` 模块的 `llm_adapter` 处理。
- **详细配置指南**: 参见 `docs/deployment/LLM_PROVIDER_CONFIG.md`

### 如何开启

#### 方式一：使用本地 SGLang 服务（推荐用于开发）

1.  **启动 SGLang 服务**:
    ```bash
    ./scripts/start_sglang_5070.sh --use-mirror-non-fp8
    ```

2.  **设置环境变量**:
    ```bash
    export SGLANG_BASE_URL=http://localhost:30000
    export SGLANG_MODEL=Qwen/Qwen3-VL-2B-Instruct
    ```

3.  **配置 memory.config.yaml**:
    ```yaml
    memory:
      llm:
        multimodal:
          provider: sglang
          model: Qwen/Qwen3-VL-2B-Instruct
          mapping_strategy: generic_image_url
    ```

#### 方式二：使用云端 API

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

| Provider | `provider` 值 | `model` 示例 | 环境变量 |
| :--- | :--- | :--- | :--- |
| **SGLang** | `sglang` | `Qwen/Qwen3-VL-2B-Instruct` | `SGLANG_BASE_URL`, `SGLANG_MODEL` |
| OpenAI | `openai` | `gpt-4o` | `OPENAI_API_KEY` |
| OpenRouter | `openrouter` | `qwen/qwen3-vl-8b-instruct` | `OPENROUTER_API_KEY` |
| Gemini | `gemini` | `gemini-2.5-flash-lite` | `GOOGLE_API_KEY` |
| Qwen | `qwen` | `qwen-omni` | `DASHSCOPE_API_KEY` |
| GLM | `glm` | `glm-4v` | `ZHIPUAI_API_KEY` |

## 四、配置校验

使用以下脚本来验证配置文件的语法和参数是否正确：

```bash
python -m modules.memorization_agent.scripts.mema_validate_config --config <your_config.yaml>
```
## 四、跨模态检索与图像缩略图

- 向量空间（Memory → vector_store.collections）：
  - text（1536）：语义文本主索引
  - clip_image（512）：OpenCLIP 对齐的图像语义向量（默认启用；支持“文本→图像”直达）
  - face（insightface 维度）：人脸身份空间（“找谁”）
  - image（兼容通道）：历史占位，逐步迁移到 face/clip_image

- 嵌入配置（vector_store.embedding）：
  - dim/distance 按集合维度设置；clip_image/face 需显式 dim
  - 默认 ANN 模态：`search.ann.default_modalities: [text, clip_image]`

- 缩略图与段级聚合（由 pipeline 生成）：
  - 每段采样 ≤12 帧做 OpenCLIP 向量均值池化生成“段级 clip_image 向量”
  - 每段选最多 3 张代表帧写入 `.artifacts/memorization/thumbnails`（256px JPEG），Memory 仅保存 URL
  - 后续可在 `memory` 配置中加入 TTL/配额清理（建议：30d，超限降级为仅向量）

示例（memory/config/memory.config.yaml）：

```yaml
memory:
  vector_store:
    collections:
      text: memory_text
      clip_image: memory_clip_image
      face: memory_face
    embedding:
      provider: qwen
      model: text-embedding-v2
      dim: 1536
      clip_image:
        provider: clip
        model: ViT-B/32
        dim: 512
      face:
        dim: 512  # 与 insightface 输出一致
  search:
    ann:
      default_modalities: [text, clip_image]
```

## 五、本地 ASR（Whisper）

- 路由配置（memorization.config.yaml → pipeline.asr）：

```yaml
pipeline:
  asr:
    mode: local   # local | hybrid | off
    model_size: small   # tiny|base|small|medium|large 或本地模型路径（如 modules/memorization_agent/ops/models/faster-whisper-base）
    device: auto        # auto|cpu|cuda|mps
    max_segment_s: 15
    rtf_threshold: 0.9  # hybrid 模式下，当 RTF>阈值将自动降级到 fallback_model
    fallback_model: tiny  # hybrid 模式的降级模型（可用官方名或本地路径）
```

- 行为：
  - local：强制本地 ASR（依赖缺失抛错）
  - hybrid：优先本地，失败回退占位分段（不中断流水线）
  - off：禁用音频处理

- 指标：`mema_asr_rtf`（实时因子 RTF=处理时长/音频时长），建议按 p50/p95 观测与调参

## 六、缩略图保留策略（TTL/配额）

- 建议在 `memorization.config.yaml` 增加：

```yaml
pipeline:
  thumbnails:
    ttl_seconds: 2592000   # 30d，清理过期缩略图
    max_files: 20000       # 文件数上限，超限按最老优先删除
    max_bytes: 2147483648  # 容量上限 2GB，超限按最老优先删除
    # 默认不配置或配置 kind: fs 即使用本地文件系统；如下为可选的 S3/MinIO 示例（非默认）
    # storage:
    #   kind: s3
    #   s3:
    #     bucket: moyan-mem
    #     prefix: memorization/thumbnails
    #     endpoint_url: http://127.0.0.1:9000
    #     access_key: minioadmin
    #     secret_key: minioadmin
    #     public_base_url: http://127.0.0.1:9000/moyan-mem  # 如配置则优先直链，否则使用签名URL
    #     sign_expire_seconds: 900
```

- 作用：
  - 在 `step_vision` 生成缩略图后执行一次保留策略，避免本地磁盘膨胀；
  - 支持本地 FS 与对象存储（S3/MinIO）两种适配；对象存储可配 CDN/base_url；

## 七、检索模态权重

- 可在 Memory 向量搜索中为模态设置权重（用于融合排序），例如：

```yaml
memory:
  vector_store:
    search:
      modality_weights:
        text: 1.0
        clip_image: 0.8
        image: 0.5
```

- 说明：权重只影响排序；search 阶段仍会对多模态并行召回结果基于 id 去重，保留得分更高的结果。

### 运行时热更新（无需重启）

- 通过 Memory API 动态覆盖权重（仅影响当前进程，适合实验/调参）：

```
GET  /config/search/modality_weights
POST /config/search/modality_weights {"weights": {"text":1.0, "clip_image":0.85}}
```

## 八、流式切片与帧治理（内存控制）

- `pipeline.streaming`（默认开启）

```yaml
pipeline:
  streaming:
    enable_frame_dedup: true          # 使用平均哈希做近似重复帧去重
    similarity_threshold: 5           # 哈希海明距离阈值（越小越严格）
    max_frames_in_memory: 1200        # 内存中最多保留帧数（>0 生效）
    drop_video_b64: true              # 不在 slice 中保留整段 video 的 base64
```

- 影响：显著降低长视频处理时的峰值内存；对检索与缩略图能力无影响（frames 仍可用）。

## 九、评测与权重扫描

- 数据集格式（JSONL，每行包含 `query` 与 `gold_ids`）：

```
{"query": "客厅 电视 遥控器", "gold_ids": ["<uuid-1>"]}
{"query": "人物对话", "gold_ids": ["<uuid-2>"]}
```

- 运行评测（默认 base_url=http://127.0.0.1:8000）：

```
scripts/eval/evaluate_search.py dataset.jsonl --scan --grid default --out .artifacts/eval_report.json
```

- 输出包含 acc@k 与 p50/p95 延迟，以及最优权重建议。
