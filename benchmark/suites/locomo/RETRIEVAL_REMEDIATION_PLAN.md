# LoCoMo Retrieval Remediation Plan

For the final review draft that converts these diagnosis results into the agreed execution direction, see:
- `benchmark/suites/locomo/OPTIMIZATION_EXECUTION_PLAN.md`

This document is the working baseline for the current LoCoMo retrieval and evaluation repair effort.

It captures:
- what we have already verified
- what the dominant failure modes are
- what we will change first
- how we will run experiments without polluting conclusions
- what success looks like for each stage

## Scope

This plan applies to the official-aligned LoCoMo benchmark under `benchmark/suites/locomo/`.

Current benchmark goals:
- reuse MOYAN Memory ingest and retrieval
- align answer protocol and scoring with LoCoMo official behavior
- preserve an internal judge-based view alongside official F1

Current main entrypoint:
- `benchmark/suites/locomo/run_e2e.py`

Current stable reference runs:
- baseline isolated run:
  - `benchmark/suites/locomo/outputs/run_002_20260315_145015_conv-26_isolated_auto_gpt4omini/`
- prompt-only temporal fix + judge run:
  - `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/`

## Current Baseline

Latest clean isolated `conv-26` run after the prompt-only temporal fix:
- official overall F1: `0.4656`
- official overall recall: `0.6156`
- judge accuracy: `0.5025`
- `j_overall_binary`: `0.6401`

Most important observed improvement:
- `L2 temporal F1` improved from `0.1794` to `0.5044`
- recall stayed unchanged

Interpretation:
- the temporal prompt repair improved answer-side reasoning
- retrieval quality did not improve in that run

## What We Have Confirmed

### 1. The system is not failing as a pure semantic blind spot

The dominant issue is not "the system cannot find the relevant topic at all".

The dominant issue is:
- retrieval often lands in the correct dialogue neighborhood
- but returns the wrong turn, a generic event abstraction, or an incomplete evidence set

### 2. Same-dialog near-hit is the largest failure family

From the current `conv-26` diagnosis:
- for `L1-L4`, `same-dialog near-hit` is larger than strict semantic miss
- many low-F1 failures already retrieve a sibling turn from the same `Dk:*` dialogue block

This means:
- semantic neighborhood retrieval is often directionally right
- evidence granularity and ranking are too coarse

### 3. True strict semantic miss exists, but it is not the main bucket

Representative strict misses include:
- object-specific facts
- symbolic meaning questions
- abstract reflective phrasing

Examples:
- figurines
- sunflower symbolism
- reflective life-journey phrasing

These are important, but they are not the main bulk of the error mass.

### 4. Exact gold often appears too late

Many failures already contain the exact gold evidence in final top-k, but only at:
- rank `6-7`
- rank `8-10`
- rank `11-15`

This means:
- the issue is often ranking, not raw recall
- generic `E_event_vec` style summaries are frequently outranking more precise turn-level evidence

### 5. Some failures are QA aggregation failures, not retrieval failures

In a meaningful set of examples:
- exact gold is already within top-5
- the final answer still misses one or more gold facts

Typical symptom:
- list question returns only one item out of multiple gold items

This must be kept separate from retrieval diagnosis.

### 6. Provenance needs explicit visibility

We have observed cases where returned evidence is semantically close, but does not preserve an alignable original turn id.

Current risk:
- `unmapped_evidence` can enter final evidence output when event mapping is missing
- this weakens diagnosis and makes some misses look worse than they really are

This does not yet prove a deep architectural break, but it is serious enough that provenance must become a first-class debug target.

## Current Diagnosis Buckets

These buckets are the working taxonomy for future analysis.

### `strict_semantic_miss`

Definition:
- no exact gold in final top-k
- no same-dialog near-hit in final top-k

Meaning:
- the system likely failed to retrieve the right local semantic area

### `same_dialog_near_hit`

Definition:
- no exact gold in final top-k
- but a sibling turn from the same `Dk:*` dialogue block appears in final top-k

Meaning:
- retrieval is directionally correct
- granularity, turn selection, or provenance alignment is weak

### `exact_hit_rank_6_7`
### `exact_hit_rank_8_10`
### `exact_hit_rank_11_15`

Definition:
- exact gold exists in final top-k
- but only after multiple distractors

Meaning:
- ranking or score fusion is under-prioritizing the exact factual turn

### `top5_hit_but_answer_or_aggregation_fail`

