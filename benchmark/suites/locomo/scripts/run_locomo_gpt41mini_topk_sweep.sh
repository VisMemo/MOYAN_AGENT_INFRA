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
DEFAULT_TOPKS="20 1 3 5 10"
TOPKS_STR="$(printf '%s' "${TOPKS:-${DEFAULT_TOPKS}}" | tr ',' ' ')"
read -r -a TOPK_VALUES <<< "${TOPKS_STR}"
CONCURRENCY="${CONCURRENCY:-5}"
QUERY_RETRIES="${QUERY_RETRIES:-3}"
QA_RETRIES="${QA_RETRIES:-5}"
QA_PROMPT_STYLE="${QA_PROMPT_STYLE:-ever_memos}"

RUN_TAG_PREFIX="${RUN_TAG_PREFIX:-gpt41mini_${QA_PROMPT_STYLE}_rerankonly_skipwrite}"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

log() {
  echo "[$(timestamp)] $*"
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

run_one() {
  local topk="$1"
  local run_tag="${RUN_TAG_PREFIX}_topk${topk}"

  log "START topk=${topk} run_tag=${run_tag}"
  python benchmark/suites/locomo/run_e2e.py \
    --sample-id 0 \
    --base-url "${BASE_URL}" \
    --tenant "${TENANT_ID}" \
    --user-prefix "${USER_PREFIX}" \
    --skip-session-write \
    --backend tkg \
    --topk "${topk}" \
    --concurrency "${CONCURRENCY}" \
    --query-retries "${QUERY_RETRIES}" \
    --qa-retries "${QA_RETRIES}" \
    --judge \
    --qa-prompt-style "${QA_PROMPT_STYLE}" \
    --llm-mode byok \
    --byok-provider openrouter \
    --byok-model openai/gpt-4.1-mini \
    --byok-api-key "${OPENROUTER_API_KEY}" \
    --dialog-v2-reranker-enabled \
    --dialog-v2-reranker-engine native \
    --dialog-v2-reranker-stage preselect \
    --dialog-v2-reranker-score-mode rerank_only \
    --dialog-v2-reranker-pool-size 80 \
    --run-tag "${run_tag}"
  log "DONE topk=${topk} run_tag=${run_tag}"
}

log "ROOT_DIR=${ROOT_DIR}"
log "BASE_URL=${BASE_URL}"
log "TENANT_ID=${TENANT_ID}"
log "USER_PREFIX=${USER_PREFIX}"
log "TOPKS=${TOPK_VALUES[*]}"
log "CONCURRENCY=${CONCURRENCY} QUERY_RETRIES=${QUERY_RETRIES} QA_RETRIES=${QA_RETRIES}"
log "QA_MODEL=openrouter/openai/gpt-4.1-mini (BYOK override)"
log "JUDGE_MODEL=openrouter/openai/gpt-4o-mini (config, preflight enforced)"
log "QA_PROMPT=${QA_PROMPT_STYLE}"
log "RETRIEVAL=OmniMemory + rerank_only"

log "PHASE 0: health check"
curl --noproxy '*' -fsS "${BASE_URL}/health" >/dev/null
log "HEALTH CHECK PASSED"

log "PHASE 0a: judge config check"
check_judge_config
log "JUDGE CONFIG CHECK PASSED"

log "PHASE 0b: smoke check (conv-26, limit=1, topk=20)"
python benchmark/suites/locomo/run_e2e.py \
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
  --byok-api-key "${OPENROUTER_API_KEY}" \
  --dialog-v2-reranker-enabled \
  --dialog-v2-reranker-engine native \
  --dialog-v2-reranker-stage preselect \
  --dialog-v2-reranker-score-mode rerank_only \
  --dialog-v2-reranker-pool-size 80 \
  --run-tag "${RUN_TAG_PREFIX}_smoke_conv26_limit1"
log "SMOKE CHECK PASSED"

log "PHASE 1: anchor run topk=20"
run_one 20

log "PHASE 2: sweep remaining topk values"
for topk in "${TOPK_VALUES[@]}"; do
  if [[ "${topk}" == "20" ]]; then
    continue
  fi
  run_one "${topk}"
done

log "ALL RUNS COMPLETED"
log "Check benchmark/suites/locomo/outputs for run directories with prefix ${RUN_TAG_PREFIX}_*"
