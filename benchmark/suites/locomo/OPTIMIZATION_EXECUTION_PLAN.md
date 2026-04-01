# LoCoMo Optimization Execution Plan

This document is the final review draft for the next round of LoCoMo retrieval and QA optimization.

It is intentionally different from the working diagnosis notes in `RETRIEVAL_REMEDIATION_PLAN.md`.

This document focuses on:
- what the current system is doing today
- why the current implementation causes the observed failure pattern
- what we have now decided to change
- how we will compare against the current baseline
- what regression and acceptance standards must be met before rollout

## Status Update

The original Phase 1-3 retrieval refactor described in this document has already been completed and validated.

Validated reference:
- `benchmark/suites/locomo/outputs/run_005_20260315_181715_conv-26_phase123_score_order/`
- comparison summary:
  - `benchmark/suites/locomo/outputs/run_005_20260315_181715_conv-26_phase123_score_order/phase123_comparison_summary.md`

What has already been verified after that refactor:
- memory full regression passed before benchmark comparison
- exact-gold `selected_rate` improved
- exact-gold `top5_rate` improved materially
- `official_overall_f1`, `judge_accuracy`, and `j_overall_binary` all improved
- raw union recall did not materially improve
- `top5_but_low_f1` increased, making QA structure the next visible bottleneck

This means the document below should now be read in two parts:
- the retrieval sections explain why the original refactor was necessary
- the new execution priority for the next round is defined in `Updated Next-Step Priority`

## Scope

This plan applies to the official-aligned LoCoMo benchmark under `benchmark/suites/locomo/`.

In scope:
- `benchmark/suites/locomo/run_e2e.py`
- `benchmark/suites/locomo/official_protocol.py`
- `modules/memory/retrieval.py`

Out of scope for this phase:
- changing ingest semantics
- changing embedding models
- changing the isolated benchmark data scope
- replacing the official scoring protocol

## Stable Baseline

Current clean comparison baseline:
- run: `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/`
- aggregate: `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/aggregate_conv-26.json`

Current headline metrics:
- `official_overall_f1 = 0.4656`
- `official_overall_recall = 0.6156`
- `judge_accuracy = 0.5025`
- `j_overall_binary = 0.6401`

Current candidate-pool diagnosis source:
- `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/candidate_pool_diagnosis_summary_conv-26.md`
- `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/candidate_pool_diagnosis_conv-26.csv`
- `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/candidate_debug_replay_conv-26.jsonl`

## Current Facts We Have Verified

### 1. This is not primarily a raw recall failure

For core queries (`L1-L4`):
- exact gold enters candidate union for `144 / 152` queries (`94.7%`)
- same-dialog only union without exact gold is `6 / 152` (`3.9%`)
- exact gold missing from union is `0 / 152`

Interpretation:
- the system is usually finding the right local semantic area
- the main loss happens after union formation

### 2. The main losses are selection and ordering

For core queries:
- exact gold in union but dropped before selection: `17 / 152`
- selected but outside final top15: `26 / 152`
- in final top15 but only rank `6-15`: `53 / 152`
- in final top5 but still low F1: `19 / 152`

Interpretation:
- the dominant problem is ranking quality
- the second problem is selection pressure
- QA remains a real issue, but only after retrieval-side precision is improved

### 3. The system currently favors event summaries over exact utterances

Observed from replay diagnostics:
- top-5 base-ranked candidates are all `E_event_vec` for `96 / 152` core queries (`63.2%`)
- best gold candidate primary source is `E_vec` for `89` queries and `E_event_vec` for `55`
- all `17` dropped-before-selection best gold candidates are `E_vec`

Interpretation:
- the system is more comfortable ranking topic-level event summaries
- the real answer is often hiding in turn-level utterance evidence

### 4. Entity and time routes are effectively inactive in the current LoCoMo sample

