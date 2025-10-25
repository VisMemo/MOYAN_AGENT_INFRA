# 调参与故障排除

本指南提供了对 `processing_config.json` 中关键参数的调整建议，以及在 `memorization.config.yaml` 中与 LLM 相关的调优技巧和常见问题解决方案。

## 一、处理参数调优 (`processing_config.json`)

此文件定义了底层多模态算子的行为。调整这些参数会直接影响识别的精度和召回率。

- **`img_matching_threshold`**: `0.3` (人脸相似度匹配阈值)
  - **作用**: 高于此阈值的人脸被认为是同一个体。余弦相似度。
  - **调整**: 提高此值会使身份匹配更严格，减少误合并，但可能导致同一个人被分裂为多个身份；降低则相反。

- **`audio_matching_threshold`**: `0.6` (声纹相似度匹配阈值)
  - **作用**: 同上，但用于声纹匹配。

- **`face_detection_score_threshold`**: `0.85` (人脸检测置信度阈值)
  - **作用**: 只有高于此阈值的人脸检测结果才会被用于后续处理。
  - **调整**: 提高此值可得到更“纯净”的人脸结果，但可能漏掉模糊或遮挡的人脸；降低则相反。

- **`face_quality_score_threshold`**: `20.0` (人脸质量阈值)
  - **作用**: 低于此质量阈值的人脸样本不参与聚类。
  - **调整**: 提高此值可以保留更清晰的人脸，提升聚类纯度，但可能漏掉部分样本。

- **`vg_max_img_embeddings`**: `10` (每个人脸节点保存的最大嵌入数)
  - **作用**: 控制每个人脸身份节点存储的嵌入向量数量。
  - **调整**: 增加此值可以提升匹配的稳健性，但会增加存储和计算开销。

- **`min_duration_for_audio`**: `2` (音频分段的最短秒数)
  - **作用**: 短于此时长的音频片段将被丢弃。
  - **调整**: 提高到 3-4 秒可以过滤掉无意义的音频碎片，使 ASR 更稳定，但可能丢失简短对话。

## 二、提示与上下文调优 (`pipeline.llm_semantic`)

这些参数位于 `memorization.config.yaml` 中，用于控制 LLM 语义增强的行为。

- **`attach_frames`**: `2` (附加帧数)
  - **作用**: 控制在提交给 LLM 的提示中附加的视频帧数量。
  - **调整**: 建议设为 1-3。过多会显著增大请求体大小，可能导致 API 调用失败。

- **`include_*` 参数**: (例如 `include_samples`, `include_tag_summaries`)
  - **作用**: 控制是否在提示中包含样本、标签摘要等上下文信息。
  - **调整**: 按需关闭可以压缩上下文，减少 token 消耗和请求体大小。

- **`prompt_profile`**: `strict_json` (提示模板风格)
  - **作用**: 选择不同的提示模板。`strict_json` 强制要求 LLM 输出稳定的 JSON 结构。
  - **调整**: 当输出不稳定时，建议使用 `strict_json`。

## 三、常见问题 (FAQ)

- **问题：多模态功能未生效或报错。**
  - **解决方案**: 
    1.  请参考 `05-Multimodal_Dependency.md` 检查所有系统和 Python 依赖是否已正确安装。
    2.  请参考 `03-Config_Guide.md` 检查 `memory.config.yaml` 中是否已配置支持多模态的 LLM 模型及凭据。

- **问题：API 请求体过大 (Request Entity Too Large)。**
  - **解决方案**: 在 `memorization.config.yaml` 中，尝试减少 `attach_frames` 的数量，或在 `llm_semantic` 部分降低 `max_text_len` 和样本数量。

- **问题：LLM 输出不稳定或格式错误。**
  - **解决方案**: 
    1.  在 `memorization.config.yaml` 中，将 `prompt_profile` 设置为 `strict_json`。
    2.  适当减少 `include_*` 参数，减少注入的上下文信息量，以降低 LLM 的干扰。

- **问题：ASR 或其他识别过程太慢。**
  - **解决方案**: 
    1.  在 `memorization.config.yaml` 中，降低 `pipeline.concurrency` 的值，减少并行处理的视频数量。
    2.  关闭非必要的算子，例如 `enable_ocr: false`。
    3.  系统会利用 `cache_dir` 中的缓存，避免对同一文件进行重复计算。

- **问题：只想保留“谁说了什么”的核心信息。**
  - **解决方案**: 在 `memorization.config.yaml` 中，将 `enable_ocr`, `enable_object`, `enable_scene` 等设置为 `false`，仅保留 ASR 和人脸/声纹识别，以生成 `said_by` 和 `appears_in` 关系。