# 🚀 MOYAN Agent Infra 环境配置完整指南

## 📋 概述

本文档提供了MOYAN Agent Infra项目的完整环境配置指南，包括依赖安装、模型权重下载、环境验证等所有必要步骤。

## 🎯 系统要求

### 硬件要求
- **CPU**: 4核心以上推荐
- **内存**: 16GB以上推荐（大视频处理需要更多）
- **存储**: 至少10GB可用空间（模型权重缓存）
- **GPU**: 可选，支持CUDA/MPS加速

### 操作系统支持
- **macOS**: 10.15+ (推荐Apple Silicon M系列)
- **Linux**: Ubuntu 18.04+, CentOS 7+
- **Windows**: Windows 10/11 (WSL2推荐)

### 软件依赖
- **Python**: 3.11+
- **UV**: 最新版本（推荐包管理器）
- **Git**: 用于代码管理

---

## 🔧 第一步：基础环境安装

### 1.1 安装Python和UV

#### macOS (推荐)
```bash
# 安装Homebrew (如果没有)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# 安装Python 3.11
brew install python@3.11

# 安装UV (推荐)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

#### Linux (Ubuntu/Debian)
```bash
# 更新包管理器
sudo apt update

# 安装Python 3.11
sudo apt install python3.11 python3.11-venv python3.11-dev

# 安装UV
curl -LsSf https://astral.sh/uv/install.sh | sh
```

#### Windows
```powershell
# 使用Chocolatey或下载官方安装包
choco install python311

# 安装UV
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 1.2 验证安装

```bash
# 检查Python版本
python3.11 --version

# 检查UV版本
uv --version
```

---

## 📁 第二步：项目环境配置

### 2.1 克隆项目并创建环境

```bash
# 进入项目目录
cd /path/to/MOYAN_Agent_Infra

# 创建UV虚拟环境
uv venv

# 激活环境
# macOS/Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate
```

### 2.2 配置镜像源（中国用户推荐）

```bash
# 设置pip镜像源
uv pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple/
uv pip config set global.extra-index-url https://mirrors.aliyun.com/pypi/simple/
```

---

## 📦 第三步：核心依赖安装

### 3.1 基础依赖安装

```bash
# 进入项目目录
cd MOYAN_Agent_Infra

# 安装项目依赖（使用清华镜像）
uv pip install -e . -i https://pypi.tuna.tsinghua.edu.cn/simple/
```

### 3.2 多模态AI依赖

```bash
# 安装OpenCLIP（图像嵌入）
uv pip install open_clip_torch -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 安装InsightFace（人脸检测）
uv pip install insightface -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 安装SpeakerLab（语音处理）
uv pip install speakerlab -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 安装OpenCV（图像处理）
uv pip install opencv-python -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 安装HDBSCAN（聚类算法）
uv pip install hdbscan -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 安装ONNX运行时（模型推理）
uv pip install onnxruntime -i https://pypi.tuna.tsinghua.edu.cn/simple/
```

### 3.3 可视化和数据处理依赖

```bash
# Jupyter和相关可视化库
uv pip install jupyter matplotlib seaborn plotly -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 数据处理
uv pip install pandas numpy pillow -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 音频处理
uv pip install pydub -i https://pypi.tuna.tsinghua.edu.cn/simple/

# 图像和视频处理
uv pip install moviepy -i https://pypi.tuna.tsinghua.edu.cn/simple/
```

---

## 🤖 第四步：模型权重下载

### 4.1 自动下载模型（推荐）

大部分模型会在首次使用时自动下载：

#### InsightFace Buffalo_L模型
```python
import insightface
app = insightface.app.FaceAnalysis(name='buffalo_l')
# 模型会自动下载到 ~/.insightface/models/
```

#### OpenCLIP模型
```python
import open_clip
model, _, _ = open_clip.create_model_and_transforms('ViT-B-32', pretrained='openai')
# 模型会自动下载到 ~/.cache/clip/
```

### 4.2 手动下载模型（网络问题时使用）

#### ERes2NetV2语音模型权重

**下载位置：** `modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt`

**官方下载地址：** https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt

**下载方法：**

1. **自动下载脚本（推荐）：**
   ```bash
   # 运行权重下载脚本
   python scripts/download_weights.py
   ```

2. **使用wget下载：**
   ```bash
   cd modules/memorization_agent/ops/models/
   wget https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt
   ```