For this isolated `conv-26` replay:
- queries with any nonzero entity signal in candidate details: `0 / 152`
- queries with any nonzero time signal in candidate details: `0 / 152`
- `time_route` returned `no_time_hint` for all core queries

Interpretation:
- current speaker/entity disambiguation is not being solved by the existing entity route
- current temporal retrieval is not being solved by the existing time route
- the practical ranking core is currently `event_vec + vec + knowledge`

### 5. Current retrieval funnel confirms the remaining problem is still mostly post-recall

For the current `topk=20` runs, the retrieval funnel is now roughly:
- exact gold in union: `~92.4%`
- exact gold in selected50: `~79.7%`
- exact gold in final top20: `~71.6%`

Interpretation:
- raw semantic recall is no longer the dominant bottleneck
- the main remaining retrieval loss still happens in:
  - selection into candidate 50
  - ranking from selected50 into final top20
- however, the increase in `top5_but_low_f1` means QA-side evidence rendering is now at least as important as another round of hand-crafted ranking tweaks

### 6. Current hand-crafted ranking appears directionally good but may be approaching a ceiling

The current unified score and score-driven selection fixed a meaningful amount of exact-turn suppression.

However:
- both remaining retrieval bottlenecks are still ranking-family problems
- additional hand-tuned score terms are likely to have diminishing returns
- the next clean comparison should test whether a dedicated reranker can lift `selected50 -> top20` more effectively than further score shaping

## Why The Current Implementation Produces These Results

### A. Current scoring is route-consensus-heavy, not question-fidelity-heavy

Current `dialog_v2` logic lives in:
- `modules/memory/retrieval.py`

Current route weights are defined in:
- `modules/memory/retrieval.py`
- `_DIALOG_V2_DEFAULT_WEIGHTS`

Today the effective pipeline is:
1. build route-specific ranked lists from `E_event_vec`, `E_vec`, `K_vec`, `EN`, `T`
2. fuse them with reciprocal rank fusion
3. add a small recency term into `_base_score`
4. use `_base_score` for selection
5. compute `_final_score`

The key implementation detail is that current final ranking is not a strong reranker:
- `_final_score = _base_score + signal + multi`
- default `signal = 0.0`
- default `multi = 0.03`

This means the final stage is still mostly:
- route consensus
- not exact question matching

Why this causes trouble:
- generic event summaries tend to rank reasonably across multiple routes
- exact utterances often rank strongly in only one route
- RRF naturally rewards multi-route, topic-central candidates
- the current scoring does not explicitly ask: "is this the candidate that best answers this exact question?"

### B. `E_event_vec` and `E_vec` are not equivalent evidence types

Current evidence sources are materially different:

- `E_event_vec`
  - indexed from Event `summary + desc`
  - source text is broader, more abstract, and more topic-centric
- `E_vec`
  - indexed from original utterance text
  - content is `speaker: raw_text`
  - this is usually closer to the exact answer span

Relevant code:
- Event vector write path:
  - `modules/memory/application/graph_service.py`
- Utterance vector write path:
  - `modules/memory/domain/dialog_tkg_vector_index_v1.py`

Why this causes trouble:
- summary vectors are often semantically central
- utterance vectors are often factually precise
- current scoring prefers centrality too much and precision too little

### C. Selection currently includes a hard-coded graph/event seed

Current selection logic lives in:
- `modules/memory/retrieval.py`

Today the selection step does this:
1. take top `graph_cap` candidates from `E_event_vec`
2. force them into `selected`
3. fill the remaining slots by `_base_score`

This is a hard-coded reservation, not a pure score order.

Why this causes trouble:
- `E_event_vec` already has a natural advantage because it accumulates multi-route support well
- the hard seed further stabilizes event-summary dominance
- exact `E_vec` gold candidates can lose before they ever get a fair score-only comparison

This is especially visible because:
- every dropped-before-selection best gold candidate in the current baseline is `E_vec`

### D. QA currently receives flattened evidence, not structured evidence

