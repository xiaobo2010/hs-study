import asyncio
import json

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from app.ai import ratings
from app.ai.config import ai_settings
from app.ai.provider_crypto import encrypt_key
from app.db.engine import SessionLocal
from app.models.ai import AiModel, AiModelRating, AiProvider, AiRatingTarget, AiUsageLog
from app.models.user import User
from tests.conftest import auth_headers

BASE = "/api/v1/ai"
A = auth_headers(uid="rating-a", username="rating-a")
B = auth_headers(uid="rating-b", username="rating-b")
OWNER = auth_headers(uid="rating-owner", username="rating-owner", groups="admins")


@pytest.fixture
def rating_setup(client, monkeypatch):
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode())
    for headers in (A, B, OWNER):
        assert client.get("/api/v1/auth/session", headers=headers).status_code == 200

    async def seed():
        async with SessionLocal() as db:
            users = {row.authentik_uid: row.id for row in (await db.scalars(select(User))).all()}
            provider = AiProvider(
                name="rating-provider", base_url="https://rating.example/v1",
                key_encrypted=encrypt_key("synthetic-rating-key"), key_hint="synthetic",
            )
            db.add(provider)
            await db.flush()
            for name in ("rating-alias-a", "rating-alias-b"):
                db.add(AiModel(name=name, provider_id=provider.id, upstream_name="upstream-v1", rate=1))
            await db.commit()
            return users, provider.id

    users, provider_id = asyncio.run(seed())
    response = client.get(f"{BASE}/models", headers=A)
    assert response.status_code == 200, response.text
    info = response.json()["modelInfo"]
    target_id = info["rating-alias-a"]["ratingTargetId"]
    assert target_id == info["rating-alias-b"]["ratingTargetId"]
    return users, provider_id, target_id


def seed_usage(user_id, target_id, *, status="success", has_output=True, model="rating-alias-a"):
    async def seed():
        async with SessionLocal() as db:
            db.add(AiUsageLog(
                user_id=user_id, model=model, request_id="rating-usage",
                status=status, rating_target_id=target_id, has_output=has_output,
            ))
            await db.commit()
    asyncio.run(seed())


def test_rating_requires_real_output_and_never_falls_back_to_model_name(client, rating_setup):
    users, _, target_id = rating_setup
    path = f"{BASE}/rating-targets/{target_id}/rating"
    seed_usage(users["rating-a"], None)
    seed_usage(users["rating-a"], target_id, status="error")
    seed_usage(users["rating-a"], target_id, has_output=False)
    response = client.put(path, headers=A, json={"value": "like"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "rating_successful_usage_required"
    seed_usage(users["rating-a"], target_id)
    assert client.put(path, headers=A, json={"value": "like"}).status_code == 200
    assert client.put(path, headers=B, json={"value": "like"}).status_code == 403


def test_rating_upsert_aliases_user_isolation_and_withdrawal(client, rating_setup):
    users, _, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)
    seed_usage(users["rating-b"], target_id)
    path = f"{BASE}/rating-targets/{target_id}/rating"
    expected = {"targetId": target_id, "myRating": "like", "likes": 1, "dislikes": 0, "sample": 1}
    assert client.put(path, headers=A, json={"value": "like"}).json() == expected
    assert client.put(path, headers=A, json={"value": "like"}).json() == expected
    changed = client.put(path, headers=A, json={"value": "dislike"}).json()
    assert (changed["likes"], changed["dislikes"], changed["sample"]) == (0, 1, 1)
    assert client.put(path, headers=B, json={"value": "like"}).json()["sample"] == 2
    response = client.get(f"{BASE}/models", headers=A)
    assert response.headers["cache-control"] == "private, no-store"
    info = response.json()["modelInfo"]
    assert info["rating-alias-a"]["rating"] == info["rating-alias-b"]["rating"]
    assert info["rating-alias-a"]["rating"]["myRating"] == "dislike"
    assert client.delete(path, headers=A).status_code == 204
    assert client.delete(path, headers=A).status_code == 204
    remaining = client.get(f"{BASE}/models", headers=B).json()["modelInfo"]["rating-alias-a"]["rating"]
    assert (remaining["myRating"], remaining["sample"]) == ("like", 1)


def test_rebinding_never_inherits_votes_and_provider_rename_keeps_target(client, rating_setup):
    users, provider_id, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)
    path = f"{BASE}/rating-targets/{target_id}/rating"
    assert client.put(path, headers=A, json={"value": "like"}).status_code == 200
    renamed = client.patch(f"/api/v1/admin/ai/providers/{provider_id}", headers=OWNER, json={"name": "renamed"})
    assert renamed.status_code == 200
    info = client.get(f"{BASE}/models", headers=A).json()["modelInfo"]
    assert info["rating-alias-a"]["ratingTargetId"] == target_id

    async def rebind():
        async with SessionLocal() as db:
            row = (await db.scalars(select(AiModel).where(AiModel.name == "rating-alias-a"))).one()
            row.upstream_name = "upstream-v2"
            await db.commit()
    asyncio.run(rebind())
    info = client.get(f"{BASE}/models", headers=A).json()["modelInfo"]
    new_id = info["rating-alias-a"]["ratingTargetId"]
    assert new_id != target_id
    assert info["rating-alias-a"]["rating"]["sample"] == 0
    assert info["rating-alias-b"]["rating"]["sample"] == 1
    assert client.put(f"{BASE}/rating-targets/{new_id}/rating", headers=A, json={"value": "like"}).status_code == 403