Definition:
- exact gold is already in top-5
- but answer quality is still poor

Meaning:
- retrieval is likely good enough
- synthesis, list coverage, or answer compression is failing

### `empty_gold_annotation`

Definition:
- official gold evidence list is empty for the query

Meaning:
- these queries should not be used to judge ranking quality directly
- they may still matter for answer protocol and judge behavior

## Decision: Repair Order

This is the agreed working order for fixes.

### Stage 1. Add `candidate_50` debug output

This is the first engineering task.

Reason:
- we must distinguish true recall failure from rerank failure
- current debug only exposes final top-k and route call counts
- without candidate-level visibility, ranking work is partially guesswork

This stage should not change ranking behavior.

It should only improve observability.

### Stage 2. Audit and expose provenance and mapping state

Reason:
- we need to know when evidence is:
  - mapped to a logical event id
  - mapped only to a TKG event id
  - unmapped
- without this, some ranking conclusions are ambiguous

This stage may begin as a debug-only addition.

If the debug data proves a real mapping problem, then we schedule a dedicated code repair.

### Stage 3. Implement same-dialog sibling expansion

Reason:
- this targets the largest observed failure family
- it is the most promising low-risk retrieval improvement based on current evidence

Principle:
- if a strong candidate lands in `Dk:*`, we should consider nearby turns from the same dialogue block before final ranking

### Stage 4. Improve rerank precision for factual questions

Reason:
- many exact hits are currently buried by broad semantic neighbors

This stage focuses on:
- exact-turn preference
- subject precision
- attribute precision
- temporal phrase precision

### Stage 5. Improve list-question coverage and synthesis

Reason:
- some low-F1 outcomes are not ranking failures
- they are evidence coverage or answer aggregation failures

This stage should be isolated from the retrieval stages above.

### Stage 6. Keep dual reporting stable

Every official run should continue to report:
- official F1
- official recall
- judge accuracy
- `j_overall_binary`

We do not replace one with another.

## Stage 1 Specification: `candidate_50` Debug Output

### Goal

Make each query answerable in these terms:
- did the gold evidence enter the candidate union at all
- if yes, what route brought it in
- if yes, was it dropped before selection
- if selected, why did it rank low
- if final rank was good, did QA still fail

### Proposed debug schema

Under `debug`, add:
- `candidate_stats`
- `candidate_details`
- `unmapped_evidence_details`

### `debug.candidate_stats`

Recommended fields:
- `candidate_k`
- `seed_topn`
- `graph_cap`
- `union_count`
- `selected_count`
- `final_topk_count`
- `unmapped_count`

### `debug.candidate_details`

Recommended fields per candidate:
- `candidate_id`
- `logical_event_id`
- `tkg_event_id`
- `utterance_id`
- `mapping_status`
  - `mapped_logical`
  - `mapped_tkg`
  - `unmapped`
- `same_dialog_key`
  - for example `D3`
- `primary_source`
- `sources`
- `text_preview`
- `timestamp`

- `route_scores`
  - `event_vec`
  - `vec`
  - `knowledge`
  - `entity`
  - `time`

- `route_ranks`
  - `event_vec_rank`
  - `vec_rank`
  - `knowledge_rank`
  - `entity_rank`
  - `time_rank`

- `rrf_score`
- `recency_score`
- `base_score`
- `graph_signal`
- `multi_bonus`
- `final_score`

- `base_rank`
- `selected`
- `selection_reason`
  - `graph_cap_seed`
  - `base_fill`
  - `dropped_before_selection`
- `selected_rank_before_final`
- `final_rank`
- `in_final_topk`

### `debug.unmapped_evidence_details`

Recommended fields:
- `evidence_id`
- `utterance_id`
- `score`
- `source`
- `text_preview`
- `timestamp`
- `unmapped_to_event`

### Why this schema

With this schema we can separate:
- true recall failure
- selection failure
- final rerank failure
- mapping/provenance loss
- QA failure after good retrieval

## Planned Retrieval Changes After Debug

These are not yet approved for implementation. They are the next candidates after observability lands.

### A. Same-dialog sibling expansion

Concept:
- if a candidate from `Dk:*` is strong enough, expand a small local window around that dialogue block

Possible first version:
- only expand within a bounded local window
- only do this for the strongest few candidates
- keep the expansion debug-visible

Expected benefit:
- directly reduces the `same_dialog_near_hit` bucket

