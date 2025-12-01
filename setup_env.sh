#!/bin/bash

# MOYAN Agent Infrastructure 环境配置脚本
# 使用 UV 进行依赖管理

set -e

echo "🚀 开始配置 MOYAN Agent Infrastructure 环境..."

# 检查UV是否安装
if ! command -v uv &> /dev/null; then
    echo "❌ UV 未安装，请先安装 UV："
    echo "curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

echo "✅ UV 已安装: $(uv --version)"

# 进入项目目录
cd "$(dirname "$0")"

# 检查虚拟环境是否存在
if [ ! -d ".venv" ]; then
    echo "📦 创建UV虚拟环境..."
    uv venv
else
    echo "✅ 虚拟环境已存在"
fi

# 激活虚拟环境
echo "🔧 激活虚拟环境..."
source .venv/bin/activate

# 检查Python版本
echo "🐍 Python 版本: $(python --version)"

# 安装项目依赖（从 pyproject.toml）
echo "📥 安装项目核心依赖（从 pyproject.toml）..."
uv sync

# 检测硬件并选择合适的PyTorch版本
echo "🔍 检测硬件环境..."
if command -v nvidia-smi &> /dev/null; then
    echo "🎮 检测到NVIDIA GPU，安装CUDA版本PyTorch..."
    echo "   注意：PyTorch CUDA 版本需要手动安装（因为需要指定 index-url）："
    echo "   uv pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118"
    echo "   或使用: uv add --index-url https://download.pytorch.org/whl/cu118 torch torchvision torchaudio"
elif [[ "$OSTYPE" == "darwin"* ]] && [[ $(uname -m) == "arm64" ]]; then
    echo "🍎 检测到Apple Silicon，安装 PyTorch 可选依赖..."
    uv sync --extra torch
else
    echo "💻 检测到CPU环境，安装 PyTorch 可选依赖..."
    echo "   注意：CPU 版本 PyTorch 需要手动安装（因为需要指定 index-url）："
    echo "   uv pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu"
    echo "   或使用: uv add --index-url https://download.pytorch.org/whl/cpu torch torchvision torchaudio"
fi

# 安装可选依赖（如果需要）
echo ""
echo "📦 可选依赖安装说明："
echo "   - 开发工具: uv sync --extra dev"
echo "   - PyTorch 生态系统: uv sync --extra torch"
echo "   - 性能分析工具: uv sync --extra benchmark"
echo "   - 文档生成: uv sync --extra docs"
echo ""
echo "   注意：所有依赖（包括 psutil, jupyter, qdrant-client 等）"
echo "   已通过 'uv sync' 从 pyproject.toml 自动安装"

# 验证安装
echo "🧪 验证环境配置..."
python -c "
import sys
print('✅ Python:', sys.version)
try:
    import torch
    print('✅ PyTorch:', torch.__version__)
    if torch.cuda.is_available():
        print('✅ CUDA:', torch.version.cuda)
    elif hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
        print('✅ MPS (Apple Silicon): Available')
    else:
        print('✅ CPU: Available')
except ImportError:
    print('❌ PyTorch 未安装')

try:
    import fastapi
    print('✅ FastAPI:', fastapi.__version__)
except ImportError:
    print('❌ FastAPI 未安装')

try:
    import cv2
    print('✅ OpenCV:', cv2.__version__)
except ImportError:
    print('❌ OpenCV 未安装')

try:
    import insightface
    print('✅ InsightFace: 可用')
except ImportError:
    print('❌ InsightFace 未安装')

try:
    import moviepy
    print('✅ MoviePy: 可用')
except ImportError:
    print('❌ MoviePy 未安装')

try:
    import plotly.graph_objects as go
    import plotly.subplots
    print('✅ Plotly: 可用')
except ImportError:
    print('❌ Plotly 未安装')

try:
    import seaborn as sns
    print('✅ Seaborn: 可用')
except ImportError:
    print('❌ Seaborn 未安装')

try:
    import pandas as pd
    print('✅ Pandas: 可用')
except ImportError:
    print('❌ Pandas 未安装')

try:
    import psutil
    print('✅ Psutil: 可用')
except ImportError:
    print('❌ Psutil 未安装')

try:
    import qdrant_client
    print('✅ Qdrant Client: 可用')
except ImportError:
    print('❌ Qdrant Client 未安装')

try:
    import hydra
    import omegaconf
    print('✅ Hydra/OmegaConf: 可用')
except ImportError:
    print('❌ Hydra/OmegaConf 未安装')
"

echo ""
echo "🎉 环境配置完成！"
echo ""
echo "📋 使用说明："
echo "1. 激活环境: source .venv/bin/activate"
echo "2. 运行测试: uv run pytest"
echo "3. 代码格式化: uv run black . && uv run ruff check ."
echo "4. 启动服务: uv run uvicorn modules.memory.api.server:app --host 0.0.0.0 --port 8000"
echo ""
echo "📁 项目结构："
echo "   modules/memory/          - 记忆模块"
echo "   modules/control_agent/   - 控制代理"
echo "   modules/memorization_agent/ - 记忆化代理"
echo ""
echo "⚡ UV 依赖管理（重要）："
echo "   - 添加依赖: uv add <package>"
echo "   - 移除依赖: uv remove <package>"
echo "   - 同步依赖: uv sync"
echo "   - 运行脚本: uv run <script.py>"
echo "   - 查看缓存: du -sh ~/.cache/uv/"
echo "   - 清理缓存: uv cache clean"
echo ""
echo "⚠️  注意：本项目使用 uv 作为包管理器，不要使用 pip！"
