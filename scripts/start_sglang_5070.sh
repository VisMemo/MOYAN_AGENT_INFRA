#!/bin/bash
# Start SGLang server for NVIDIA RTX 50 Series (Blackwell architecture)
# 
# This script configures the environment for RTX 5070/5080/5090 which requires:
# - CUDA 12.8 runtime libraries
# - PyTorch Nightly (2.7.0+cu128 or later)
# - SGLang 0.5.5+ (stable) or Nightly
# - Triton attention backend (to avoid FlashInfer JIT issues with old nvcc)
#
# Environment Variables (override defaults):
#   SGLANG_MODEL      - Model path (default: Qwen/Qwen3-VL-2B-Instruct)
#   SGLANG_HOST       - Server host (default: 0.0.0.0)
#   SGLANG_PORT       - Server port (default: 30000)
#   SGLANG_MEM_FRAC   - GPU memory fraction (default: 0.70)
#   SGLANG_BACKEND    - Attention backend: triton or flashinfer (default: triton)
#
# Usage:
#   ./scripts/start_sglang_5070.sh [OPTIONS]
#
# Examples:
#   # Default (Qwen3-VL-2B with triton backend)
#   ./scripts/start_sglang_5070.sh --use-mirror-non-fp8
#
#   # Custom model
#   SGLANG_MODEL="Qwen/Qwen2.5-7B-Instruct" ./scripts/start_sglang_5070.sh --use-mirror
#
#   # Different port
#   SGLANG_PORT=8080 ./scripts/start_sglang_5070.sh --use-mirror-non-fp8

# Ensure script is run with bash (not sh)
if [ -z "$BASH_VERSION" ]; then
    echo "❌ This script requires bash. Please run with: ./scripts/start_sglang_5070.sh"
    echo "   Or: bash ./scripts/start_sglang_5070.sh"
    exit 1
fi

set -e

# --- Configuration (can be overridden via environment variables) ---
MODEL_PATH="${SGLANG_MODEL:-Qwen/Qwen3-VL-2B-Instruct-FP8}"
MODEL_PATH_NON_FP8="${SGLANG_MODEL:-Qwen/Qwen3-VL-2B-Instruct}"  # Non-FP8 version
HOST="${SGLANG_HOST:-0.0.0.0}"
PORT="${SGLANG_PORT:-30000}"
MEM_FRACTION="${SGLANG_MEM_FRAC:-0.70}"
ATTENTION_BACKEND="${SGLANG_BACKEND:-triton}"  # triton (recommended) or flashinfer
USE_MIRROR=false  # Set to true to use ModelScope mirror (recommended for China)
USE_NON_FP8=false  # Set to true to use non-FP8 model (if nvcc < 12.3)

