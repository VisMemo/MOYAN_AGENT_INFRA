# 多模态依赖安装指南

本指南详细说明了启用 `Memorization Agent` 的完整多模态 (视觉/音频) 能力所需的系统和 Python 依赖，以及相关的模型配置。

## 一、系统依赖

- **ffmpeg**: `moviepy` 库的核心依赖，用于处理音视频文件。
  - **macOS**: `brew install ffmpeg`
  - **Ubuntu**: `sudo apt-get install -y ffmpeg`
- **libsndfile**: `torchaudio` 库可能需要此依赖，用于读写音频文件。
  - **Ubuntu**: `sudo apt-get install -y libsndfile1`

## 二、Python 依赖

建议在 Python 3.11 的虚拟环境中安装以下依赖。

- **视觉 (Vision)**:
  - `opencv-python`: 用于图像处理。
  - `moviepy`: 用于视频文件操作。
  - `insightface`: 用于人脸检测和识别。
  - `onnxruntime`: `insightface` 的推理引擎。

- **音频 (Audio)**:
  - `torch` & `torchaudio`: PyTorch 核心库和音频处理库。请确保安装与您的硬件 (CPU/CUDA) 匹配的版本。
  - `speakerlab`: 用于声纹嵌入提取 (ERes2NetV2)。
  - `pydub`: 用于音频段的切分和操作。

### 示例安装 (CPU 版本)

```bash
# 安装视觉相关库
pip install opencv-python moviepy insightface onnxruntime pydub

# 安装 PyTorch 和 torchaudio (CPU 版)
pip install torch==2.3.1 torchaudio==2.3.1 --index-url https://download.pytorch.org/whl/cpu

# 安装声纹识别库
pip install speakerlab
```

*注意：如果使用 GPU，请根据您的 CUDA 版本从 PyTorch 官网获取对应的 `torch` 和 `torchaudio` 安装命令。*

## 三、模型与权重文件

- **人脸识别模型**: `insightface` 库在首次运行时会自动下载 `buffalo_l` 模型到用户缓存目录。
- **声纹识别权重**: `voice_processing` 模块需要预训练的权重文件 `pretrained_eres2netv2w24s4ep4.ckpt`。请将此文件放置在 `modules/memorization_agent/ops/models/` 目录中。

## 四、相关配置文件

- **`memorization.config.yaml`**: 在此文件中设置 `pipeline.enable_diarization: true` 来开启音频处理中的说话人分离功能。
- **`processing_config.json`**: 此文件包含多模态处理的底层参数，例如：
  - `face_detection_score_threshold`, `face_quality_score_threshold`
  - `min_duration_for_audio`, `max_retries`
  - `img_matching_threshold`, `audio_matching_threshold`
  (详细调参说明请参考 `06-Tuning_and_Troubleshooting.md`)
- **`memory.config.yaml`**: 在 `Memory` 模块中，需要选择一个支持多模态的 LLM (如 `gpt-4o`) 并配置好相关凭据，以支持 ASR 和语义增强功能。
