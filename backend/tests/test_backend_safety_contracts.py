import asyncio
import time

from sqlalchemy import select, text

from app.ai import keys
from app.models.ai import AiUsageLog
from tests._ai_db import add_user, make_session, prepare


def test_delete_referenced_key_keeps_usage_and_rejects_credentials():
    async def scenario():
        engine, session = make_session()
        await prepare(engine)
        async with session() as db:
            await db.execute(text("PRAGMA foreign_keys=ON"))
            user = await add_user(db)
            created = await keys.create(db, user.id, "usage-key")
            db.add(AiUsageLog(
                user_id=user.id, api_key_id=created["id"], request_id="usage-request",
                model="test-model", status="success", units=1,
            ))
            await db.commit()
            await keys.delete_key(db, created["id"], user.id, False)
            row = (await db.scalars(select(AiUsageLog))).one()
            assert row.api_key_id is None
            assert row.units == 1
            assert await keys.list_for(db, user.id) == []
        await engine.dispose()

    asyncio.run(scenario())


def test_structured_key_error_preserves_code(client):
    response = client.get("/api/v1/ai/models", headers={"Authorization": "Bearer shj_invalid"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AI_API_KEY_INVALID"


def test_liveness_and_readiness_are_separate(client, monkeypatch):
    from app import workers
    from app.core import readiness

    monkeypatch.setattr(workers, "worker_health", lambda: {
        "running": True, "last_sweep_monotonic": time.monotonic(),
    })
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200

    async def down():
        return False

    monkeypatch.setattr(readiness, "database_ready", down)
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] is False
    assert client.get("/healthz").status_code == 200


def test_readiness_detects_stale_or_stopped_worker(client, monkeypatch):
    from app import workers

    monkeypatch.setattr(workers, "worker_health", lambda: {
        "running": True, "last_sweep_monotonic": time.monotonic() - 60,
    })
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"]["worker"] is False


def test_readiness_redis_failure_is_not_liveness_failure(client, monkeypatch):
    from app.core import readiness

    async def down():
        return False

    monkeypatch.setattr(readiness, "redis_ready", down)
    assert client.get("/readyz").status_code == 503
    assert client.get("/healthz").status_code == 200


def test_pending_idempotency_returns_409_without_reexecution(client, monkeypatch):
    from app.core import idempotency
    from app.core.idempotency import IdempotencyInProgress
    from tests.conftest import auth_headers

    async def pending(*args, **kwargs):
        raise IdempotencyInProgress("synthetic")

    monkeypatch.setattr(idempotency, "replay", pending)
    response = client.post("/api/v1/ai/chat/completions", headers={
        **auth_headers(), "Idempotency-Key": "pending-key",
    }, json={"messages": [{"role": "user", "content": "hello"}]})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "idempotency_in_progress"
    assert response.headers["retry-after"] == "2"


def test_idempotency_store_failure_is_503_not_unprotected_execution(client, monkeypatch):
    from app.core import idempotency
    from app.core.idempotency import IdempotencyUnavailable
    from tests.conftest import auth_headers

    async def unavailable(*args, **kwargs):
        raise IdempotencyUnavailable("synthetic")

    monkeypatch.setattr(idempotency, "replay", unavailable)
    response = client.post("/api/v1/ai/chat/completions", headers={
        **auth_headers(), "Idempotency-Key": "unavailable-key",
    }, json={"messages": [{"role": "user", "content": "hello"}]})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "idempotency_store_unavailable"
