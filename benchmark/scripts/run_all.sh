#!/usr/bin/env bash
set -euo pipefail

# 一键转换 + 评测入口
SCRIPT_DIR=$(cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)

DATA_DIR=${DATA_DIR:-"$ROOT_DIR/data"}
REPORT_DIR=${REPORT_DIR:-"$ROOT_DIR/reports"}
CONFIG_PATH=${CONFIG_PATH:-"$ROOT_DIR/configs/example_config.yaml"}

echo "[run_all] DATA_DIR=$DATA_DIR"
echo "[run_all] REPORT_DIR=$REPORT_DIR"
echo "[run_all] CONFIG_PATH=$CONFIG_PATH"

convert_if_exists() {
  local source=$1
  local events_in=$2
  local queries_in=$3
  local out_dir=$4
  local default_task=$5

  if [[ -f "$events_in" && -f "$queries_in" ]]; then
    echo "[convert] $source -> $out_dir"
    mkdir -p "$out_dir"
    python "$SCRIPT_DIR/lifelog_converter.py" \
      --source "$source" \
      --events-input "$events_in" \
      --queries-input "$queries_in" \
      --events-output "$out_dir/events.jsonl" \
      --queries-output "$out_dir/queries.jsonl" \
      --task "$default_task"
  else
    echo "[convert] skip $source (missing $events_in or $queries_in)"
  fi
}

# 示例：如果数据文件存在则执行转换
convert_if_exists "locomo" "$DATA_DIR/locomo/locomo.jsonl" "$DATA_DIR/locomo/locomo_queries.jsonl" "$DATA_DIR/locomo/converted" "L3"
convert_if_exists "longmemeval" "$DATA_DIR/longmemeval/longmemeval.jsonl" "$DATA_DIR/longmemeval/longmemeval_queries.jsonl" "$DATA_DIR/longmemeval/converted" "L5"
convert_if_exists "bamboo" "$DATA_DIR/bamboo/bamboo.jsonl" "$DATA_DIR/bamboo/bamboo_queries.jsonl" "$DATA_DIR/bamboo/converted" "L3"
convert_if_exists "infinitebench" "$DATA_DIR/infinitebench/infinitebench.jsonl" "$DATA_DIR/infinitebench/infinitebench_queries.jsonl" "$DATA_DIR/infinitebench/converted" "L4"
convert_if_exists "lifelog" "$DATA_DIR/lifelog/events.jsonl" "$DATA_DIR/lifelog/queries.jsonl" "$DATA_DIR/lifelog/converted" "L3"

# 运行评测，输出聚合指标与图表到 REPORT_DIR
python "$SCRIPT_DIR/runner.py" \
  --config "$CONFIG_PATH" \
  --override-output-dir "$REPORT_DIR"

echo "[run_all] 完成，结果已写入 $REPORT_DIR"
