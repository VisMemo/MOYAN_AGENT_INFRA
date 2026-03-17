#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -f ".venv/bin/activate" ]]; then
  echo "[ERROR] .venv not found under ${ROOT_DIR}" >&2
  exit 1
fi

echo "[INFO] ROOT_DIR=${ROOT_DIR}"
echo "[INFO] Activating .venv"
source .venv/bin/activate

echo "[INFO] Starting local Memory service"
echo "[INFO] base_url=http://127.0.0.1:18080"
echo "[INFO] Press Ctrl+C to stop"

exec python -m uvicorn modules.memory.api.server:app --host 127.0.0.1 --port 18080
