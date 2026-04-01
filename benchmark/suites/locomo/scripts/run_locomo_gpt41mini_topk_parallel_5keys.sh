#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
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

source .venv/bin/activate
export NO_PROXY='*'
export no_proxy='*'
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY || true

BASE_URL="${BASE_URL:-http://127.0.0.1:18080}"
TENANT_ID="${TENANT_ID:-${LOCOMO_STABLE_TENANT_ID:-locomo_bench_20260316_all_3a9887}}"
USER_PREFIX="${USER_PREFIX:-${LOCOMO_STABLE_USER_PREFIX:-locomo_user}}"
TOPKS=(20 10 5 3 1)
CONCURRENCY_PER_RUN="${CONCURRENCY_PER_RUN:-5}"
QUERY_RETRIES="${QUERY_RETRIES:-3}"
QA_RETRIES="${QA_RETRIES:-5}"
QA_PROMPT_STYLE="${QA_PROMPT_STYLE:-ever_memos}"
RUN_TAG_PREFIX="${RUN_TAG_PREFIX:-gpt41mini_${QA_PROMPT_STYLE}_rerankonly_skipwrite_parallel5}"

KEY_VARS=(
  OPENROUTER_API_KEY_1
  OPENROUTER_API_KEY_2
  OPENROUTER_API_KEY_3
  OPENROUTER_API_KEY_4
  OPENROUTER_API_KEY_5
)

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

log() {
  echo "[$(timestamp)] $*"
}

require_keys() {
  local missing=0
  for key_var in "${KEY_VARS[@]}"; do
    if [[ -z "${!key_var:-}" ]]; then
      echo "[ERROR] ${key_var} is not set" >&2
      missing=1
    fi
  done
  if [[ "${missing}" -ne 0 ]]; then
    exit 1
  fi
}

check_judge_config() {
  python - <<'PY'
from modules.memory.application.config import get_llm_selection, load_memory_config

cfg = load_memory_config()
judge = get_llm_selection(cfg, "judge")
provider = str(judge.get("provider") or "").strip()
model = str(judge.get("model") or "").strip()
print(f"[INFO] Judge config provider={provider} model={model}")
if provider != "openrouter" or model != "openai/gpt-4o-mini":
    raise SystemExit(
        "[ERROR] Judge config drifted. Expected openrouter/openai/gpt-4o-mini."
    )
PY
}

PIDS=()
LOG_DIR=""

cleanup() {
  local pid=""
  for pid in "${PIDS[@]:-}"; do
    kill "${pid}" 2>/dev/null || true
  done
}

trap cleanup INT TERM

run_smoke_check() {
  local smoke_key_var="${KEY_VARS[0]}"
  local smoke_key="${!smoke_key_var}"
  log "PHASE 0b: smoke check (conv-26, limit=1, topk=20)"
  OPENROUTER_API_KEY="${smoke_key}" python benchmark/suites/locomo/run_e2e.py \
    --sample-id conv-26 \
    --limit 1 \
    --base-url "${BASE_URL}" \
    --tenant "${TENANT_ID}" \
    --user-prefix "${USER_PREFIX}" \
    --skip-session-write \
    --backend tkg \
    --topk 20 \
    --concurrency 1 \
    --query-retries "${QUERY_RETRIES}" \
    --qa-retries "${QA_RETRIES}" \
    --judge \
    --qa-prompt-style "${QA_PROMPT_STYLE}" \
    --llm-mode byok \
    --byok-provider openrouter \
    --byok-model openai/gpt-4.1-mini \
    --byok-api-key "${smoke_key}" \
    --dialog-v2-reranker-enabled \
    --dialog-v2-reranker-engine native \
    --dialog-v2-reranker-stage preselect \
    --dialog-v2-reranker-score-mode rerank_only \
    --dialog-v2-reranker-pool-size 80 \
    --run-tag "${RUN_TAG_PREFIX}_smoke_conv26_limit1"
  log "SMOKE CHECK PASSED"
}

