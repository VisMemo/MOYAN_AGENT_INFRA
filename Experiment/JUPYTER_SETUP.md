# 🚀 Jupyter Notebook UV环境配置指南

## ✅ 内核已配置完成

你的MOYAN Agent UV环境已经成功注册为Jupyter内核！

### 📋 可用内核

- **MOYAN Agent (UV)** - 推荐使用，包含所有多模态依赖
- **系统Python** - 备用选项

## 🎯 使用方法

### 1. 启动Jupyter Lab

```bash
# 确保在项目根目录
cd /Users/zhaoxiang/Documents/Code/moyan_distributed_HW_Agent/MOYAN_Agent_Infra

# 激活UV环境（推荐）
source .venv/bin/activate

# 启动Jupyter Lab
jupyter lab
```

### 2. 替代启动方法（如果环境变量有问题）

```bash
# 方法2：直接使用UV环境启动
.venv/bin/jupyter lab

# 方法3：指定Python路径启动
cd /Users/zhaoxiang/Documents/Code/moyan_distributed_HW_Agent/MOYAN_Agent_Infra
python -m jupyter lab
```

### 3. 选择正确内核

1. 在Jupyter Lab中打开notebook
2. 在右上角点击内核选择器
3. 选择 **"MOYAN Agent (UV)"**
4. 如果提示切换内核，点击确认

### 4. 验证环境

在notebook中运行以下代码验证环境：

```python
# 验证Python路径
import sys
print(f"Python路径: {sys.executable}")

# 验证关键依赖
import torch
print(f"PyTorch: {torch.__version__}")
print(f"MPS可用: {torch.backends.mps.is_available()}")

import insightface
print(f"InsightFace: {insightface.__version__}")

import open_clip
print(f"OpenCLIP: {open_clip.__version__}")

# 验证权重文件
from pathlib import Path
weights_path = Path.cwd() / "modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt"
if weights_path.exists():
    print(f"✅ 权重文件存在: {weights_path.stat().st_size:,} bytes")
else:
    print("⚠️ 权重文件需要下载")
```

## 📦 已安装的依赖

你的UV环境已包含以下关键依赖：

### ✅ 核心依赖
- **PyTorch**: 2.8.0 (支持Apple Silicon MPS)
- **InsightFace**: 0.7.3 (人脸检测和识别)
- **OpenCLIP**: 3.2.0 (图像-文本嵌入)
- **SpeakerLab**: 可用 (语音处理)

### ✅ 支持库
- OpenCV, matplotlib, seaborn, plotly
- pandas, numpy, Pillow
- jupyter, ipykernel

## 🛠️ 故障排除

### 问题1：内核启动失败

**症状**: 选择内核后notebook无法启动

**解决方案**:
```bash
# 重新安装内核
source .venv/bin/activate
pip install ipykernel
python -m ipykernel install --user --name=moyan-agent --display-name="MOYAN Agent (UV)" --replace
```

### 问题2：依赖包找不到

**症状**: Import Error for specific packages

**解决方案**:
```bash
# 确保在正确的环境中
source .venv/bin/activate
pip list | grep -E "(torch|insightface|open_clip)"

# 如果缺少包，重新安装
pip install -e .
```

### 问题3：权重文件不存在

**症状**: 权重文件检查失败

**解决方案**:
```bash
# 运行下载脚本
python scripts/download_weights.py

# 或手动下载
wget https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt \
  -O modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt
```

### 问题4：环境激活问题

**症状**: 激活环境后仍然使用系统Python

**解决方案**:
```bash
# 检查环境是否正确激活
echo $VIRTUAL_ENV

# 应该显示: /Users/zhaoxiang/Documents/Code/moyan_distributed_HW_Agent/MOYAN_Agent_Infra/.venv

# 直接使用UV环境的Python
.venv/bin/python -c "import torch; print(torch.__version__)"
```

## 🔄 更新内核

如果需要重新创建内核：

```bash
# 1. 删除现有内核
jupyter kernelspec uninstall moyan-agent

# 2. 重新安装
source .venv/bin/activate
python -m ipykernel install --user --name=moyan-agent --display-name="MOYAN Agent (UV)"

# 3. 重启Jupyter Lab
```

## 🧪 快速测试

运行以下命令快速测试环境：

```bash
# 启动Jupyter Lab
source .venv/bin/activate
jupyter lab

# 在新的Python文件中测试
.venv/bin/python -c "
import torch, insightface, open_clip
print('所有依赖已正确安装！')
print(f'PyTorch: {torch.__version__}')
print(f'MPS可用: {torch.backends.mps.is_available()}')
"
```

## 🎉 开始实验

现在你可以：

1. **打开实验notebook**: `Experiment/01_Memory_Pipeline_Visualization.ipynb`
2. **选择UV内核**: "MOYAN Agent (UV)"
3. **运行完整的多模态记忆系统实验**

所有依赖都已预装并验证可用，包括：
- ✅ PyTorch 2.8.0 with MPS support
- ✅ InsightFace 0.7.3
- ✅ OpenCLIP 3.2.0
- ✅ SpeakerLab
- ✅ 所有支持库

---

**🚀 准备好开始你的多模态AI探索之旅了吗？**

**提示**: 如果遇到任何问题，先检查notebook右上角是否选择了正确的内核 "MOYAN Agent (UV)"。