3. **使用curl下载：**
   ```bash
   cd modules/memorization_agent/ops/models/
   curl -o pretrained_eres2netv2w24s4ep4.ckpt https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt
   ```

4. **ModelScope页面下载：**
   - 访问：https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common
   - 直接点击下载 `pretrained_eres2netv2w24s4ep4.ckpt` 文件
   - 放置到指定目录

### 4.3 权重文件结构

创建必要的权重目录结构：

```bash
# 创建权重目录
mkdir -p modules/memorization_agent/ops/models

# 检查权重文件
ls -la modules/memorization_agent/ops/models/
```

**期望的文件结构：**
```
modules/memorization_agent/ops/models/
├── pretrained_eres2netv2w24s4ep4.ckpt  # ERes2NetV2语音模型权重
└── README.md                             # 权重说明文件
```

---

## 🔍 第五步：环境验证

### 5.1 运行环境检查脚本

```bash
# 激活环境
source .venv/bin/activate

# 运行完整环境检查
python scripts/verify_environment.py
```

如果没有脚本，可以手动检查：

```python
# 创建 verify_env.py
import sys
import torch
import insightface
import open_clip
import speakerlab

def check_environment():
    print("🔍 环境验证开始...")

    # PyTorch检查
    print(f"✅ PyTorch: {torch.__version__}")
    print(f"   MPS可用: {torch.backends.mps.is_available()}")
    print(f"   CUDA可用: {torch.cuda.is_available()}")

    # InsightFace检查
    try:
        app = insightface.app.FaceAnalysis(name='buffalo_l')
        print("✅ InsightFace: Buffalo_L模型可用")
    except Exception as e:
        print(f"❌ InsightFace问题: {e}")

    # OpenCLIP检查
    try:
        model, _, _ = open_clip.create_model_and_transforms('ViT-B-32', pretrained='openai')
        print("✅ OpenCLIP: ViT-B-32模型可用")
    except Exception as e:
        print(f"❌ OpenCLIP问题: {e}")

    # SpeakerLab检查
    try:
        import speakerlab
        print("✅ SpeakerLab: 可用")
    except Exception as e:
        print(f"❌ SpeakerLab问题: {e}")

    # 权重文件检查
    from pathlib import Path
    weights_path = Path("modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt")
    if weights_path.exists() and weights_path.stat().st_size > 1000:
        print("✅ ERes2NetV2权重文件: 存在")
    else:
        print("⚠️ ERes2NetV2权重文件: 需要手动下载")

if __name__ == "__main__":
    check_environment()
```

### 5.2 运行OpenCLIP专项测试

```bash
# 运行OpenCLIP测试
python Experiment/OpenCLIP_修复测试.py
```

---

## 🐛 第六步：常见问题解决

### 6.1 SSL证书问题

**症状：** 下载模型时出现SSL证书验证错误

**解决方案1：使用代理或VPN**
```bash
# 设置代理
export HTTP_PROXY=http://your-proxy:port
export HTTPS_PROXY=http://your-proxy:port
```

**解决方案2：临时禁用SSL验证（仅开发环境）**
```python
import ssl
import os
ssl._create_default_https_context = ssl._create_unverified_context
os.environ['PYTHONHTTPSVERIFY'] = '0'
```

**解决方案3：更新证书**
```bash
# macOS
brew install ca-certificates

# Linux
sudo apt update && sudo apt install ca-certificates
```

### 6.2 内存不足问题

**症状：** 处理大视频时内存溢出

**解决方案：**
```python
# 减少处理帧数
frames, base64_frames, base64_audio = load_and_preprocess_video(
    video_path,
    max_frames=30  # 减少帧数
)

# 分批处理
def process_in_batches(data, batch_size=10):
    for i in range(0, len(data), batch_size):
        batch = data[i:i+batch_size]
        # 处理批次
        process_batch(batch)
```

### 6.3 权重下载失败

**症状：** 模型权重下载中断或失败

**解决方案1：手动下载**
```bash
# 手动下载InsightFace Buffalo_L
wget https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip
unzip buffalo_l.zip -d ~/.insightface/models/
```

**解决方案2：使用镜像源**
```bash
# 设置HuggingFace镜像
export HF_ENDPOINT=https://hf-mirror.com
```

### 6.4 GPU加速问题

**症状：** 模型运行速度慢，未使用GPU加速

