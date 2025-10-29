#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   demo/run_demo_online.sh [path/to/env-file]
#
# 默认会加载 demo/demo_online.env 中的配置，确保已根据本地环境
# （GLM_API_KEY、Neo4j/Qdrant 凭据等）做好修改。脚本会自动设置环境
# 变量并使用项目根目录下的 .venv 启动 uvicorn。

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_ENV_FILE="${SCRIPT_DIR}/demo_online.env"
ENV_FILE="${1:-$DEFAULT_ENV_FILE}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "环境变量文件不存在: ${ENV_FILE}"
  echo "请基于 demo/demo_online.env 创建并填写必要配置后再运行。"
  exit 1
fi

echo "加载环境变量: ${ENV_FILE}"
set -a
source "${ENV_FILE}"
set +a

UVICORN_PORT="${UVICORN_PORT:-8000}"

PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "未找到虚拟环境 Python: ${PYTHON_BIN}"
  echo "请先创建 .venv 并安装依赖。"
  exit 1
fi

echo "启动 Demo（端口: ${UVICORN_PORT}）..."
exec "${PYTHON_BIN}" -m uvicorn demo.backend.app:app --reload --port "${UVICORN_PORT}"
