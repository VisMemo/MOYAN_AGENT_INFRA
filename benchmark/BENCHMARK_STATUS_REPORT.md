# Benchmark Status Report

## 1. Synthetic Benchmark (Lifelog-Bench-Synthetic)
- **Status**: ✅ Passed
- **Dataset**: `benchmark/datasets/lifelog_bench_v1/events_synth.jsonl` (4 events)
- **Queries**: `benchmark/datasets/lifelog_bench_v1/queries_synth.jsonl` (3 queries: L3, L4, L5)
- **Results**:
  - **Support Recall**: 100% (All evidence found)
  - **Latency**: ~13ms per query (cached/warm)
- **Fixes Applied**:
  - Corrected `MoyanAdapter` payload structure (added `kind`, `modality`, `contents`).
  - Fixed response parsing (reading `hits` instead of `results`).
  - Implemented correct scoping (injecting `tenant_id` and `user_id` filters).

## 2. LoCoMo Benchmark (External Comparison)
- **Status**: 🔄 In Progress (Mini Run)
- **Dataset**: `benchmark/datasets/raw/locomo/dataset/locomo10.json` (Converted to 6154 events)
- **Conversion**:
  - Script `convert_locomo_to_graph.py` updated to handle:
    - Standard JSON array input (not just JSONL).
    - Complex `conversation` dict structure with `session_X` keys.
    - Date parsing using `dateutil`.
- **Ingestion**:
  - **Issue**: Timeouts when sending 6000 events in one batch.
  - **Fix**: Implemented batching (chunk size 20) with rate limiting (0.1s sleep) in `MoyanAdapter`.
- **Current Run**:
  - Config: `benchmark/configs/locomo_mini_moyan.json`
  - Scope: Full events (6154), Mini queries (10).
  - Status: Running...

## 3. Next Steps
1. Verify LoCoMo Mini results (check `summary.csv` and JSON output).
2. If successful, run full LoCoMo benchmark (1986 queries).
3. Generate comparison report.