def test_disabled_target_retains_history_and_allows_delete(client, rating_setup):
    users, provider_id, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)
    path = f"{BASE}/rating-targets/{target_id}/rating"
    assert client.put(path, headers=A, json={"value": "like"}).status_code == 200
    assert client.delete(f"/api/v1/admin/ai/providers/{provider_id}", headers=OWNER).status_code == 204
    assert client.put(path, headers=A, json={"value": "dislike"}).status_code == 409
    assert client.delete(path, headers=A).status_code == 204

    async def history():
        async with SessionLocal() as db:
            provider = await db.get(AiProvider, provider_id)
            assert provider is not None and not provider.enabled
            assert await db.get(AiRatingTarget, target_id) is not None
            assert await db.scalar(select(func.count()).select_from(AiUsageLog).where(
                AiUsageLog.rating_target_id == target_id
            )) == 1
    asyncio.run(history())


def test_rating_contract_rejects_spoofing_and_handles_unknown(client, rating_setup):
    _, _, target_id = rating_setup
    path = f"{BASE}/rating-targets/{target_id}/rating"
    for body in ({"value": "like", "user_id": 1}, {"value": 1}, {"value": "other"}):
        assert client.put(path, headers=A, json=body).status_code == 422
    assert client.put(path, json={"value": "like"}).status_code == 401
    assert client.put(f"{BASE}/rating-targets/9223372036854775807/rating", headers=A, json={"value": "like"}).status_code == 404
    assert client.delete(f"{BASE}/rating-targets/9223372036854775807/rating", headers=A).status_code == 404


def test_rating_concurrent_upserts_one_vote_per_user(client, rating_setup):
    users, _, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)

    async def scenario():
        async def vote(value):
            async with SessionLocal() as db:
                await ratings.put_rating(db, users["rating-a"], target_id, value)
        await asyncio.gather(vote("like"), vote("dislike"))
        async with SessionLocal() as db:
            count = await db.scalar(select(func.count()).select_from(AiModelRating).where(
                AiModelRating.target_id == target_id, AiModelRating.user_id == users["rating-a"],
            ))
            assert count == 1
    asyncio.run(scenario())


