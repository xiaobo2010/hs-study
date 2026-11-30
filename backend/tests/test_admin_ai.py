import asyncio
import json
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel, AiProvider, AiUsageLog
from app.models.user import User
from tests.conftest import auth_headers

OWNER = auth_headers(uid="uid-ai-admin", username="ai-admin", groups="study-users,admins")
STUDENT = auth_headers()
BASE = "/api/v1/admin/ai"
PERIOD = datetime.now(timezone.utc).strftime("%Y%m")


def ensure_owner(client: TestClient) -> int:
    assert client.get(f"{BASE}/status", headers=OWNER).status_code == 200

    async def run() -> int:
        async with SessionLocal() as db:
            return await db.scalar(select(User.id).where(User.authentik_uid == "uid-ai-admin"))

    return asyncio.run(run())


@pytest.fixture()
def master_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(ai_settings(), "master_key", key)
    return key


def seed_usage(user_id: int, model: str, calls: int = 1, api_key_id: int | None = None) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            for index in range(calls):
                db.add(
                    AiUsageLog(
                        user_id=user_id,
                        api_key_id=api_key_id,
                        request_id=f"req-ai-admin-{api_key_id}-{index}",
                        model=model,
                        status="success",
                        latency_ms=100 + index,
                        units=3,
                        rate_snapshot=1.0,
                    )
                )
            await db.commit()

    asyncio.run(run())


def test_admin_ai_requires_owner(client: TestClient) -> None:
    assert client.get(f"{BASE}/overview", headers=STUDENT).status_code == 403
    assert client.get(f"{BASE}/models", headers=STUDENT).status_code == 403
    assert client.get(f"{BASE}/providers", headers=STUDENT).status_code == 403
    assert client.get(f"{BASE}/keys", headers=STUDENT).status_code == 403
    assert client.get(f"{BASE}/status").status_code == 401


def test_models_seeded_and_listed_with_usage(client: TestClient) -> None:
    owner_id = ensure_owner(client)
    assert client.get(f"{BASE}/status", headers=OWNER).json()["modelCount"] >= 1
    seed_usage(owner_id, ai_settings().default_model, calls=2)

    body = client.get(f"{BASE}/models", params={"period": PERIOD}, headers=OWNER).json()
    assert body["nextCursor"] is None
    seeded = next(row for row in body["items"] if row["name"] == ai_settings().default_model)
    assert seeded["enabled"] is True
    assert seeded["usage"] is not None
    assert seeded["usage"]["calls"] == 2
    assert seeded["usage"]["units"] == 6


def test_model_crud_and_gateway_rejects_disabled(client: TestClient, master_key: str) -> None:
    ensure_owner(client)
    name = "test-model-admin-ai"
    provider = client.post(
        f"{BASE}/providers",
        headers=OWNER,
        json={"name": "model-crud-provider", "baseUrl": "https://api.example.com/v1", "apiKey": "sk-test"},
    ).json()["provider"]

    created = client.post(
        f"{BASE}/models",
        headers=OWNER,
        json={
            "name": name,
            "rate": 2.5,
            "minPlan": "premium",
            "displayName": "测试模型",
            "providerId": provider["id"],
            "upstreamName": name,
        },
    )
    assert created.status_code == 201, created.text
    row = created.json()["model"]
    assert row["rate"] == 2.5
    assert row["minPlan"] == "premium"
    assert row["displayName"] == "测试模型"

    duplicate = client.post(
        f"{BASE}/models",
        headers=OWNER,
        json={
            "name": name,
            "rate": 1,
            "providerId": provider["id"],
            "upstreamName": "other-upstream",
        },
    )
    assert duplicate.status_code == 409

    patched = client.patch(
        f"{BASE}/models/{row['id']}", headers=OWNER, json={"rate": 3, "minPlan": None, "displayName": None}
    )
    assert patched.status_code == 200
    updated = patched.json()["model"]
    assert updated["rate"] == 3
    assert updated["minPlan"] is None
    assert updated["displayName"] is None

    empty_patch = client.patch(f"{BASE}/models/{row['id']}", headers=OWNER, json={})
    assert empty_patch.status_code == 422

    disabled = client.patch(f"{BASE}/models/{row['id']}", headers=OWNER, json={"enabled": False})
    assert disabled.status_code == 200

    blocked = client.post(
        "/api/v1/ai/chat/completions",
        headers=auth_headers(),
        json={"model": name, "messages": [{"role": "user", "content": "hi"}]},
    )
    assert blocked.status_code == 400
    assert b"AI_MODEL_NOT_ALLOWED" in blocked.content


