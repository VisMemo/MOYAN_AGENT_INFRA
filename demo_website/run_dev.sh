#!/bin/bash
# Vite开发服务器启动脚本
# 解决EMFILE: too many open files错误

# 切换到脚本所在目录
cd "$(dirname "$0")"

# 增加当前shell的文件描述符限制
ulimit -n 65536 2>/dev/null || true

# 设置Node.js环境变量，增加文件描述符限制
export NODE_OPTIONS="--max-old-space-size=4096"

# 启动Vite开发服务器
exec npm run dev

