# Config Decision Log

## Policy

As of 2026-03-12:

- `modules/memory/config/memory.config.yaml` is the only formal default config.
- `modules/memory/config/runtime_overrides.json` is local runtime state and is not tracked.
- Experiment candidates must be recorded under `modules/memory/config/experiments/`.
- A candidate is promoted only after it beats the formal baseline on the target datasets
  without unacceptable latency regression and after repeated runs on stable ingest state.

## Promotion Criteria

1. The candidate must be expressed as a delta against `memory.config.yaml`.
2. The candidate must have a named experiment file under `config/experiments/`.
3. The candidate must show a measurable gain on the target benchmark set.
4. The candidate must be re-run on a fixed ingest state where retrieval-only A/B is fair.
5. If promoted, the delta is merged into `memory.config.yaml` and the experiment is marked
   as `promoted`.

## Formal Baseline

### 2026-03-12

- Baseline file:
  [2026-03-12_formal_baseline.yaml](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/modules/memory/config/experiments/2026-03-12_formal_baseline.yaml)
- Decision:
  Promote the previously repo-carried runtime rerank values into `memory.config.yaml`
  and stop tracking `runtime_overrides.json`.
- Result:
  `rerank = {0.40, 0.50, 0.05, 0.05}`
  `lexical_hybrid.enabled = false`
  `qa = qwen-plus`
  `judge = gpt-4o-mini`

## Recorded Candidates

### 2026-03-12 Showcase BM25 Mid

- Candidate file:
  [2026-03-12_showcase_bm25_mid_top20_qwen_plus.yaml](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/modules/memory/config/experiments/2026-03-12_showcase_bm25_mid_top20_qwen_plus.yaml)
- Status:
  recorded, not promoted
- Reason:
  It improved the showcase score from `13/19` to `14/19`, but the ingest path was still
  unstable across reruns. The gain is promising, but not yet clean enough to adopt as the
  single formal default.

### 2026-03-12 Showcase Lexical Toggle On Fixed State

- Candidate file:
  [2026-03-12_showcase_lexical_on_same_state.yaml](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/modules/memory/config/experiments/2026-03-12_showcase_lexical_on_same_state.yaml)
- Status:
  recorded, not promoted
- Reason:
  This run used the exact same auto-generated tenant/user/session state from the baseline
  showcase run and only toggled `memory.search.lexical_hybrid.enabled` to `true`. The
  candidate stayed at `15/19`, and the wrong set remained `q08/q11/q12/q15`. This is the
  cleanest signal so far that lexical-first-stage alone is not enough to improve the current
  showcase state.
- Note:
  Candidate retrieval latency was much lower on the second pass, but this run reused an
  already warmed service state after the baseline pass. Until we explicitly control cache and
  cold/warm order, latency alone is not a promotion signal.

## Next Decision Gates

1. Repeat the same fixed-state comparison on `conv26`.
2. Run a fixed-state A/B for the `bm25-mid` candidate, not just lexical on/off.
3. If one candidate is consistently better, promote it into `memory.config.yaml`.
