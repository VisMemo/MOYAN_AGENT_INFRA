# PROCESS

## 2025-12-03 Cycle: Identify non-UI improvement priorities
- **Work**: Reframed `docs/memory_improvement_priorities.md` into a prioritized, action-oriented hardening plan (identity/tenancy, edge reliability, and operational runbooks/test coverage).
- **Rationale**: Clarifies the single biggest non-UI gap and provides concrete next steps teams can adopt for production readiness.
- **Tests**: Not run (documentation-only change).

## 2025-12-04 Cycle: Commit to a 4-week hardening plan
- **Work**: Added a dated 4-week delivery plan and “definition of done” for memory hardening (auth defaults, ingress templates, signed mutations, throttling, circuit breakers, runbooks, and auth-on integration tests).
- **Rationale**: Converts abstract priorities into time-bound deliverables with acceptance criteria so implementation can start without further planning cycles.
- **Tests**: Not run (documentation-only change).

## 2025-12-05 Cycle: Begin hardening implementation
- **Work**: Added a production config profile that enables token auth + per-tenant throttling, introduced FastAPI middleware for request-size caps and mutation rate limits, and published a hardened Nginx ingress template (TLS, CORS, per-token rate/connection guards).
- **Rationale**: Start delivering Week 1 hardening items by enforcing edge protections and providing a default production posture that teams can deploy without bespoke tuning.
- **Tests**: `python -m pytest modules/memory/tests/unit/test_api_limits.py -q`

## 2025-12-06 Cycle: Auth, signing, and breaker completion
- **Work**: Completed Week 2-3 hardening: added JWKS/JWT tenant claim enforcement, required signatures for mutations/admin/config writes, introduced per-tenant rate-limit configs, and layered search/timeline timeouts with circuit breakers. Updated configs/documentation and added targeted security tests.
- **Rationale**: Moves the memory service to a default-on secure posture for multi-tenant deployments, preventing unsigned writes and isolating noisy high-cost routes before they degrade the service.
- **Tests**: `python -m pytest modules/memory/tests/unit/test_api_auth_security.py -q`

## 2025-02-08 Cycle: Memorization Agent ingest triggers and CI smoke
- **Work**: Added `/ingest` async trigger + status in `modules/memorization_agent/api/server.py` for internal webhook use (default pipeline DAG, in-memory task state); added queue worker example `modules/memorization_agent/scripts/queue_worker_example.py` (replace fetch/ack/nack to wire Kafka/Redis/SQS) and enhanced watcher with backoff knobs; added CI/preprod smoke script `modules/memorization_agent/scripts/ci_ingest_smoke.sh` and updated `modules/memorization_agent/docs/08-Trigger_and_E2E_Plan.md` with fixed ingest acceptance flow.
- **Rationale**: Provide minimal non-public triggers for memorization_agent, make it easy to plug into queues, and enforce a repeatable ingest smoke test before releases without touching memory service APIs.
- **Tests**: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_api_ingest.py -q` (ingest/status flow with mocked pipeline); smoke script not run here (requires running ops server + Memory service).