Official QA prompt building lives in:
- `benchmark/suites/locomo/official_protocol.py`

Current official QA flow:
1. retrieval returns structured `evidence_details`
2. local official QA flattens that into:
   - `[idx] timestamp (source): text`
3. the model answers from this flat list

Important information that is currently not preserved clearly in the rendered QA context:
- event vs utterance distinction as a semantic role
- grouping between related evidence items
- same-dialog local structure
- supporting quote relationships from `tkg_explain`
- which evidence is primary versus supporting

Why this causes trouble:
- list questions become easy to under-answer
- multi-hop questions become easy to partially synthesize
- semantically correct but stylistically diffuse answers are penalized by official F1

## Final Optimization Strategy

This is the final execution order we propose for implementation.

## Updated Next-Step Priority

Based on the completed Phase 1-3 refactor and the subsequent prompt / retrieval diagnostics, the next round of work is now reprioritized as follows.

### Next Step 1. Improve QA evidence structure first

Reason:
- retrieval now places much more correct evidence into `top20` and even `top5`
- `top5_but_low_f1` is now a larger and more visible bucket
- QA prompt experiments showed that answer-side protocol has a first-order impact on `accuracy` and `official F1` even when recall stays nearly constant

Concrete actions:
- separate original utterances from event summaries in rendered context
- render speaker and conversation date more clearly
- group closely related evidence items instead of flattening them into one undifferentiated list
- make list-question coverage expectations more explicit
- make multi-hop synthesis expectations more explicit
- preserve benchmark-compatible short-answer behavior while reducing evidence readability burden

Success signals:
- `top5_but_low_f1` decreases
- list-question omissions decrease
- multi-hop partial-answer failures decrease
- `official F1` and judge both improve on the same isolated run

### Next Step 2. Add a reranker interface and run an A/B test

Reason:
- the remaining retrieval losses are still mostly rank-family losses
- the current structured score may be approaching its practical ceiling
- the cleanest next comparison is no longer "one more manual score term", but "score-only vs score + reranker"

Decision:
- do not replace the current score path immediately
- add a reranker interface behind a flag/config
- compare against the current score-only path on the same isolated tenant

Recommended first A/B shape:
- `A`: current score-only retrieval
- `B`: current retrieval up to `selected50`, then rerank into final top20

Optional second-stage A/B after that:
- rerank earlier in the pipeline if the first A/B proves strong enough
- for example:
  - `union -> reranked selected50 -> final top20`

Success signals:
- `final_top20_rate` improves
- `top5_rate` improves
- `official F1` improves without a material recall collapse
- latency and token overhead stay inside an explicit acceptance bar

### Next Step 3. Add answer post-processing for long-form QA protocols

Reason:
- structured CoT prompts such as EVer MemOS can raise judge-style accuracy
- but they collapse official token-level F1 if the full reasoning trace is scored directly

Concrete actions:
- add an optional `FINAL ANSWER` extractor
- normalize date / duration surface forms where appropriate
- keep the comparison fair by scoring only the extracted answer span when the prompt explicitly emits a final answer section

Success signals:
- EVer-style prompts stop suffering catastrophic F1 loss
- token / latency tradeoff becomes measurable instead of immediately disqualifying

### Next Step 4. Revisit dormant routes only after the QA and reranker experiments

Reason:
- entity route and time route are still largely inactive
- but this is not the highest-leverage next action while QA readability and reranker uncertainty remain unresolved

Possible actions:
- improve query-side entity extraction
- improve time-hint extraction
- allow temporal hints to participate in retrieval for LoCoMo-style questions

This remains important, but it is intentionally not the first move in the next round.

### Next Step 5. Perform parameter optimization only after the structure stabilizes again

Do not start with blind sweeps.

Only revisit parameters after:
- QA evidence structure is in place
- reranker A/B has produced a directionally clear result
- answer post-processing semantics are fixed

