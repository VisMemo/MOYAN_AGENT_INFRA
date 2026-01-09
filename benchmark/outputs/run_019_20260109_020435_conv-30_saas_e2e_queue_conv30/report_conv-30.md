# E2E Report: ingest+poll + retrieval (conv-30)

## Summary
- sample_id: `conv-30`
- queries: `105`
- judge_enabled: `True`
- accuracy: `0.7810`

## Accuracy By Task
- L1: 10/11 (0.9091)
- L2: 15/26 (0.5769)
- L4: 36/44 (0.8182)
- L5: 21/24 (0.8750)

## Token Usage Stats
- total.prompt_tokens: sum=176343 avg=1679.46/query p50=1687.00 p99=1840.24
- total.completion_tokens: sum=11219 avg=106.85/query p50=97.00 p99=263.52

## Cost Analysis
- total.cost_usd: n/a
- missing: total=105 embedding=105 llm=105

## Latency (ms)
- write_total_ms: count=1 p50=449201.63 p90=449201.63 p95=449201.63 p99=449201.63 mean=449201.63
- retrieval_wall_ms: count=105 p50=10214.27 p90=12903.24 p95=13175.63 p99=13599.26 mean=10118.68
- retrieval_stage_ms: count=105 p50=8625.57 p90=10596.76 p95=11578.41 p99=12227.44 mean=8609.61
- qa_stage_ms: count=105 p50=1392.04 p90=2397.43 p95=2676.60 p99=3309.52 mean=1509.07
- total_stage_ms: count=105 p50=10214.27 p90=12903.24 p95=13175.63 p99=13599.26 mean=10118.68
- api.entity_route: count=105 p50=0.02 p90=0.03 p95=0.04 p99=0.05 mean=0.03
- api.event_search_graph: count=105 p50=85.64 p90=100.21 p95=107.10 p99=265.95 mean=92.14
- api.event_search_utterance_vec: count=105 p50=479.43 p90=716.43 p95=821.26 p99=1185.44 mean=572.08
- api.fact_search: count=105 p50=36.57 p90=41.40 p95=43.18 p99=53.88 mean=37.46
- api.time_route: count=105 p50=0.02 p90=0.03 p95=0.03 p99=0.04 mean=0.02
