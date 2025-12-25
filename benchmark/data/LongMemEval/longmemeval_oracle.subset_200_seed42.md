# LongMemEval Subset Report

## Source
- dataset: `LongMemEval/oracle`
- source_path: `/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/data/LongMemEval/longmemeval_oracle.json`
- source_sha256: `821a2034d219ab45846873dd14c14f12cfe7776e73527a483f9dac095d38620c`
- source_size_bytes: `15388478`
- created_at_iso: `2025-12-22T16:38:41.639730+00:00`

## Sampling
- sampling: `stratified(question_type)+rounding(plan={'multi-session': 54, 'temporal-reasoning': 53, 'knowledge-update': 31, 'single-session-user': 28, 'single-session-assistant': 22, 'single-session-preference': 12})`
- seed: `42`
- subset_size: `200`

## Distribution

| question_type | full | subset |
|---|---:|---:|
| `single-session-preference` | 30 | 12 |
| `single-session-assistant` | 56 | 22 |
| `temporal-reasoning` | 133 | 53 |
| `multi-session` | 133 | 54 |
| `knowledge-update` | 78 | 31 |
| `single-session-user` | 70 | 28 |
| `knowledge-update` | 78 | 31 |
| `multi-session` | 133 | 54 |
| `single-session-assistant` | 56 | 22 |
| `single-session-preference` | 30 | 12 |
| `single-session-user` | 70 | 28 |
| `temporal-reasoning` | 133 | 53 |
