import asyncio
import os
import uuid

import pytest

from app.core import idempotency
from app.core.idempotency import (
    IdempotencyConflict,
    IdempotencyInProgress,
    IdempotencyUnavailable,
    RedisIdempotencyStore,
)


def run(coro):
    return asyncio.run(coro)


def test_concurrent_same_key_claims_once():
    async def scenario():
        return await asyncio.gather(
            idempotency.replay("scope", "key", {"q": 1}),
            idempotency.replay("scope", "key", {"q": 1}),
            return_exceptions=True,
        )

    results = run(scenario())
    assert sum(1 for item in results if item is None) == 1
    assert sum(isinstance(item, IdempotencyInProgress) for item in results) == 1


def test_completed_replays_and_mismatch_conflicts():
    async def scenario():
        assert await idempotency.replay("scope", "key", {"q": 1}) is None
        assert await idempotency.store("scope", "key", {"q": 1}, {"ok": True}) is True
        cached = await idempotency.replay("scope", "key", {"q": 1})
        with pytest.raises(IdempotencyConflict):
            await idempotency.replay("scope", "key", {"q": 2})
        return cached

    assert run(scenario()) == {"ok": True}


def test_pending_requires_matching_owner_to_complete():
    async def scenario():
        assert await idempotency.replay("scope", "key", {"q": 1}, owner="owner-a") is None
        assert await idempotency.store("scope", "key", {"q": 1}, {"ok": 1}, owner="owner-b") is False
        with pytest.raises(IdempotencyInProgress):
            await idempotency.replay("scope", "key", {"q": 1}, owner="owner-b")
        assert await idempotency.store("scope", "key", {"q": 1}, {"ok": 1}, owner="owner-a") is True
        return await idempotency.replay("scope", "key", {"q": 1}, owner="owner-c")

    assert run(scenario()) == {"ok": 1}


def test_failed_completion_leaves_claim_pending():
    async def scenario():
        await idempotency.replay("scope", "key", {"q": 1}, owner="owner-a")
        assert await idempotency.store("scope", "key", {"q": 1}, {"ok": 1}, owner="owner-b") is False
        with pytest.raises(IdempotencyInProgress):
            await idempotency.replay("scope", "key", {"q": 1})
        assert await idempotency.release("scope", "key", {"q": 1}, owner="owner-b") is False
        assert await idempotency.release("scope", "key", {"q": 1}, owner="owner-a") is True
        return await idempotency.replay("scope", "key", {"q": 1}, owner="owner-b")

    assert run(scenario()) is None


def test_pending_claim_expires_after_ttl(monkeypatch):
    monkeypatch.setattr(idempotency, "TTL_S", 0.05)

    async def scenario():
        assert await idempotency.replay("scope", "key", {"q": 1}) is None
        with pytest.raises(IdempotencyInProgress):
            await idempotency.replay("scope", "key", {"q": 1})
        await asyncio.sleep(0.08)
        return await idempotency.replay("scope", "key", {"q": 1})

    assert run(scenario()) is None


def test_request_owner_binding_is_scoped():
    assert idempotency.current_owner() is None
    token = idempotency.bind_request_owner()
    first = idempotency.current_owner()
    assert first
    idempotency.reset_request_owner(token)
    assert idempotency.current_owner() is None
    token = idempotency.bind_request_owner()
    assert idempotency.current_owner() != first
    idempotency.reset_request_owner(token)
    assert idempotency.current_owner() is None


def test_middleware_binds_owner_per_request():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.idempotency_middleware import IdempotencyMiddleware

    application = FastAPI()

    @application.get("/owner")
    async def owner():
        return {"owner": idempotency.current_owner()}

    application.add_middleware(IdempotencyMiddleware)
    with TestClient(application) as client:
        first = client.get("/owner").json()["owner"]
        second = client.get("/owner").json()["owner"]
    assert first
    assert second
    assert first != second


class _FailingRedis:
    async def eval(self, *args, **kwargs):
        raise ConnectionError("down")


def test_redis_store_fails_closed():
    store = RedisIdempotencyStore("redis://unused", client=_FailingRedis())

    async def scenario():
        with pytest.raises(IdempotencyUnavailable):
            await store.claim("scope", "key", "fp", "owner", 60)
        with pytest.raises(IdempotencyUnavailable):
            await store.complete("scope", "key", "fp", "owner", {"ok": 1}, 60)
        with pytest.raises(IdempotencyUnavailable):
            await store.release("scope", "key", "fp", "owner")

    run(scenario())


@pytest.mark.skipif(
    not os.environ.get("HS_REDIS_TEST_URL"), reason="HS_REDIS_TEST_URL not set"
)
def test_redis_store_roundtrip_against_real_service():
    store = RedisIdempotencyStore(os.environ["HS_REDIS_TEST_URL"])
    scope = f"atomic-{uuid.uuid4().hex}"

    async def scenario():
        try:
            assert await store.claim(scope, "k", "fp-1", "owner-a", 60) == ("claimed", None)
            assert await store.claim(scope, "k", "fp-2", "owner-b", 60) == ("mismatch", None)
            assert await store.claim(scope, "k", "fp-1", "owner-b", 60) == ("pending", None)
            assert await store.complete(scope, "k", "fp-1", "owner-b", {"ok": 1}, 60) is False
            assert await store.complete(scope, "k", "fp-1", "owner-a", {"ok": 1}, 60) is True
            assert await store.claim(scope, "k", "fp-1", "owner-c", 60) == ("completed", {"ok": 1})
            assert await store.claim(scope, "pending", "fp-3", "owner-a", 60) == ("claimed", None)
            assert await store.release(scope, "pending", "fp-3", "owner-b") is False
            assert await store.release(scope, "pending", "fp-3", "owner-a") is True
            assert await store.claim(scope, "pending", "fp-3", "owner-c", 60) == ("claimed", None)
        finally:
            await store.aclose()

    run(scenario())