launch_one() {
  local index="$1"
  local topk="$2"
  local key_var="${KEY_VARS[$index]}"
  local key="${!key_var}"
  local run_tag="${RUN_TAG_PREFIX}_topk${topk}"
  local log_file="${LOG_DIR}/${run_tag}.log"

  log "START topk=${topk} run_tag=${run_tag} concurrency=${CONCURRENCY_PER_RUN} key_var=${key_var}"
  (
    export OPENROUTER_API_KEY="${key}"
    python benchmark/suites/locomo/run_e2e.py \
      --sample-id 0 \
      --base-url "${BASE_URL}" \
      --tenant "${TENANT_ID}" \
      --user-prefix "${USER_PREFIX}" \
      --skip-session-write \
      --backend tkg \
      --topk "${topk}" \
      --concurrency "${CONCURRENCY_PER_RUN}" \
      --query-retries "${QUERY_RETRIES}" \
      --qa-retries "${QA_RETRIES}" \
      --judge \
      --qa-prompt-style "${QA_PROMPT_STYLE}" \
      --llm-mode byok \
      --byok-provider openrouter \
      --byok-model openai/gpt-4.1-mini \
      --byok-api-key "${key}" \
      --dialog-v2-reranker-enabled \
      --dialog-v2-reranker-engine native \
      --dialog-v2-reranker-stage preselect \
      --dialog-v2-reranker-score-mode rerank_only \
      --dialog-v2-reranker-pool-size 80 \
      --run-tag "${run_tag}"
  ) >"${log_file}" 2>&1 &

  local pid=$!
  PIDS+=("${pid}")
  log "LAUNCHED topk=${topk} pid=${pid} log=${log_file}"
}

wait_all() {
  local pid=""
  local rc=0
  local final_rc=0
  for pid in "${PIDS[@]}"; do
    if wait "${pid}"; then
      log "PID ${pid} completed successfully"
    else
      rc=$?
      log "PID ${pid} failed with exit=${rc}"
      final_rc="${rc}"
    fi
  done
  return "${final_rc}"
}

mkdir -p benchmark/suites/locomo/outputs
LOG_DIR="benchmark/suites/locomo/outputs/_parallel_logs_${RUN_TAG_PREFIX}_$(date +%Y%m%d_%H%M%S)"
mkdir -p "${LOG_DIR}"

require_keys

log "ROOT_DIR=${ROOT_DIR}"
log "BASE_URL=${BASE_URL}"
log "TENANT_ID=${TENANT_ID}"
log "USER_PREFIX=${USER_PREFIX}"
log "TOPKS=${TOPKS[*]}"
log "CONCURRENCY_PER_RUN=${CONCURRENCY_PER_RUN} QUERY_RETRIES=${QUERY_RETRIES} QA_RETRIES=${QA_RETRIES}"
log "QA_MODEL=openrouter/openai/gpt-4.1-mini (BYOK override)"
log "JUDGE_MODEL=openrouter/openai/gpt-4o-mini (config, per-process key via OPENROUTER_API_KEY)"
log "QA_PROMPT=${QA_PROMPT_STYLE}"
log "RETRIEVAL=OmniMemory + rerank_only"
log "LOG_DIR=${LOG_DIR}"

log "PHASE 0: health check"
curl --noproxy '*' -fsS "${BASE_URL}/health" >/dev/null
log "HEALTH CHECK PASSED"

log "PHASE 0a: judge config check"
check_judge_config
log "JUDGE CONFIG CHECK PASSED"

run_smoke_check

log "PHASE 1: launch parallel runs"
for idx in "${!TOPKS[@]}"; do
  launch_one "${idx}" "${TOPKS[$idx]}"
done

log "PHASE 2: wait for all runs"
wait_all
log "ALL RUNS COMPLETED"