**解决方案：**
```python
# 检查可用设备
import torch
if torch.cuda.is_available():
    device = "cuda"
elif torch.backends.mps.is_available():
    device = "mps"
else:
    device = "cpu"

print(f"使用设备: {device}")

# 移动模型到GPU
model = model.to(device)
```

---

## 🚀 第七步：开始使用

### 7.1 启动Jupyter Lab

```bash
# 激活环境
source .venv/bin/activate

# 启动Jupyter Lab
jupyter lab
```

### 7.2 运行示例实验

```python
# 在Jupyter中运行
import sys
sys.path.append('.')

from modules.memorization_agent.application.orchestrator import Orchestrator
from modules.memorization_agent.application.config import get_processing_config

# 创建编排器
orchestrator = Orchestrator(config=get_processing_config())

# 处理视频
results = orchestrator.process_video("path/to/your/video.mp4")
```

### 7.3 运行完整实验

```bash
# 激活环境
source .venv/bin/activate

# 运行完整实验
python Experiment/01_Memory_Pipeline_Visualization.ipynb
```

---

## 📁 文件结构总览

### 项目目录结构
```
MOYAN_Agent_Infra/
├── .venv/                          # 虚拟环境
├── modules/                         # 核心模块
│   ├── memorization_agent/         # 记忆智能体
│   │   ├── ops/                    # 操作模块
│   │   │   ├── models/             # 模型权重目录
│   │   │   ├── face_processing.py  # 人脸处理
│   │   │   ├── voice_processing.py # 语音处理
│   │   │   └── ...
│   │   └── ...
│   ├── memory/                      # 记忆模块
│   └── shared/                      # 共享模块
├── scripts/                         # 脚本目录
│   ├── download_weights.py          # 权重下载脚本
│   ├── verify_environment.py        # 环境验证脚本
│   └── ...
├── Experiment/                      # 实验目录
│   ├── 01_Memory_Pipeline_Visualization.ipynb  # 主实验
│   ├── OpenCLIP_安装指南.md         # OpenCLIP安装指南
│   ├── OpenCLIP_修复测试.py          # OpenCLIP测试脚本
│   └── 快速启动指南.md               # 快速启动指南
├── pyproject.toml                   # 项目配置
├── ENVIRONMENT_SETUP.md             # 本文件
└── README.md                        # 项目说明
```

### 缓存目录结构
```
~/.cache/                           # 缓存根目录
├── clip/                           # OpenCLIP模型缓存
├── torch/                          # PyTorch缓存
└── huggingface/                    # HuggingFace缓存

~/.insightface/                    # InsightFace缓存
└── models/                         # 模型文件
    └── buffalo_l/                  # Buffalo_L模型
```

---

## 📞 获取帮助

### 文档资源
- **OpenCLIP文档**: `Experiment/OpenCLIP_安装指南.md`
- **快速启动**: `Experiment/快速启动指南.md`
- **权重说明**: `modules/memorization_agent/ops/models/README.md`

### 诊断脚本
```bash
# 环境诊断
python scripts/verify_environment.py

# OpenCLIP测试
python Experiment/OpenCLIP_修复测试.py

# 权重下载
python scripts/download_weights.py
```

### 常用命令速查
```bash
# 激活环境
source .venv/bin/activate

# 检查依赖
uv pip list | grep -E "(torch|insightface|open_clip|speakerlab)"

# 检查模型权重
ls -la modules/memorization_agent/ops/models/

# 启动实验
jupyter lab
```

---

## ✅ 验证清单

完成安装后，请确认以下项目：

- [ ] Python 3.11+ 已安装
- [ ] UV 虚拟环境已创建并激活
- [ ] 核心依赖包已安装
- [ ] OpenCLIP 可正常使用
- [ ] InsightFace Buffalo_L 模型已下载
- [ ] SpeakerLab 可正常导入
- [ ] PyTorch MPS/CUDA 加速可用
- [ ] ERes2NetV2w24s4ep4 权重文件已下载（可选）
- [ ] Jupyter Lab 可正常启动
- [ ] 示例代码可正常运行

---

## 🎉 完成安装

恭喜！您已经完成了MOYAN Agent Infra的完整环境配置。

现在您可以：
1. **启动Jupyter Lab** 开始实验
2. **运行多模态记忆系统** 处理视频数据
3. **探索人脸识别和语音处理** 功能
4. **构建自己的记忆应用**

**开始您的多模态AI探索之旅吧！** 🚀

---

*最后更新：2025年10月*