#!/bin/bash

echo "🚀 MOYAN Frontend React - 部署脚本"
echo "========================================"

# 检查是否在正确的目录
if [ ! -f "package.json" ]; then
  echo "❌ 错误：未找到 package.json，请在正确的目录运行此脚本"
  exit 1
fi

# 安装依赖
echo "📦 安装依赖..."
npm install

# 检查后端服务
echo "🔍 检查后端服务..."
if ! curl -s http://127.0.0.1:8001 > /dev/null; then
  echo "⚠️  警告：后端服务 (http://127.0.0.1:8001) 未运行"
  echo "请先启动后端服务："
  echo "  cd /path/to/moyan/backend"
  echo "  source ../demo/demo_online.env"
  echo "  python -m uvicorn demo.backend.app:app --reload --port 8001"
  echo ""
fi

# 构建项目
echo "🏗️  构建项目..."
npm run build

# 启动开发服务器
echo "🎉 启动开发服务器 (http://localhost:3000)..."
echo "========================================"
echo "✅ 前端服务将运行在 http://localhost:3000"
echo "✅ API 代理到 http://127.0.0.1:8001"
echo ""
echo "按 Ctrl+C 停止服务"
echo "========================================"

npm run dev