def test_rating_storage_failure_is_not_no_usage(client, rating_setup, monkeypatch):
    _, _, target_id = rating_setup

    async def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic database unavailable")

    monkeypatch.setattr(ratings, "put_rating", unavailable)
    response = client.put(f"{BASE}/rating-targets/{target_id}/rating", headers=A, json={"value": "like"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "rating_storage_unavailable"


def test_rating_rate_limit(client, rating_setup, monkeypatch):
    from app.ai import billing

    _, _, target_id = rating_setup

    async def limited(*args, **kwargs):
        return False

    monkeypatch.setattr(billing, "rate_limited", limited)
    assert client.put(f"{BASE}/rating-targets/{target_id}/rating", headers=A, json={"value": "like"}).status_code == 429


def test_rating_eligibility_survives_plan_downgrade(client, rating_setup):
    users, _, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)

    async def gate():
        async with SessionLocal() as db:
            for row in (await db.scalars(select(AiModel).where(
                AiModel.name.in_(("rating-alias-a", "rating-alias-b"))
            ))).all():
                row.min_plan = "ultra"
            await db.commit()

    asyncio.run(gate())
    path = f"{BASE}/rating-targets/{target_id}/rating"
    response = client.put(path, headers=A, json={"value": "like"})
    assert response.status_code == 200
    assert client.delete(path, headers=A).status_code == 204


def test_real_provider_execution_keeps_original_target_when_alias_rebinds(client, rating_setup, monkeypatch):
    import httpx

    from app.ai import providers

    users, _, original_id = rating_setup
    calls = []

    async def upstream(request):
        calls.append(json.loads(request.content)["model"])
        async with SessionLocal() as db:
            row = (await db.scalars(select(AiModel).where(AiModel.name == "rating-alias-a"))).one()
            row.upstream_name = "upstream-v2"
            row.rate = 10
            await db.commit()
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "synthetic successful answer"}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 1000, "total_tokens": 2000},
        })

    monkeypatch.setattr(providers, "_client", lambda candidate: httpx.AsyncClient(
        transport=httpx.MockTransport(upstream), base_url="https://provider.example/v1",
    ))
    response = client.post(f"{BASE}/chat/completions", headers=A, json={
        "model": "rating-alias-a", "max_tokens": 1000,
        "messages": [{"role": "user", "content": "hello"}],
    })
    assert response.status_code == 200, response.text
    assert calls == ["upstream-v1"]

    async def log():
        async with SessionLocal() as db:
            row = (await db.scalars(select(AiUsageLog).where(
                AiUsageLog.user_id == users["rating-a"], AiUsageLog.model == "rating-alias-a",
            ))).one()
            assert row.rating_target_id == original_id
            assert row.upstream_name_snapshot == "upstream-v1"
            assert row.rate_snapshot == 1
            assert row.has_output is True
            assert row.charged_units == 2
    asyncio.run(log())
    assert client.put(f"{BASE}/rating-targets/{original_id}/rating", headers=A, json={"value": "like"}).status_code == 200
    info = client.get(f"{BASE}/models", headers=A).json()["modelInfo"]
    new_id = info["rating-alias-a"]["ratingTargetId"]
    assert new_id != original_id
    assert info["rating-alias-a"]["rating"]["canRate"] is False
    assert info["rating-alias-b"]["rating"]["canRate"] is True


def test_legacy_env_model_is_not_eligible_and_stats_are_batched(client, monkeypatch):
    from sqlalchemy import event

    from app.db.engine import engine

    assert client.get(f"{BASE}/models", headers=A).status_code == 200
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "ai_model_ratings" in statement or "ai_usage_logs" in statement:
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        response = client.get(f"{BASE}/models", headers=A)
        info = response.json()["modelInfo"][ai_settings().default_model]
        assert info["ratingTargetId"] is None
        assert info["rating"]["canRate"] is False
        assert info["rating"]["reason"] == "channel_registration_required"
        assert not statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)


def test_rating_aggregates_are_batched_across_aliases(client, rating_setup):
    from sqlalchemy import event

    from app.db.engine import engine

    users, _, target_id = rating_setup
    seed_usage(users["rating-a"], target_id)
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "ai_model_ratings" in statement or "ai_usage_logs" in statement:
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        response = client.get(f"{BASE}/models", headers=A)
        assert response.status_code == 200
        info = response.json()["modelInfo"]
        assert info["rating-alias-a"]["rating"]["canRate"] is True
        assert info["rating-alias-b"]["rating"]["canRate"] is True
        assert len(statements) == 3
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