Initial candidates:
- reranker candidate depth
- final evidence cap
- route weights
- diversity penalty strength
- candidate pool size

### Phase 1. Replace the current base formula with a unified `preselect_score`

This is the most important design decision in this plan.

We will not implement:
- `old_base_score + one more ad hoc bonus`
- `old logic + patch bonus + later patch penalty`

That style is hard to reason about and degrades code quality.

Instead, we will replace the current `_base_score` design with a more explicit unified score model.

Proposed component split:
- `route_support_score`
  - current RRF-style route agreement
- `match_fidelity_score`
  - how well the candidate matches the exact question target
- `recency_score`
  - retain as an explicit independent term

Proposed unified formula:
- `preselect_score = w_route * route_support_score + w_match * match_fidelity_score + w_recency * recency_score`

Key design principle:
- `route_support_score` and `match_fidelity_score` are not duplicates
- they measure different things
- they should remain separate conceptual signals
- but they should be composed into one clean score, not into a chain of ad hoc bonuses

Why we are not replacing everything with `match_fidelity_score` alone:
- pure match can become brittle on paraphrases
- route support still carries useful reliability information
- the problem is not that route support is useless
- the problem is that route support currently dominates without enough exact-question fidelity

Initial `match_fidelity_score` feature family:
- speaker/entity match
- attribute anchor match
- answer-slot match
- rare lexical anchor match
- conflict penalty

Plain-language intent:
- stop rewarding "same topic"
- start rewarding "same entity, same attribute, same fact"

### Phase 2. Remove hard-coded selection seeding and move to score-ordered selection

We do not want to preserve the current hard-coded `graph_cap_seed` as the default execution path.

Decision:
- selection should be score-driven
- not reservation-driven

Planned change:
- remove hard seed from the default path
- select by `preselect_score` order

If we still observe heavy crowding by generic summary clusters after Phase 1, we will not reintroduce hard reservation.

Instead we will use a soft mechanism such as:
- diversity decay
- cluster-level penalty
- same-dialog repetition penalty
- MMR-like soft diversification

Design principle:
- if we need a bias, it should be expressed as a score term
- not as an unconditional slot reservation

### Phase 3. Tighten final ranking using explainability-aware but still clean scoring

Current `_final_score` is too close to `_base_score`.

After Phase 1 and Phase 2, we will revisit final ranking and simplify it around the new unified scoring model.

Planned direction:
- `final_score` should start from `preselect_score`
- then add only a small number of clearly meaningful terms

Candidate terms:
- explain/evidence coherence signal
- supporting-coverage signal

Likely cleanup:
- re-evaluate whether current `multi_bonus` should remain
- if it duplicates route-support behavior, remove or fold it into `route_support_score`

Design principle:
- every term in `final_score` must answer a distinct question
- no duplicated semantics across multiple score fields

### Phase 4. Improve QA by making evidence easier to read, not by blaming the base model

This phase is accepted as a valid and important direction.

The goal is not:
- "make the model smarter"

The goal is:
- make the returned evidence structure easier for the model to read and compose

Planned changes:
- keep official short-answer behavior
- keep official scoring
- restructure evidence rendering for local official QA

Likely changes to context rendering:
- separate original utterances from event summaries
- render speaker more clearly
- preserve conversation-turn date more clearly
- group related evidence more clearly
- reduce flat duplication
- make list-question coverage instructions more explicit
- make multi-hop synthesis instructions more explicit

Design principle:
- lower the cognitive burden on the QA model
- do not rely on raw model cleverness to repair a confusing context format

## Implementation Notes By Code Area

### Retrieval scoring refactor

Primary target:
- `modules/memory/retrieval.py`

Main code goals:
- rename and clarify score responsibilities
- avoid implicit score stacking
- keep debug visibility for every component

Planned score fields:
- `_route_support_score`
- `_match_fidelity_score`
- `_recency_score`
- `_preselect_score`
- `_final_score`

