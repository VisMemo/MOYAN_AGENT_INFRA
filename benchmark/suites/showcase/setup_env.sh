#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${1:-"$ROOT_DIR/.venv"}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "-> Using Python: $PYTHON_BIN"
echo "-> Creating showcase virtualenv: $VENV_DIR"

"$PYTHON_BIN" -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"

python -m pip install --upgrade pip
python -m pip install -r "$ROOT_DIR/requirements.txt"

echo ""
echo "Showcase environment is ready."
echo "Activate it with:"
echo "  source \"$VENV_DIR/bin/activate\""
echo ""
echo "Then run:"
echo "  python \"$ROOT_DIR/memory_showcase.py\" --api-token <YOUR_TOKEN>"
