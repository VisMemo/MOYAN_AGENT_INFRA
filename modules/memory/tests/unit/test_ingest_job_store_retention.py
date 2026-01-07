from __future__ import annotations

from typing import Any, Dict, List

import pytest


@pytest.mark.anyio
async def test_ingest_job_prune_payload_on_completed(tmp_path) -> None:
    from modules.memory.infra.async_ingest_job_store import AsyncIngestJobStore

    store = AsyncIngestJobStore({"sqlite_path": str(tmp_path / "ingest_jobs.db")})
    turns: List[Dict[str, Any]] = [{"turn_id": "t1", "role": "user", "content": "hi"}]
    record, created = await store.create_job(
        session_id="s1",
        commit_id="c1",
        tenant_id="tenant",
        api_key_id=None,
        request_id=None,
        turns=turns,
        user_tokens=["u"],
        base_turn_id=None,
        client_meta={"llm_api_key": "secret", "x": "y"},
        memory_domain="dialog",
        llm_policy="require",
    )
    assert created is True
    assert record.status == "RECEIVED"
    assert record.turns
    assert record.client_meta

    await store.update_status(record.job_id, status="COMPLETED")
    ok = await store.prune_payload(record.job_id)
    assert ok is True

    pruned = await store.get_job(record.job_id)
    assert pruned is not None
    assert pruned.status == "COMPLETED"
    assert pruned.turns == []
    assert pruned.stage2_marks == []
    assert pruned.stage2_pin_intents == []
    assert pruned.client_meta == {}


@pytest.mark.anyio
async def test_ingest_job_purge_removes_commit_index(tmp_path) -> None:
    from modules.memory.infra.async_ingest_job_store import AsyncIngestJobStore

    store = AsyncIngestJobStore({"sqlite_path": str(tmp_path / "ingest_jobs.db")})
    record, created = await store.create_job(
        session_id="s1",
        commit_id="c1",
        tenant_id="tenant",
        api_key_id=None,
        request_id=None,
        turns=[{"turn_id": "t1"}],
        user_tokens=["u"],
        base_turn_id=None,
        client_meta={},
        memory_domain="dialog",
        llm_policy="require",
    )
    assert created is True
    await store.update_status(record.job_id, status="COMPLETED")
    await store.prune_payload(record.job_id)

    purged = await store.purge_jobs(statuses=["COMPLETED"], older_than_iso="9999-12-31T00:00:00+00:00")
    assert purged == 1
    assert await store.get_job(record.job_id) is None

    # Commit idempotency index must also be removed; otherwise re-commit would break.
    record2, created2 = await store.create_job(
        session_id="s1",
        commit_id="c1",
        tenant_id="tenant",
        api_key_id=None,
        request_id=None,
        turns=[{"turn_id": "t2"}],
        user_tokens=["u"],
        base_turn_id=None,
        client_meta={},
        memory_domain="dialog",
        llm_policy="require",
    )
    assert created2 is True
    assert record2.job_id != record.job_id


@pytest.mark.anyio
async def test_ingest_job_failure_purge_skips_scheduled_retry(tmp_path) -> None:
    from modules.memory.infra.async_ingest_job_store import AsyncIngestJobStore

    store = AsyncIngestJobStore({"sqlite_path": str(tmp_path / "ingest_jobs.db")})
    record, created = await store.create_job(
        session_id="s1",
        commit_id=None,
        tenant_id="tenant",
        api_key_id=None,
        request_id=None,
        turns=[{"turn_id": "t1"}],
        user_tokens=["u"],
        base_turn_id=None,
        client_meta={},
        memory_domain="dialog",
        llm_policy="require",
    )
    assert created is True
    await store.update_status(record.job_id, status="STAGE3_FAILED", next_retry_at="2099-01-01T00:00:00+00:00")

    purged = await store.purge_jobs(
        statuses=["STAGE3_FAILED"],
        older_than_iso="9999-12-31T00:00:00+00:00",
        require_no_retry=True,
    )
    assert purged == 0
    assert await store.get_job(record.job_id) is not None

    # Once no retry is scheduled, GC is allowed to purge.
    await store.update_status(record.job_id, next_retry_at="")
    purged2 = await store.purge_jobs(
        statuses=["STAGE3_FAILED"],
        older_than_iso="9999-12-31T00:00:00+00:00",
        require_no_retry=True,
    )
    assert purged2 == 1
    assert await store.get_job(record.job_id) is None

