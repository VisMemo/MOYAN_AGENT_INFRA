# E2E Report: ingest+execute + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `50`
- judge_enabled: `True`
- accuracy: `0.8600`

## Accuracy By Task
- L1: 18/19 (0.9474)
- L2: 20/24 (0.8333)
- L3: 5/7 (0.7143)

## Token Usage Stats
- total.prompt_tokens: sum=84610 avg=1692.20/query p50=1710.50 p99=1862.21
- total.completion_tokens: sum=8105 avg=162.10/query p50=135.50 p99=515.50

## Cost Analysis
- total.cost_usd: sum=$0.000001 avg=$0.000000/query p50=$0.000000 p99=$0.000000
- breakdown: embedding=$0.000001 + llm=$0.000000
- missing: total=43 embedding=43 llm=50

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=50 p50=2175.94 p90=9666.46 p95=10484.96 p99=13622.52 mean=4036.23
- retrieval_stage_ms: count=50 p50=140.47 p90=6778.27 p95=7555.63 p99=9563.43 mean=1573.01
- qa_stage_ms: count=50 p50=1875.62 p90=4200.33 p95=5281.02 p99=7137.41 mean=2463.21
- total_stage_ms: count=50 p50=2175.94 p90=9666.46 p95=10484.96 p99=13622.52 mean=4036.23
- api.entity_route: count=50 p50=0.01 p90=0.02 p95=0.02 p99=0.03 mean=0.01
- api.event_search_graph: count=50 p50=35.15 p90=60.16 p95=62.08 p99=156.58 mean=40.91
- api.event_search_utterance_vec: count=50 p50=32.76 p90=1651.64 p95=1846.07 p99=4586.72 mean=549.39
- api.fact_search: count=50 p50=18.35 p90=23.03 p95=24.20 p99=30.69 mean=18.90
- api.time_route: count=50 p50=0.01 p90=0.01 p95=0.01 p99=0.04 mean=0.01