Debug output must continue to expose:
- each component score
- each component rank if applicable
- selection reason
- final rank

### Selection refactor

Primary target:
- `modules/memory/retrieval.py`

Main code goal:
- remove unconditional graph/event seed reservation from default path

If compatibility fallback is needed:
- it should be explicit
- it should be guarded by config or flag
- it should not remain the default baseline path for LoCoMo optimization

### QA structure refactor

Primary targets:
- `benchmark/suites/locomo/official_protocol.py`
- `benchmark/suites/locomo/run_e2e.py`

Main code goal:
- improve readability of evidence context without changing official metric semantics

## Experiment Protocol

### Isolation

For retrieval-only comparison:
- reuse the same isolated tenant
- do not re-ingest
- keep data constant

For ingestion-related changes:
- generate a fresh isolated tenant and commit id

### Phase discipline

Each phase must be evaluated independently.

Required rule:
- do not change retrieval scoring and QA rendering in the same experiment when measuring retrieval effects

Recommended order:
1. unified scoring only
2. selection cleanup only
3. QA structure only
4. parameter sweep after behavior stabilizes

### Baseline comparison

Every phase must compare against the stable baseline run:
- `run_004_20260315_155757_conv-26_prompt_time_v2_judge`

Mandatory comparison fields:
- `official_overall_f1`
- `official_overall_recall`
- `judge_accuracy`
- `j_overall_binary`
- dropped-before-selection count
- selected-outside-top15 count
- final-rank-6-15 count
- top5-but-low-F1 count

Useful supporting fields:
- share of top-5 dominated by `E_event_vec`
- best gold source distribution (`E_vec` vs `E_event_vec`)
- representative bad-case diffs by query id

## Parameter Optimization Policy

Parameter optimization happens only after the scoring structure is stable.

Do not begin with blind sweeps over:
- `topk`
- `candidate_k`
- route weights
- seed counts

Instead:
1. fix the score design
2. fix the selection design
3. then tune parameters around the corrected design

Initial parameter candidates to revisit after the structural changes:
- route weights
- `candidate_k`
- final evidence cap
- diversity penalty strength
- explain/coherence term weight

## Regression Testing Requirements

Any core retrieval code change must run regression tests before results are accepted.

Minimum required regression set:
- retrieval unit tests
- retrieval integration tests
- LoCoMo official protocol tests
- LoCoMo official metric tests

Minimum required behavioral validation:
- rerun isolated `conv-26`
- compare against current baseline
- inspect bucket-level movement, not just headline F1

No optimization result should be accepted on headline metrics alone.

## Acceptance Criteria

### Phase 1 success criteria

Expected directional changes:
- dropped-before-selection count decreases
- selected-outside-top15 count decreases
- final-rank-6-15 count decreases
- official F1 improves
- judge accuracy does not regress materially
- recall stays stable or improves

### Phase 2 success criteria

Expected directional changes:
- selection becomes fully score-driven
- no new reliance on hard-coded reservation
- top-rank summary crowding decreases
- exact utterance promotion improves without recall collapse

### Phase 3 success criteria

Expected directional changes:
- top5 ranking becomes more faithful to exact-answer evidence
- evidence ordering becomes more interpretable in debug output

### Phase 4 success criteria

Expected directional changes:
- top5-but-low-F1 bucket decreases
- list-question under-answering decreases
- multi-hop answer omissions decrease
- official F1 and judge both improve on the same isolated dataset

## Final Decision Summary

The final agreed direction is:
- do not patch the current `_base_score` with an ugly extra bonus
- replace it with a cleaner unified `preselect_score`
- do not keep hard-coded graph/event reservation as the default selection path
- move selection to genuine score order
- if diversity control is needed, use a soft score-based method
- treat QA improvement as evidence-structure improvement, not as "the model should just understand better"

This is the execution plan to be reviewed before implementation starts.
