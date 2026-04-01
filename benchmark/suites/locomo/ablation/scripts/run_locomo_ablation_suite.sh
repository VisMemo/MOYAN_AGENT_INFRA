#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -f ".venv/bin/activate" ]]; then
  echo "[ERROR] .venv not found under ${ROOT_DIR}" >&2
  exit 1
fi

DEFAULTS_FILE="${ROOT_DIR}/benchmark/suites/locomo/locomo_defaults.env"
if [[ -f "${DEFAULTS_FILE}" ]]; then
  # shellcheck disable=SC1090
  source "${DEFAULTS_FILE}"
fi

if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  echo "[ERROR] OPENROUTER_API_KEY is not set" >&2
  exit 1
fi

source .venv/bin/activate
export NO_PROXY='*'
export no_proxy='*'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY || true

BASE_URL="${BASE_URL:-http://127.0.0.1:18080}"
TENANT_ID="${TENANT_ID:-${LOCOMO_STABLE_TENANT_ID:-locomo_bench_20260316_all_3a9887}}"
USER_PREFIX="${USER_PREFIX:-${LOCOMO_STABLE_USER_PREFIX:-locomo_user}}"
QA_PROMPT_STYLE="${QA_PROMPT_STYLE:-ever_memos}"
TOPK="${TOPK:-20}"
CONCURRENCY="${CONCURRENCY:-5}"
QUERY_RETRIES="${QUERY_RETRIES:-3}"
QA_RETRIES="${QA_RETRIES:-5}"
RERANKER_POOL_SIZE="${RERANKER_POOL_SIZE:-80}"
OUTPUT_ROOT="${OUTPUT_ROOT:-benchmark/suites/locomo/ablation/outputs}"
SAMPLE_IDS="${SAMPLE_IDS:-}"

cmd=(
  python -m benchmark.suites.locomo.ablation.run_suite
  --base-url "${BASE_URL}"
  --tenant "${TENANT_ID}"
  --user-prefix "${USER_PREFIX}"
  --qa-prompt-style "${QA_PROMPT_STYLE}"
  --topk "${TOPK}"
  --concurrency "${CONCURRENCY}"
  --query-retries "${QUERY_RETRIES}"
  --qa-retries "${QA_RETRIES}"
  --reranker-pool-size "${RERANKER_POOL_SIZE}"
  --output-root "${OUTPUT_ROOT}"
)

if [[ -n "${OUTPUT_DIR:-}" ]]; then
  cmd+=(--output-dir "${OUTPUT_DIR}")
fi

if [[ -n "${SAMPLE_IDS}" ]]; then
  cmd+=(--sample-ids "${SAMPLE_IDS}")
fi

"${cmd[@]}" "$@"
