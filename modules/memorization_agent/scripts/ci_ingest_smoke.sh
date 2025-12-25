#!/usr/bin/env bash
# Simple CI/预发烟测：调用内网 ingest 接口，用小视频跑一次管线，随后查询 Memory Graph。
# 依赖：已启动 memorization_agent ops server（/ingest），Memory 服务可达（/graph/v0/*）。

set -euo pipefail

ops_url="${MEMA_OPS_URL:-http://127.0.0.1:8081}"
mem_url="${MEMA_MEMORY_API_URL:-${MEMA_MEMORY_BASE_URL:-${MEMA_MEMORY_API_BASE:-${MEMORY_API_URL:-http://127.0.0.1:8000}}}}"
tenant="${TENANT_ID:-${MEMA_TENANT_ID:-t1}}"
video="${MEMA_DEMO_VIDEO:?env MEMA_DEMO_VIDEO is required (path to small demo video)}"
token="${MEMORY_API_TOKEN:-}"
curl_timeout="${MEMA_CURL_TIMEOUT:-5}"
skip_graph_check="${MEMA_SKIP_GRAPH_CHECK:-0}"

run_id="ci-$(date +%s)-$$"

req_file="$(mktemp)"
status_file="$(mktemp)"
trap 'rm -f "$req_file" "$status_file"' EXIT

python - <<PY
import json, os, sys
req = {
    "path": os.environ["MEMA_DEMO_VIDEO"],
    "tenant_id": os.environ.get("TENANT_ID", "t1"),
    "run_id": os.environ.get("RUN_ID", "") or "${run_id}",
    "memory_domain": os.environ.get("MEMA_DOMAIN", "demo"),
}
json.dump(req, open(sys.argv[1], "w"))
PY "$req_file"

echo "[CI] POST /ingest -> $ops_url"
resp=$(curl -sS --fail --max-time "$curl_timeout" -H "Content-Type: application/json" -d @"$req_file" "$ops_url/ingest")
task_id=$(python - <<'PY'
import json, sys
data = json.loads(sys.stdin.read() or "{}")
print(data.get("task_id",""))
PY <<<"$resp")

if [[ -z "$task_id" ]]; then
  echo "[CI] failed to obtain task_id" >&2
  exit 1
fi
echo "[CI] task_id=$task_id"

# poll status
attempts=40
interval=2
while [[ $attempts -gt 0 ]]; do
  attempts=$((attempts-1))
  curl -sS --fail --max-time "$curl_timeout" "$ops_url/ingest/$task_id" >"$status_file"
  status=$(python - <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print(data.get("status",""))
PY "$status_file")
  if [[ "$status" == "succeeded" ]]; then
    echo "[CI] ingest succeeded"
    break
  elif [[ "$status" == "failed" ]]; then
    echo "[CI] ingest failed:"
    cat "$status_file"
    exit 1
  fi
  sleep "$interval"
done

if [[ "$status" != "succeeded" ]]; then
  echo "[CI] ingest did not succeed in time" >&2
  exit 1
fi

if [[ "$skip_graph_check" == "1" ]]; then
  echo "[CI] MEMA_SKIP_GRAPH_CHECK=1 -> skip graph validation"
  echo "[CI] smoke test OK (graph check skipped)"
  exit 0
fi

echo "[CI] verifying Memory graph segments..."
auth_header=()
if [[ -n "$token" ]]; then
  auth_header=(-H "Authorization: Bearer $token")
fi
curl -sS --fail --max-time "$curl_timeout" \
  "${auth_header[@]}" \
  -H "X-Tenant-ID: $tenant" \
  "$mem_url/graph/v0/segments?limit=1" >/dev/null
echo "[CI] smoke test OK"
