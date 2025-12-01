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

# 安装核心依赖
echo "📥 安装核心依赖..."
uv pip install \
    requests \
    neo4j \
    python-dotenv \
    pydantic \
    fastapi \
    uvicorn \
    PyYAML \
    aiofiles \
    numpy

echo "📥 安装Web和LLM依赖..."
uv pip install \
    google-generativeai \
    litellm

echo "📥 安装数据处理依赖..."
uv pip install \
    scikit-learn \
    pandas \
    scipy

echo "📥 安装可视化依赖..."
uv pip install \
    plotly>=6.3.0 \
    seaborn>=0.13.2

echo "📥 安装计算机视觉依赖..."
uv pip install \
    opencv-python \
    Pillow

echo "📥 安装视频处理依赖..."
uv pip install \
    moviepy \
    pydub

echo "📥 安装聚类算法..."
uv pip install \
    hdbscan

# 检测硬件并选择合适的PyTorch版本
echo "🔍 检测硬件环境..."
if command -v nvidia-smi &> /dev/null; then
    echo "🎮 检测到NVIDIA GPU，安装CUDA版本PyTorch..."
    uv pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
elif [[ "$OSTYPE" == "darwin"* ]] && [[ $(uname -m) == "arm64" ]]; then
    echo "🍎 检测到Apple Silicon，安装MPS版本PyTorch..."
    uv pip install torch torchvision torchaudio
else
    echo "💻 安装CPU版本PyTorch..."
    uv pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
fi

# 安装系统监控依赖
echo "⚡ 安装系统监控依赖..."
uv pip install \
    psutil>=5.9.0

# 安装Jupyter环境
echo "📓 安装Jupyter环境..."
uv pip install \
    jupyter>=1.0.0 \
    ipykernel>=6.0.0 \
    ipywidgets>=8.0.0

# 安装数据库连接依赖
echo "🗄️ 安装数据库连接依赖..."
uv pip install \
    qdrant-client>=1.14.3

# 安装搜索算法依赖
echo "🔍 安装搜索算法依赖..."
uv pip install \
    rank-bm25>=0.2.2

# 安装本地嵌入/多模态依赖（用于使用 modules/memorization_agent/ops/models 本地模型）
echo "🧠 安装本地嵌入模型依赖..."
uv pip install \
    sentence-transformers==2.7.0 \
    transformers==4.39.3 \
    tokenizers==0.15.2

# 安装开发工具
echo "🛠️ 安装开发工具..."
uv pip install \
    pytest \
    pytest-asyncio \
    black \
    ruff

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
"

echo ""
echo "🎉 环境配置完成！"
echo ""
echo "📋 使用说明："
echo "1. 激活环境: source .venv/bin/activate"
echo "2. 运行测试: pytest"
echo "3. 代码格式化: black . && ruff check ."
echo "4. 启动服务: uvicorn MOYAN_Agent_Infra.modules.control_agent.api.server:create_app --host 0.0.0.0 --port 8000"
echo ""
echo "📁 项目结构："
echo "   modules/memory/          - 记忆模块"
echo "   modules/control_agent/   - 控制代理"
echo "   modules/memorization_agent/ - 记忆化代理"
echo ""
echo "⚡ UV 缓存管理："
echo "   查看缓存: du -sh ~/.cache/uv/"
echo "   清理缓存: uv cache clean"
