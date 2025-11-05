#!/usr/bin/env bash
set -euo pipefail

# MOYAN Demo 双端口开发模式启动脚本
# 同时启动前端(3000) 和 后端(8001) 服务

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_ENV_FILE="${SCRIPT_DIR}/demo_online.env"
ENV_FILE="${1:-$DEFAULT_ENV_FILE}"

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

log_header() {
    echo -e "\n${CYAN}========================================${NC}"
    echo -e "${CYAN}$1${NC}"
    echo -e "${CYAN}========================================${NC}\n"
}

# 检查环境变量文件
if [[ ! -f "${ENV_FILE}" ]]; then
    log_error "环境变量文件不存在: ${ENV_FILE}"
    echo "请基于 demo/demo_online.env 创建并填写必要配置后再运行。"
    exit 1
fi

log_header "🚀 MOYAN Demo 双端口开发模式启动"

log_info "加载环境变量: ${ENV_FILE}"
set -a
source "${ENV_FILE}"
set +a

# 端口配置
UVICORN_PORT="${UVICORN_PORT:-8001}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"

log_info "端口配置: 前端=${FRONTEND_PORT}, 后端=${UVICORN_PORT}"

# 检查并清理端口
log_info "检查端口占用情况..."
if lsof -i :${FRONTEND_PORT} > /dev/null 2>&1; then
    log_warn "端口 ${FRONTEND_PORT} 已被占用，清理中..."
    lsof -ti:${FRONTEND_PORT} | xargs kill -9 2>/dev/null || true
    sleep 2
fi

if lsof -i :${UVICORN_PORT} > /dev/null 2>&1; then
    log_warn "端口 ${UVICORN_PORT} 已被占用，清理中..."
    lsof -ti:${UVICORN_PORT} | xargs kill -9 2>/dev/null || true
    sleep 2
fi

# 检查 Python 环境
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "${PYTHON_BIN}" ]]; then
    log_error "未找到虚拟环境 Python: ${PYTHON_BIN}"
    echo "请先创建 .venv 并安装依赖。"
    exit 1
fi

# 检查前端依赖
log_header "📦 检查前端依赖"
FRONTEND_DIR="${SCRIPT_DIR}/frontend"
if [[ ! -d "${FRONTEND_DIR}/node_modules" ]]; then
    log_warn "前端依赖未安装，正在安装..."
    cd "${FRONTEND_DIR}"
    npm install
    log_success "前端依赖安装完成"
else
    log_success "前端依赖已安装"
fi

# 创建日志目录
LOG_DIR="${SCRIPT_DIR}/logs"
mkdir -p "${LOG_DIR}"

# 启动后端
log_header "🐍 启动后端服务"
log_info "后端端口: ${UVICORN_PORT}"
log_info "后端日志: ${LOG_DIR}/backend.log"
cd "${ROOT_DIR}"
export PYTHONPATH="${ROOT_DIR}:${PYTHONPATH:-}"
"${PYTHON_BIN}" -m uvicorn demo.backend.app:app --reload --port "${UVICORN_PORT}" > "${LOG_DIR}/backend.log" 2>&1 &
BACKEND_PID=$!
log_success "后端服务已启动 (PID: ${BACKEND_PID})"

# 等待后端启动
log_info "等待后端服务启动..."
sleep 5

# 验证后端
if curl -s -f http://127.0.0.1:${UVICORN_PORT}/api/health > /dev/null 2>&1; then
    log_success "后端服务运行正常"
else
    log_error "后端服务启动失败，请查看日志: ${LOG_DIR}/backend.log"
    kill ${BACKEND_PID} 2>/dev/null || true
    exit 1
fi

# 启动前端
log_header "⚛️  启动前端服务"
log_info "前端端口: ${FRONTEND_PORT}"
log_info "前端日志: ${LOG_DIR}/frontend.log"
cd "${FRONTEND_DIR}"
npm run dev > "${LOG_DIR}/frontend.log" 2>&1 &
FRONTEND_PID=$!
log_success "前端服务已启动 (PID: ${FRONTEND_PID})"

# 等待前端启动
log_info "等待前端服务启动..."
sleep 5

# 验证前端
if curl -s -f http://127.0.0.1:${FRONTEND_PORT} > /dev/null 2>&1; then
    log_success "前端服务运行正常"
else
    log_error "前端服务启动失败，请查看日志: ${LOG_DIR}/frontend.log"
    kill ${BACKEND_PID} ${FRONTEND_PID} 2>/dev/null || true
    exit 1
fi

# 打印服务信息
log_header "🎉 MOYAN Demo 启动成功！"

echo -e "${GREEN}✅ 前端服务:${NC} http://127.0.0.1:${FRONTEND_PORT}"
echo -e "${GREEN}✅ 后端服务:${NC} http://127.0.0.1:${UVICORN_PORT}"
echo -e "${GREEN}✅ API 代理:${NC} 前端自动代理到后端 (/api/*)"
echo ""
echo -e "${BLUE}📝 日志文件:${NC}"
echo "   前端: ${LOG_DIR}/frontend.log"
echo "   后端: ${LOG_DIR}/backend.log"
echo ""
echo -e "${YELLOW}💡 使用说明:${NC}"
echo "   - 前端: Vite 开发服务器，支持热更新"
echo "   - 后端: Uvicorn 开发服务器，支持热重载"
echo "   - 代理: 前端自动将 /api 请求代理到后端"
echo "   - 停止: 按 Ctrl+C 或关闭此终端"
echo ""
echo -e "${CYAN}========================================${NC}"
echo -e "${CYAN}按 Ctrl+C 停止所有服务${NC}"
echo -e "${CYAN}========================================${NC}\n"

# 保存 PID 到文件，方便手动停止
echo "${BACKEND_PID}" > "${LOG_DIR}/backend.pid"
echo "${FRONTEND_PID}" > "${LOG_DIR}/frontend.pid"

# 等待用户中断
trap '
    log_warn "正在停止服务..."
    kill ${BACKEND_PID} ${FRONTEND_PID} 2>/dev/null || true
    rm -f "${LOG_DIR}"/*.pid
    log_success "所有服务已停止"
    exit 0
' INT

# 保持脚本运行
while true; do
    # 检查进程是否还在运行
    if ! kill -0 ${BACKEND_PID} 2>/dev/null; then
        log_error "后端服务意外停止"
        kill ${FRONTEND_PID} 2>/dev/null || true
        exit 1
    fi

    if ! kill -0 ${FRONTEND_PID} 2>/dev/null; then
        log_error "前端服务意外停止"
        kill ${BACKEND_PID} 2>/dev/null || true
        exit 1
    fi

    sleep 5
done