### B. Exact-turn and attribute-aware rerank

Concept:
- do not let broad semantic cluster matches automatically dominate exact factual turns

Possible features:
- speaker precision
- named entity precision
- attribute precision
- temporal phrase match
- lexical fact presence

Expected benefit:
- improves late exact-hit ranks
- reduces "right topic, wrong fact" behavior

### C. Diversity control for list questions

Concept:
- avoid filling top-k with near-duplicates from the same topic cluster

Possible first version:
- MMR-style rerank
- simple diversity penalty by dialogue block or event cluster

Expected benefit:
- improves multi-item answer coverage

## Experiment Protocol

This section is mandatory for future runs.

### Isolation rules

- All official LoCoMo runs must use a unique tenant unless the explicit goal is to reuse an already isolated ingest.
- If we are changing only prompt logic or reporting logic, we may reuse the same isolated tenant and skip reinjection.
- If we are changing retrieval logic, evidence mapping, or indexing behavior, we must clearly note whether existing ingest remains valid.

### Comparison rules

- Compare one variable at a time.
- When testing retrieval changes:
  - keep QA model fixed
  - keep top-k fixed
  - keep tenant isolation fixed
  - keep sample fixed

### Minimum outputs per run

Each benchmark run should emit:
- `results_<sample>.jsonl`
- `aggregate_<sample>.json`
- `report_<sample>.md`

For diagnosis runs, also emit:
- final evidence rank stats
- gold rank diagnosis table
- gold rank diagnosis summary

## Acceptance Criteria

### Stage 1 success

`candidate_50` debug is considered complete when:
- every query can be classified as:
  - not in candidate union
  - in candidate union but dropped before selection
  - selected but ranked late
  - final-topk good but answer still bad
- unmapped evidence is explicitly visible
- per-candidate score path is inspectable without reading source code

### Stage 2 success

Provenance visibility is considered complete when:
- every final evidence item can be labeled by mapping state
- unmapped evidence no longer hides inside final output without explanation

### Stage 3 success

Same-dialog expansion is considered successful if:
- `same_dialog_near_hit` decreases materially
- official recall and official F1 improve without widening contamination risk
- ranking remains explainable in debug output

### Stage 4 success

Rerank precision changes are considered successful if:
- exact gold average rank improves
- late exact-hit buckets shrink
- strict miss does not grow

### Stage 5 success

List-coverage work is considered successful if:
- list-style questions show better answer completeness
- top-5 exact-hit-but-low-F1 bucket shrinks

## Non-Goals For This Phase

These are explicitly out of scope for the current stage:
- swapping to a larger embedding model just because scores are low
- increasing top-k blindly
- changing multiple benchmark variables at once
- replacing official F1 with judge accuracy

## Immediate Next Step

The next implementation task is:
- add `candidate_50` debug output to retrieval without changing retrieval behavior

After that, rerun `conv-26` under the same isolated tenant and regenerate:
- ranking diagnosis
- failure bucket counts
- representative samples by failure type

## Current Optimization Priority From Existing Data

Until fresh `candidate_50` data is regenerated in a fully reachable local environment, the current priority should follow the latest clean `conv-26` diagnosis from:
- `benchmark/suites/locomo/outputs/run_004_20260315_155757_conv-26_prompt_time_v2_judge/`

For core low-F1 queries (`L1-L4`, `official_f1 <= 0.25`):
- total low-F1 core queries: `78`
- `same_dialog_near_hit`: `31` (`39.7%`)
- late exact hit (`rank 6+`): `23` (`29.5%`)
- `strict_semantic_miss`: `4` (`5.1%`)
- `top5_hit_but_answer_or_aggregation_fail`: `19` (`24.4%`)

Grouped by failure side:
- retrieval-side issues:
  - `58 / 78`
  - `74.4%`
- QA-side aggregation issues:
  - `19 / 78`
  - `24.4%`

Current interpretation:
- the largest single opportunity is still `same_dialog_near_hit`
- the second opportunity is exact evidence ranking, not raw semantic recall
- pure strict semantic miss is currently a smaller bucket than both of the above

This means the next retrieval optimization order should be:
1. exact-turn and attribute-aware rerank
2. graph-cap and base-fill pressure reduction
3. same-dialog sibling expansion
4. list-question coverage and aggregation repair
5. strict semantic miss cleanup

This is why we should **not** start by changing embedding models or blindly increasing top-k.
