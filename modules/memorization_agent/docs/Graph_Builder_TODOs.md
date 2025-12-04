# Graph Builder TODOs (video → memory graph)

This checklist expands the high-level plan into implementable tasks for the graph-building pipeline that turns raw video into the Memory graph schema defined in `modules/memory`.

## Baseline and scope
- **Schema contract:** Target TKG-Graph-v0.1 (`MediaSegment`, `Evidence`, `Entity`, `Event`, `Place`) with tenant scoping via `user_id[]`, `memory_domain`, `run_id`.
- **Pipeline surface:** `modules/memorization_agent/application/pipeline_steps.py` and `application/videograph_to_memory.py` remain the primary orchestration and mapping layers; new adapters should stay in `modules/memorization_agent/adapters`.
- **Artifacts:** Keep stage artifacts under `ops/` or `docs/fixes` conventions; persist `probe.json`, `shots.json`, `vision.json`, `audio.json`, `fusion.json`, `videograph.pkl` for replay.

## TODOs by stage

### 1) Ingestion & routing context
- [x] Add a **routing context builder** that derives `tenant_id`, `user_id[]`, `memory_domain`, `run_id`, and `trace_id` before any processing; expose as a pure function under `application/services/routing.py`.
- [x] Enforce propagation of routing headers (`X-Tenant-ID`, `X-Run-ID`, `X-User-ID`) through all Memory adapter calls; add a unit test to guard header presence.
- [x] Document the routing contract in `docs/04-Pipeline.md` with a short sequence diagram.

### 2) Media probing & temporal scaffolding
- [x] Implement a **probe + scene/shot detection adapter** (ffprobe + scenedetect) under `adapters/media_probe.py`, outputting normalized segments with `t_media_start/end`, `frame_rate`, and modality.
- [x] Emit `MediaSegment` backbone nodes and `NEXT_SEGMENT` edges ordered by time; add deterministic id generation keyed by `source_id` + offsets to avoid duplicates across retries.
- [x] Add a guardrail test fixture in `tests/unit` that builds the backbone from a synthetic two-clip video manifest.

### 3) Evidence extraction per modality
- [ ] Define modality-specific extractors:
  - vision: detectors for faces/objects/scenes/OCR; store algorithm metadata + confidence.
  - audio: ASR + diarization with per-speaker spans.
- [ ] Normalize outputs into immutable `Evidence` nodes with embeddings (when available) and attach to segments via `CONTAINS_EVIDENCE`.
- [ ] Introduce a minimal **evidence schema** in `schemas/` to standardize required fields and confidence thresholds; validate in unit tests.

### 4) Identity formation & co-reference hints
- [ ] Implement **entity clustering** utilities (face/voice/text) under `domain/identity.py` returning `Entity` nodes plus `BELONGS_TO_ENTITY` edges.
- [ ] Capture cross-modality co-reference proposals (voice↔face) as `pending_equivs` for Memory governance APIs; add JSON schema and round-trip test.
- [ ] Add a small deterministic fixture (two faces + one voice) verifying clustering + pending equivalence generation.

### 5) Event/Place synthesis & semantic edges
- [ ] Build an **event synthesizer** that fuses evidence into `Event` nodes with summaries, spans, and importance; place under `application/services/events.py`.
- [ ] Generate `SUMMARIZES` (event→segment), `INVOLVES` (event→entity), `OCCURS_AT` (event→place) edges with confidence gating.
- [ ] Add semantic transitions (`NEXT_EVENT`, `CO_OCCURS_WITH`, `CAUSES`, `SUPPORTED_BY`) behind feature flags; validate with property-based tests for acyclicity where required.

### 6) Batch graph upsert & governance
- [ ] Compose a **GraphUpsertRequest builder** in `application/services/graph_writer.py` that packages nodes/edges/pending equivalence with top-K and threshold filters.
- [ ] Ensure tenant headers and idempotency keys are attached to write calls; add retry/backoff policy in adapter with metrics.
- [ ] Create integration-style tests that mock `/graph/v0/upsert` and assert payload shape plus header propagation.

### 7) Observability, replay, and audit
- [ ] Add structured logging for each stage with consistent naming (`memorization.graph_builder.<stage>`), latency, and counts of nodes/edges.
- [ ] Persist intermediate artifacts to a run-scoped directory; provide a `ops/replay_graph_builder.py` helper to reload artifacts into the mapper for debugging.
- [ ] Export minimal Prometheus counters/histograms (stage duration, node/edge counts, upsert successes/failures) via the existing telemetry hook.

## Acceptance gates
- All new code paths must be covered by unit tests under `modules/memorization_agent/tests` (per root AGENTS.md testing mandate).
- Public entry points must be exported via module `__init__.py` and documented in `docs/04-Pipeline.md` or relevant README.
- No new cross-module imports beyond the allowed module boundaries; prefer adapters/services/domain layering per architecture mandates.
