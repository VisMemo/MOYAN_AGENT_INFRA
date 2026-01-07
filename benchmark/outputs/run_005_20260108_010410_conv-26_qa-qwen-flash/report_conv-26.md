# E2E Report: ingest+execute + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.8945`

## Accuracy By Task
- L1: 28/32 (0.8750)
- L2: 32/37 (0.8649)
- L3: 10/13 (0.7692)
- L4: 63/70 (0.9000)
- L5: 45/47 (0.9574)

## Token Usage Stats
- total.prompt_tokens: sum=582734 avg=2928.31/query p50=2944.00 p99=3207.22
- total.completion_tokens: sum=29317 avg=147.32/query p50=122.00 p99=395.46

## Cost Analysis
- total.cost_usd: sum=$0.000021 avg=$0.000000/query p50=$0.000000 p99=$0.000000
- breakdown: embedding=$0.000021 + llm=$0.000000
- missing: total=96 embedding=96 llm=199

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=8330.92 p90=14317.64 p95=16190.35 p99=18834.94 mean=8570.04
- retrieval_stage_ms: count=199 p50=4448.91 p90=10688.90 p95=12909.60 p99=15391.32 mean=5150.62
- qa_stage_ms: count=199 p50=3059.34 p90=6396.08 p95=7128.47 p99=9435.36 mean=3419.42
- total_stage_ms: count=199 p50=8330.92 p90=14317.64 p95=16190.35 p99=18834.94 mean=8570.04
- api.entity_route: count=199 p50=0.01 p90=0.02 p95=0.02 p99=0.03 mean=0.01
- api.event_search_graph: count=199 p50=28.51 p90=50.18 p95=59.01 p99=156.27 mean=35.31
- api.event_search_utterance_vec: count=199 p50=1688.85 p90=2390.58 p95=2832.38 p99=6704.42 mean=1651.40
- api.fact_search: count=199 p50=23.43 p90=27.00 p95=28.59 p99=32.37 mean=22.64
- api.time_route: count=199 p50=0.01 p90=0.02 p95=0.02 p99=0.03 mean=0.01
