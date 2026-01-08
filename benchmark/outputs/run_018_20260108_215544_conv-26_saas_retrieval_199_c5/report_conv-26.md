# E2E Report: ingest+execute + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.7027`

## Accuracy By Task
- L1: 12/28 (0.4286)
- L2: 21/30 (0.7000)
- L3: 6/10 (0.6000)
- L4: 50/70 (0.7143)
- L5: 41/47 (0.8723)

## Token Usage Stats
- total.prompt_tokens: sum=343710 avg=1727.19/query p50=1763.00 p99=1871.22
- total.completion_tokens: sum=21598 avg=108.53/query p50=96.00 p99=279.24

## Cost Analysis
- total.cost_usd: n/a
- missing: total=199 embedding=199 llm=199

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=9603.02 p90=11655.56 p95=12737.62 p99=13929.46 mean=9190.10
- retrieval_stage_ms: count=199 p50=8201.80 p90=10266.63 p95=10998.06 p99=12840.54 mean=7705.92
- qa_stage_ms: count=199 p50=1359.63 p90=2403.17 p95=2652.22 p99=3502.57 mean=1484.18
- total_stage_ms: count=199 p50=9603.02 p90=11655.56 p95=12737.62 p99=13929.46 mean=9190.10
- api.entity_route: count=199 p50=0.02 p90=0.03 p95=0.03 p99=0.04 mean=0.02
- api.event_search_graph: count=199 p50=84.57 p90=99.10 p95=102.07 p99=315.09 mean=91.93
- api.event_search_utterance_vec: count=199 p50=550.50 p90=820.60 p95=1043.92 p99=1985.70 mean=615.75
- api.fact_search: count=199 p50=30.43 p90=34.70 p95=36.76 p99=42.15 mean=32.69
- api.time_route: count=199 p50=0.02 p90=0.03 p95=0.03 p99=0.04 mean=0.02
