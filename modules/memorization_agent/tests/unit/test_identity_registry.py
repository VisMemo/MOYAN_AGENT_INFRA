from __future__ import annotations

import pytest

from modules.memorization_agent.adapters.sqlite_identity_registry import SqliteIdentityRegistry


@pytest.mark.unit
def test_identity_registry_merge_and_resolve(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)

    tenant = "t1"
    p_a = "person::t1::a"
    p_b = "person::t1::b"

    # before merge
    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_b)) == p_b

    asyncio_run(reg.merge(tenant_id=tenant, canonical_person_id=p_a, merged_person_id=p_b, reason="same"))
    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_b)) == p_a


@pytest.mark.unit
def test_identity_registry_rollback_restores(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)
    tenant = "t1"
    p_a = "person::t1::a"
    p_b = "person::t1::b"

    asyncio_run(reg.merge(tenant_id=tenant, canonical_person_id=p_a, merged_person_id=p_b, reason="same"))
    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_b)) == p_a
    asyncio_run(reg.rollback(tenant_id=tenant, merged_person_id=p_b, reason="oops"))
    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_b)) == p_b


@pytest.mark.unit
def test_identity_registry_chain_merge_resolves_to_latest(tmp_path):
    db = str(tmp_path / "id.db")
    reg = SqliteIdentityRegistry(db)

    tenant = "t1"
    p_a = "person::t1::a"
    p_b = "person::t1::b"
    p_c = "person::t1::c"

    asyncio_run(reg.merge(tenant_id=tenant, canonical_person_id=p_b, merged_person_id=p_a, reason="a->b"))
    asyncio_run(reg.merge(tenant_id=tenant, canonical_person_id=p_c, merged_person_id=p_b, reason="b->c"))

    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_a)) == p_c
    assert asyncio_run(reg.resolve_canonical(tenant_id=tenant, person_id=p_b)) == p_c


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)
