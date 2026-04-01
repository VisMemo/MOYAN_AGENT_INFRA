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

CANONICAL_KEYS_ENV_FILE="${ROOT_DIR}/benchmark/suites/locomo/ablation/.env.local"
KEYS_ENV_FILE="${KEYS_ENV_FILE:-${CANONICAL_KEYS_ENV_FILE}}"
if [[ -f "${KEYS_ENV_FILE}" ]]; then
  # shellcheck disable=SC1090
  source "${KEYS_ENV_FILE}"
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
SAMPLE_IDS="${SAMPLE_IDS:-conv-26,conv-30,conv-41,conv-44,conv-50}"
RUN_LABEL="${RUN_LABEL:-gpt41mini_${QA_PROMPT_STYLE}_ablation_parallel5}"
SKIP_SMOKE="${SKIP_SMOKE:-0}"

DEFAULT_SPEC_NAMES_CSV="baseline_rerank_only,no_event_route,no_evidence_route,no_time_route,plain_semantic_rag"
SPEC_NAMES_CSV="${SPEC_NAMES_CSV:-${DEFAULT_SPEC_NAMES_CSV}}"
IFS=',' read -r -a SPEC_NAMES <<<"${SPEC_NAMES_CSV}"

KEY_VARS=(
  OPENROUTER_API_KEY_1
  OPENROUTER_API_KEY_2
  OPENROUTER_API_KEY_3
  OPENROUTER_API_KEY_4
  OPENROUTER_API_KEY_5
)

KEY_ALIAS_UPPER=(
  BENCHMARK_1
  BENCHMARK_2
  BENCHMARK_3
  BENCHMARK_4
  BENCHMARK_5
)

KEY_ALIAS_LOWER=(
  benchmark_1
  benchmark_2
  benchmark_3
  benchmark_4
  benchmark_5
)

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

log() {
  echo "[$(timestamp)] $*"
}

normalize_key_aliases() {
  local idx=""
  local canonical=""
  local alias_upper=""
  local alias_lower=""
  for idx in "${!KEY_VARS[@]}"; do
    canonical="${KEY_VARS[$idx]}"
    alias_upper="${KEY_ALIAS_UPPER[$idx]}"
    alias_lower="${KEY_ALIAS_LOWER[$idx]}"
    if [[ -n "${!canonical:-}" ]]; then
      continue
    fi
    if [[ -n "${!alias_upper:-}" ]]; then
      printf -v "${canonical}" '%s' "${!alias_upper}"
      continue
    fi
    if [[ -n "${!alias_lower:-}" ]]; then
      printf -v "${canonical}" '%s' "${!alias_lower}"
    fi
  done
}