def test_provider_requires_master_key(client: TestClient) -> None:
    ensure_owner(client)
    response = client.post(
        f"{BASE}/providers",
        headers=OWNER,
        json={"name": "no-key-provider", "baseUrl": "https://api.example.com/v1", "apiKey": "sk-plain"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_master_key_required"


def test_provider_crud_encrypts_key_and_hides_secret(client: TestClient, master_key: str) -> None:
    ensure_owner(client)
    plain = "sk-admin-ai-secret-value"

    created = client.post(
        f"{BASE}/providers",
        headers=OWNER,
        json={"name": "main-upstream", "baseUrl": "https://api.example.com/v1/", "apiKey": plain},
    )
    assert created.status_code == 201, created.text
    provider = created.json()["provider"]
    assert provider["baseUrlHost"] == "api.example.com"
    assert plain not in json.dumps(provider)
    assert provider["keyHint"].endswith(plain[-4:])

    async def stored() -> AiProvider:
        async with SessionLocal() as db:
            return await db.scalar(select(AiProvider).where(AiProvider.id == provider["id"]))

    row = asyncio.run(stored())
    assert row.key_encrypted != plain
    assert Fernet(master_key.encode("ascii")).decrypt(row.key_encrypted.encode("ascii")).decode() == plain
    assert row.base_url == "https://api.example.com/v1"

    duplicate = client.post(
        f"{BASE}/providers", headers=OWNER, json={"name": "main-upstream", "baseUrl": "https://x.example.com", "apiKey": "sk-2"}
    )
    assert duplicate.status_code == 409

    invalid_url = client.post(
        f"{BASE}/providers", headers=OWNER, json={"name": "bad-url", "baseUrl": "not-a-url", "apiKey": "sk-3"}
    )
    assert invalid_url.status_code == 422

    patched = client.patch(
        f"{BASE}/providers/{provider['id']}", headers=OWNER, json={"enabled": False, "priority": 5, "name": "backup"}
    )
    assert patched.status_code == 200
    assert patched.json()["provider"]["name"] == "backup"

    rotated = client.post(
        f"{BASE}/providers/{provider['id']}/key", headers=OWNER, json={"apiKey": "sk-new-rotated-value"}
    )
    assert rotated.status_code == 200
    assert rotated.json()["provider"]["keyHint"].endswith("alue")

    empty_patch = client.patch(f"{BASE}/providers/{provider['id']}", headers=OWNER, json={})
    assert empty_patch.status_code == 422

    deleted = client.delete(f"{BASE}/providers/{provider['id']}", headers=OWNER)
    assert deleted.status_code == 204
    assert client.get(f"{BASE}/providers", headers=OWNER).json()["items"] == []


def test_overview_aggregates_usage_and_latency(client: TestClient) -> None:
    owner_id = ensure_owner(client)
    seed_usage(owner_id, ai_settings().default_model, calls=12)

    body = client.get(f"{BASE}/overview", params={"period": PERIOD}, headers=OWNER).json()
    assert body["period"] == PERIOD
    assert body["totals"]["calls"] == 12
    assert body["totals"]["units"] == 36
    assert body["byModel"][0]["model"] == ai_settings().default_model
    assert body["byStatus"] == [{"status": "success", "calls": 12}]
    assert body["byErrorCode"] == []
    assert body["latency"] is not None
    assert body["latency"]["p50Ms"] >= 100

    empty = client.get(f"{BASE}/overview", params={"period": "200001"}, headers=OWNER).json()
    assert empty["totals"] == {"calls": 0, "units": 0}
    assert empty["latency"] is None

    invalid = client.get(f"{BASE}/overview", params={"period": "abc"}, headers=OWNER)
    assert invalid.status_code == 422


def test_keys_list_patch_and_revoke(client: TestClient) -> None:
    owner_id = ensure_owner(client)
    created = client.post("/api/v1/ai/keys", headers=OWNER, json={"name": "admin-ai-key"})
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]
    seed_usage(owner_id, ai_settings().default_model, calls=1, api_key_id=key_id)

    listed = client.get(f"{BASE}/keys", headers=OWNER).json()
    item = next(row for row in listed["items"] if row["id"] == key_id)
    assert item["userId"] == owner_id
    assert item["username"]
    assert item["keyHint"].startswith("shj_")
    assert item["usage"]["calls"] == 1

    filtered = client.get(f"{BASE}/keys", params={"userId": owner_id}, headers=OWNER).json()
    assert all(row["userId"] == owner_id for row in filtered["items"])

    patched = client.patch(f"{BASE}/keys/{key_id}", headers=OWNER, json={"enabled": False})
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False

    revoked = client.delete(f"{BASE}/keys/{key_id}", headers=OWNER)
    assert revoked.status_code == 204
    assert all(row["id"] != key_id for row in client.get(f"{BASE}/keys", headers=OWNER).json()["items"])


@pytest.mark.parametrize("configured", [True, False])
def test_status_reports_registry_and_slots(client: TestClient, monkeypatch, configured: bool) -> None:
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "synthetic-test-key" if configured else "")
    ensure_owner(client)
    body = client.get(f"{BASE}/status", headers=OWNER).json()
    assert body["modelCount"] >= 1
    assert body["providersEnabled"] == (1 if configured else 0)
    assert body["upstreamConfigured"] is configured
    assert body["rateLimitStore"] in ("memory", "redis")
    assert body["slots"]["limit"] >= 1
    assert body["slots"]["inUse"] == 0
    assert body["defaultModel"] == (ai_settings().default_model if configured else None)


def test_seed_models_is_idempotent(client: TestClient) -> None:
    ensure_owner(client)

    async def count() -> int:
        async with SessionLocal() as db:
            return len(list((await db.scalars(select(AiModel))).all()))

    def reseed() -> None:
        async def run() -> None:
            async with SessionLocal() as db:
                from app.ai import registry

                await registry.seed_models(db)

        asyncio.run(run())

    before = asyncio.run(count())
    reseed()
    assert asyncio.run(count()) == before