# --- Environment Setup ---
# Get script directory (works with bash)
if [ -n "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
else
    # Fallback for edge cases
    SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
fi
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${PROJECT_ROOT}/.venv"
PYTHON="${VENV_DIR}/bin/python"

# Verify PROJECT_ROOT is correct
if [ ! -d "${PROJECT_ROOT}/modules" ] && [ ! -d "${PROJECT_ROOT}/.venv" ]; then
    echo "⚠️  Warning: PROJECT_ROOT may be incorrect: ${PROJECT_ROOT}"
    echo "   Current directory: $(pwd)"
fi

# --- CUDA Environment Setup ---
# For FP8 quantization, SGLang needs nvcc (CUDA compiler) for JIT compilation
# Find system CUDA installation (contains nvcc)
detect_cuda_home() {
    # Try common CUDA installation paths (prioritize newer versions)
    for cuda_path in /usr/local/cuda-12* /usr/local/cuda /usr/local/cuda-11* /usr/lib/nvidia-cuda-toolkit; do
        if [ -d "$cuda_path" ] && [ -f "$cuda_path/bin/nvcc" ] 2>/dev/null; then
            echo "$cuda_path"
            return 0
        fi
    done
    
    # Fallback: if nvcc is in PATH, try to find its parent
    if command -v nvcc &> /dev/null; then
        nvcc_path=$(command -v nvcc)
        # Get parent directory of bin/nvcc
        cuda_parent=$(dirname "$(dirname "$nvcc_path")")
        if [ -d "$cuda_parent" ]; then
            echo "$cuda_parent"
            return 0
        fi
    fi
    
    # Last resort: use /usr if nvcc exists there
    if [ -f /usr/bin/nvcc ]; then
        echo "/usr"
        return 0
    fi
    
    echo ""
    return 1
}

SYSTEM_CUDA_HOME=$(detect_cuda_home)
VENV_CUDA_RUNTIME="${VENV_DIR}/lib/python3.11/site-packages/nvidia/cuda_runtime"

# sgl-kernel JIT compiler needs CUDA_HOME/bin/nvcc to exist
# But sgl_kernel also needs CUDA_HOME/lib or CUDA_HOME/lib64 with CUDA 12 libraries
# Solution: Create a temporary CUDA directory structure in user space
TEMP_CUDA_DIR="${PROJECT_ROOT}/.temp_cuda_env"
cleanup_temp_cuda() {
    [ -d "$TEMP_CUDA_DIR" ] && rm -rf "$TEMP_CUDA_DIR" 2>/dev/null || true
}
trap cleanup_temp_cuda EXIT

if [ -n "$SYSTEM_CUDA_HOME" ] && [ -f "${SYSTEM_CUDA_HOME}/bin/nvcc" ]; then
    # Check if system CUDA has lib/lib64 directory
    if [ -d "${SYSTEM_CUDA_HOME}/lib" ] || [ -d "${SYSTEM_CUDA_HOME}/lib64" ]; then
        # System CUDA has lib directory, use it directly
        export CUDA_HOME="$SYSTEM_CUDA_HOME"
        export PATH="${CUDA_HOME}/bin:${PATH}"
        echo "🔧 CUDA_HOME set to: ${CUDA_HOME} (system CUDA with nvcc and lib)"
    elif [ -d "$VENV_CUDA_RUNTIME/lib" ] && [ -f "$VENV_CUDA_RUNTIME/lib/libcudart.so.12" ]; then
        # System CUDA has nvcc but no lib, create temp structure with symlinks
        mkdir -p "${TEMP_CUDA_DIR}/bin"
        ln -sf "${SYSTEM_CUDA_HOME}/bin/nvcc" "${TEMP_CUDA_DIR}/bin/nvcc" 2>/dev/null || true
        # Create lib64 as symlink to venv lib directory
        ln -sf "$VENV_CUDA_RUNTIME/lib" "${TEMP_CUDA_DIR}/lib64" 2>/dev/null || true
        
        export CUDA_HOME="$TEMP_CUDA_DIR"
        export PATH="${CUDA_HOME}/bin:${SYSTEM_CUDA_HOME}/bin:${PATH}"
        echo "🔧 CUDA_HOME set to: ${CUDA_HOME} (temp structure: nvcc from system, lib64 → venv CUDA 12 libs)"
    else
        # System CUDA has nvcc but no lib, and venv has no CUDA libs
        export CUDA_HOME="$SYSTEM_CUDA_HOME"
        export PATH="${CUDA_HOME}/bin:${PATH}"
        echo "🔧 CUDA_HOME set to: ${CUDA_HOME} (system CUDA with nvcc)"
        echo "   ⚠️  Warning: No lib/lib64 directory found. sgl_kernel may fail."
    fi
elif [ -d "$VENV_CUDA_RUNTIME/lib" ] && [ -f "$VENV_CUDA_RUNTIME/lib/libcudart.so.12" ]; then
    # No system CUDA, but venv has CUDA libs
    # Try to find nvcc in PATH
    if command -v nvcc &> /dev/null; then
        NVCC_PATH=$(command -v nvcc)
        # Create temp structure
        mkdir -p "${TEMP_CUDA_DIR}/bin"
        ln -sf "$NVCC_PATH" "${TEMP_CUDA_DIR}/bin/nvcc" 2>/dev/null || true
        # Create lib64 as symlink to venv lib directory
        ln -sf "$VENV_CUDA_RUNTIME/lib" "${TEMP_CUDA_DIR}/lib64" 2>/dev/null || true
        
        export CUDA_HOME="$TEMP_CUDA_DIR"
        export PATH="${CUDA_HOME}/bin:${PATH}"
        echo "🔧 CUDA_HOME set to: ${CUDA_HOME} (temp structure: nvcc from PATH, lib64 → venv CUDA 12 libs)"
    else
        export CUDA_HOME="$VENV_CUDA_RUNTIME"
        echo "🔧 CUDA_HOME set to: ${CUDA_HOME} (venv CUDA runtime)"
        echo "   ⚠️  Warning: nvcc not found. FP8 JIT compilation may fail."
    fi
else
    echo "⚠️  Warning: Could not find suitable CUDA installation"
    echo "   FP8 quantization will likely fail."
    if [ -n "$SYSTEM_CUDA_HOME" ]; then
        export CUDA_HOME="$SYSTEM_CUDA_HOME"
    else
        export CUDA_HOME="${VENV_CUDA_RUNTIME}"
    fi
fi

# LD_LIBRARY_PATH: prioritize venv CUDA runtime, then system CUDA
VENV_CUDA_LIB="${VENV_DIR}/lib/python3.11/site-packages/nvidia/cuda_runtime/lib"
if [ -d "$VENV_CUDA_LIB" ]; then
    export LD_LIBRARY_PATH="${VENV_CUDA_LIB}:${LD_LIBRARY_PATH}"
fi
if [ -n "$SYSTEM_CUDA_HOME" ]; then
    if [ -d "${SYSTEM_CUDA_HOME}/lib64" ]; then
        export LD_LIBRARY_PATH="${SYSTEM_CUDA_HOME}/lib64:${LD_LIBRARY_PATH}"
    elif [ -d "${SYSTEM_CUDA_HOME}/lib" ]; then
        export LD_LIBRARY_PATH="${SYSTEM_CUDA_HOME}/lib:${LD_LIBRARY_PATH}"
    fi
    # Also add system lib paths
    if [ -d "/usr/lib/x86_64-linux-gnu" ]; then
        export LD_LIBRARY_PATH="/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH}"
    fi
fi

# Disable CUDA graph for Blackwell (may have compatibility issues on new arch)
export SGLANG_DISABLE_CUDA_GRAPH=1

# --- Proxy Handling for China Users ---
# httpx (used by huggingface_hub) doesn't support SOCKS proxy
# Convert SOCKS proxy to HTTP or use ModelScope mirror
handle_proxy() {
    # Use ModelScope mirror if requested
    if [ "$USE_MIRROR" = true ]; then
        export HF_ENDPOINT=https://hf-mirror.com
        echo "🌏 Using ModelScope mirror: $HF_ENDPOINT (recommended for China users)"
        # Disable proxy when using mirror
        unset ALL_PROXY all_proxy HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
        return
    fi
    
    # Check for SOCKS proxy in environment
    if [ -n "$ALL_PROXY" ] && [[ "$ALL_PROXY" == socks* ]]; then
        echo "⚠️  Detected SOCKS proxy: $ALL_PROXY"
        echo "   httpx doesn't support SOCKS proxy scheme."
        echo ""
        echo "💡 Solutions:"
        echo "   1. Use ModelScope mirror: ./scripts/start_sglang_5070.sh --use-mirror"
        echo "   2. Convert SOCKS to HTTP proxy (if your VPN supports it)"
        echo "   3. Disable proxy: unset ALL_PROXY all_proxy"
        echo ""
        echo "🔧 Temporarily disabling SOCKS proxy for Hugging Face downloads..."
        unset ALL_PROXY
        unset all_proxy
    fi
    
    # Check HTTP_PROXY/HTTPS_PROXY (these work fine with httpx)
    if [ -n "$HTTP_PROXY" ] || [ -n "$HTTPS_PROXY" ]; then
        echo "✅ Using HTTP proxy: ${HTTP_PROXY:-$HTTPS_PROXY}"
    fi
}
handle_proxy

# --- Helper Functions ---
print_header() {
    echo ""
    echo "============================================================"
    echo "  $1"
    echo "============================================================"
}

check_gpu() {
    echo "🔍 Checking GPU..."
    # Try multiple common paths for nvidia-smi
    NVIDIA_SMI=""
    for path in /usr/bin/nvidia-smi /usr/local/bin/nvidia-smi $(command -v nvidia-smi 2>/dev/null); do
        if [ -x "$path" ] 2>/dev/null; then
            NVIDIA_SMI="$path"
            break
        fi
    done
    
    if [ -z "$NVIDIA_SMI" ]; then
        echo "❌ nvidia-smi not found. Please install NVIDIA drivers."
        exit 1
    fi
    
    "$NVIDIA_SMI" --query-gpu=name,driver_version,compute_cap --format=csv,noheader
    echo ""
}

install_nightly_stack() {
    print_header "Installing Nightly Stack for RTX 50 Series (Blackwell)"
    
    cd "$PROJECT_ROOT"
    source "${VENV_DIR}/bin/activate"
    
    echo "📦 Step 1: Installing PyTorch Nightly with CUDA 12.8..."
    uv pip install --upgrade \
        torch torchvision torchaudio \
        --index-url https://download.pytorch.org/whl/nightly/cu128
    
    echo ""
    echo "📦 Step 2: Installing SGLang Nightly..."
    # Install sglang with prerelease flag for nightly
    uv pip install "sglang[all]" --prerelease=allow --upgrade
    
    echo ""
    echo "📦 Step 3: Installing/Upgrading FlashInfer (for sm_100 Blackwell)..."
    # FlashInfer nightly with CUDA 12.8 support
    uv pip install flashinfer-python --upgrade --force-reinstall --no-deps
    
    echo ""
    echo "📦 Step 4: Installing additional VLM dependencies..."
    uv pip install transformers accelerate sentencepiece protobuf --upgrade
    
    echo ""
    echo "✅ Nightly stack installation complete!"
    echo ""
    echo "🔍 Verifying installation..."
    "$PYTHON" -c "
import torch
print(f'PyTorch: {torch.__version__}')
print(f'CUDA available: {torch.cuda.is_available()}')
if torch.cuda.is_available():
    print(f'CUDA version: {torch.version.cuda}')
    print(f'GPU: {torch.cuda.get_device_name(0)}')
    print(f'Compute capability: {torch.cuda.get_device_capability(0)}')
"
    echo ""
    "$PYTHON" -c "import sglang; print(f'SGLang version: {sglang.__version__}')" 2>/dev/null || echo "SGLang installed (version check may not work for nightly)"
}

check_nvcc_version() {
    # Check if nvcc is available and version >= 12.3 (required for FP8)
    if ! command -v nvcc &> /dev/null; then
        echo "⚠️  nvcc not found in PATH"
        return 1
    fi
    
    NVCC_VERSION=$(nvcc --version 2>/dev/null | grep "release" | sed -n 's/.*release \([0-9]\+\.[0-9]\+\).*/\1/p')
    if [ -z "$NVCC_VERSION" ]; then
        echo "⚠️  Could not determine nvcc version"
        return 1
    fi
    
    MAJOR=$(echo "$NVCC_VERSION" | cut -d. -f1)
    MINOR=$(echo "$NVCC_VERSION" | cut -d. -f2)
    
    # Check if version >= 12.3
    if [ "$MAJOR" -gt 12 ] || ([ "$MAJOR" -eq 12 ] && [ "$MINOR" -ge 3 ]); then
        echo "✅ nvcc version ${NVCC_VERSION} (>= 12.3, supports FP8)"
        return 0
    else
        echo "⚠️  nvcc version ${NVCC_VERSION} (< 12.3, FP8 not supported)"
        return 1
    fi
}

start_server() {
    print_header "Starting SGLang Server"
    
    # Determine which model to use
    FINAL_MODEL_PATH="$MODEL_PATH"
    if [ "$USE_NON_FP8" = true ]; then
        FINAL_MODEL_PATH="$MODEL_PATH_NON_FP8"
        echo "📦 Using non-FP8 model (--use-non-fp8 specified)"
    elif [[ "$MODEL_PATH" == *"FP8"* ]]; then
        # Check nvcc version for FP8 models
        if ! check_nvcc_version; then
            echo ""
            echo "❌ FP8 quantization requires CUDA 12.3+ (nvcc >= 12.3)"
            echo "   Current nvcc version is too old."
            echo ""
            echo "💡 Solutions:"
            echo "   1. Use non-FP8 model: ./scripts/start_sglang_5070.sh --use-non-fp8 --use-mirror"
            echo "   2. Install CUDA 12.3+ toolkit (system-level installation required)"
            echo ""
            exit 1
        fi
    fi
    
    echo "🚀 Configuration:"
    echo "   Model:      ${FINAL_MODEL_PATH}"
    echo "   Host:       ${HOST}"
    echo "   Port:       ${PORT}"
    echo "   Memory:     ${MEM_FRACTION} (static fraction)"
    echo "   Backend:    ${ATTENTION_BACKEND}"
    echo "   CUDA_HOME:  ${CUDA_HOME}"
    echo ""
    
    check_gpu
    
    cd "$PROJECT_ROOT"
    source "${VENV_DIR}/bin/activate"
    
    # Use uv run --no-sync to preserve nightly packages
    # For Blackwell GPUs (RTX 50 series), use triton backend to avoid FlashInfer JIT compilation
    # which requires CUDA 12.8+ nvcc (compute_120a support)
    echo "🔥 Launching server..."
    if [ "$ATTENTION_BACKEND" = "triton" ]; then
        echo "   Using triton backend (avoids FlashInfer JIT issues with Blackwell/sm_120a)"
        uv run --no-sync python -m sglang.launch_server \
            --model-path "${FINAL_MODEL_PATH}" \
            --host "${HOST}" \
            --port "${PORT}" \
            --trust-remote-code \
            --disable-cuda-graph \
            --mem-fraction-static "${MEM_FRACTION}" \
            --attention-backend triton \
            --sampling-backend pytorch
    else
        echo "   Using flashinfer backend (requires CUDA 12.8+ nvcc for JIT compilation)"
        uv run --no-sync python -m sglang.launch_server \
            --model-path "${FINAL_MODEL_PATH}" \
            --host "${HOST}" \
            --port "${PORT}" \
            --trust-remote-code \
            --disable-cuda-graph \
            --mem-fraction-static "${MEM_FRACTION}"
    fi
}

# --- Main ---
case "${1:-}" in
    --install)
        check_gpu
        install_nightly_stack
        echo ""
        echo "🎉 Installation complete! Run without --install to start the server:"
        echo "   ./scripts/start_sglang_5070.sh"
        echo "   Or with ModelScope mirror (for China users):"
        echo "   ./scripts/start_sglang_5070.sh --use-mirror"
        ;;
    --use-mirror)
        USE_MIRROR=true
        handle_proxy  # Re-run with mirror enabled
        start_server
        ;;
    --use-non-fp8)
        USE_NON_FP8=true
        start_server
        ;;
    --use-mirror-non-fp8|--use-non-fp8-mirror)
        USE_MIRROR=true
        USE_NON_FP8=true
        handle_proxy  # Re-run with mirror enabled
        start_server
        ;;
    --help|-h)
        echo "Usage: $0 [OPTIONS]"
        echo ""
        echo "Options:"
        echo "  --install            Install nightly PyTorch + SGLang stack for RTX 50 series"
        echo "  --use-mirror         Use ModelScope mirror (recommended for China users)"
        echo "  --use-non-fp8        Use non-FP8 model (if nvcc < 12.3)"
        echo "  --use-mirror-non-fp8 Use ModelScope mirror + non-FP8 model (RECOMMENDED)"
        echo "  --help               Show this help message"
        echo ""
        echo "Environment Variables:"
        echo "  SGLANG_MODEL         Model path (default: Qwen/Qwen3-VL-2B-Instruct)"
        echo "  SGLANG_HOST          Server host (default: 0.0.0.0)"
        echo "  SGLANG_PORT          Server port (default: 30000)"
        echo "  SGLANG_MEM_FRAC      GPU memory fraction (default: 0.70)"
        echo "  SGLANG_BACKEND       Attention backend: triton or flashinfer (default: triton)"
        echo ""
        echo "Current Configuration:"
        echo "  Model:    ${MODEL_PATH_NON_FP8}"
        echo "  Host:     ${HOST}"
        echo "  Port:     ${PORT}"
        echo "  Memory:   ${MEM_FRACTION}"
        echo "  Backend:  ${ATTENTION_BACKEND}"
        echo ""
        echo "Examples:"
        echo "  # Quick start (RECOMMENDED for most users):"
        echo "  $0 --use-mirror-non-fp8"
        echo ""
        echo "  # Custom model:"
        echo "  SGLANG_MODEL=\"Qwen/Qwen2.5-7B-Instruct\" $0 --use-mirror-non-fp8"
        echo ""
        echo "  # Different port:"
        echo "  SGLANG_PORT=8080 $0 --use-mirror-non-fp8"
        echo ""
        echo "  # Use flashinfer backend (requires CUDA 12.8+ nvcc):"
        echo "  SGLANG_BACKEND=flashinfer $0 --use-mirror-non-fp8"
        echo ""
        echo "Notes:"
        echo "  - RTX 5070/5080/5090 (Blackwell) use sm_120a architecture"
        echo "  - Default triton backend avoids FlashInfer JIT compilation issues"
        echo "  - FP8 models require nvcc >= 12.3. Check: nvcc --version"
        ;;
    *)
        start_server
        ;;
esac