require_keys() {
  local missing=0
  local key_var=""
  local idx=0
  if [[ "${#SPEC_NAMES[@]}" -gt "${#KEY_VARS[@]}" ]]; then
    echo "[ERROR] requested ${#SPEC_NAMES[@]} specs but only ${#KEY_VARS[@]} key slots are available" >&2
    exit 1
  fi
  for (( idx=0; idx<${#SPEC_NAMES[@]}; idx++ )); do
    key_var="${KEY_VARS[$idx]}"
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

FIRST_SAMPLE_ID="${SAMPLE_IDS%%,*}"
SUITE_DIR="${OUTPUT_DIR:-${OUTPUT_ROOT}/suite_$(date +%Y%m%d_%H%M%S)_${RUN_LABEL}}"
LOG_DIR="${OUTPUT_ROOT}/_parallel_logs_${RUN_LABEL}_$(date +%Y%m%d_%H%M%S)"
mkdir -p "${SUITE_DIR}" "${LOG_DIR}"

PIDS=()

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
  log "PHASE 0b: smoke check sample_id=${FIRST_SAMPLE_ID} limit=1"
  OPENROUTER_API_KEY="${smoke_key}" python benchmark/suites/locomo/run_e2e.py \
    --sample-id "${FIRST_SAMPLE_ID}" \
    --limit 1 \
    --base-url "${BASE_URL}" \
    --tenant "${TENANT_ID}" \
    --user-prefix "${USER_PREFIX}" \
    --skip-session-write \
    --backend tkg \
    --strategy dialog_v2_test \
    --topk "${TOPK}" \
    --concurrency 1 \
    --query-retries "${QUERY_RETRIES}" \
    --qa-retries "${QA_RETRIES}" \
    --judge \
    --qa-prompt-style "${QA_PROMPT_STYLE}" \
    --llm-mode byok \
    --byok-provider openrouter \
    --byok-model openai/gpt-4.1-mini \
    --byok-api-key "${smoke_key}" \
    --run-tag "${RUN_LABEL}_smoke_${FIRST_SAMPLE_ID}" \
    --dialog-v2-reranker-enabled \
    --dialog-v2-reranker-engine native \
    --dialog-v2-reranker-stage preselect \
    --dialog-v2-reranker-score-mode rerank_only \
    --dialog-v2-reranker-pool-size "${RERANKER_POOL_SIZE}"
  log "SMOKE CHECK PASSED"
}

launch_one() {
  local index="$1"
  local spec_name="${SPEC_NAMES[$index]}"
  local key_var="${KEY_VARS[$index]}"
  local key="${!key_var}"
  local log_file="${LOG_DIR}/${spec_name}.log"

  log "START spec=${spec_name} key_var=${key_var} concurrency=${CONCURRENCY}"
  (
    export OPENROUTER_API_KEY="${key}"
    python -m benchmark.suites.locomo.ablation.run_suite \
      --base-url "${BASE_URL}" \
      --tenant "${TENANT_ID}" \
      --user-prefix "${USER_PREFIX}" \
      --qa-prompt-style "${QA_PROMPT_STYLE}" \
      --topk "${TOPK}" \
      --concurrency "${CONCURRENCY}" \
      --query-retries "${QUERY_RETRIES}" \
      --qa-retries "${QA_RETRIES}" \
      --reranker-pool-size "${RERANKER_POOL_SIZE}" \
      --output-dir "${SUITE_DIR}" \
      --sample-ids "${SAMPLE_IDS}" \
      --spec-names "${spec_name}" \
      --skip-smoke \
      --skip-summary
  ) >"${log_file}" 2>&1 &

  local pid=$!
  PIDS+=("${pid}")
  log "LAUNCHED spec=${spec_name} pid=${pid} log=${log_file}"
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

write_summary() {
  local spec_csv
  spec_csv="$(IFS=,; echo "${SPEC_NAMES[*]}")"
  log "PHASE 3: write suite summary"
  python -m benchmark.suites.locomo.ablation.run_suite \
    --base-url "${BASE_URL}" \
    --tenant "${TENANT_ID}" \
    --user-prefix "${USER_PREFIX}" \
    --qa-prompt-style "${QA_PROMPT_STYLE}" \
    --output-dir "${SUITE_DIR}" \
    --sample-ids "${SAMPLE_IDS}" \
    --spec-names "${spec_csv}" \
    --summary-only
  log "SUMMARY WRITTEN suite_dir=${SUITE_DIR}"
}

normalize_key_aliases
require_keys

log "ROOT_DIR=${ROOT_DIR}"
log "BASE_URL=${BASE_URL}"
log "TENANT_ID=${TENANT_ID}"
log "USER_PREFIX=${USER_PREFIX}"
log "QA_PROMPT_STYLE=${QA_PROMPT_STYLE}"
log "TOPK=${TOPK}"
log "CONCURRENCY=${CONCURRENCY} QUERY_RETRIES=${QUERY_RETRIES} QA_RETRIES=${QA_RETRIES}"
log "SAMPLE_IDS=${SAMPLE_IDS}"
log "SUITE_DIR=${SUITE_DIR}"
log "LOG_DIR=${LOG_DIR}"
log "KEYS_ENV_FILE=${KEYS_ENV_FILE}"
log "QA_MODEL=openrouter/openai/gpt-4.1-mini"
log "JUDGE_MODEL=openrouter/openai/gpt-4o-mini"
log "RETRIEVAL=dialog_v2_test"
log "EXPERIMENTS=${SPEC_NAMES[*]}"

log "PHASE 0: health check"
curl --noproxy '*' -fsS "${BASE_URL}/health" >/dev/null
log "HEALTH CHECK PASSED"

log "PHASE 0a: judge config check"
check_judge_config
log "JUDGE CONFIG CHECK PASSED"

if [[ "${SKIP_SMOKE}" != "1" ]]; then
  run_smoke_check
else
  log "PHASE 0b: smoke check skipped"
fi

log "PHASE 1: launch parallel ablations"
for idx in "${!SPEC_NAMES[@]}"; do
  launch_one "${idx}"
done

log "PHASE 2: wait for all runs"
final_rc=0
if wait_all; then
  final_rc=0
else
  final_rc=$?
fi

write_summary

if [[ "${final_rc}" -ne 0 ]]; then
  log "Ablation suite completed with failures exit=${final_rc}"
  exit "${final_rc}"
fi

log "ALL ABLATION RUNS COMPLETED"
