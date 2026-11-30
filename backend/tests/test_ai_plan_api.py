import asyncio

from sqlalchemy import select

from app.ai import gateway
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel
from app.models.user import User
from tests.conftest import auth_headers

FREE = auth_headers()
PREMIUM = auth_headers(uid="uid-premium", username="premium", groups="study-users,study-premium")
ULTRA = auth_headers(uid="uid-ultra", username="ultra", groups="study-users,study-ultra")
OWNER = auth_headers(uid="uid-owner", username="owner", groups="admins,study-users")


def _chat_body() -> dict:
    return {"messages": [{"role": "user", "content": "你好"}]}


def set_model_min_plan(name: str, min_plan: str | None) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            row = await db.scalar(select(AiModel).where(AiModel.name == name))
            assert row is not None, "startup seed must have created the model row"
            row.min_plan = min_plan
            await db.commit()

    asyncio.run(run())


def user_id_of(uid: str) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (await db.execute(select(User.id).where(User.authentik_uid == uid))).scalar_one()

    return asyncio.run(run())


def test_free_quota_shape(client):
    body = client.get("/api/v1/ai/quota", headers=FREE).json()
    fuel = body["fuel"]
    assert fuel["plan"] == "free"
    assert fuel["limit"] == ai_settings().monthly_af_free
    assert fuel["source"] == "plan_default"
    assert fuel["daily"]["limit"] == ai_settings().daily_af_free
    assert fuel["used"] == 0


def test_premium_group_maps_to_premium_plan(client):
    body = client.get("/api/v1/ai/quota", headers=PREMIUM).json()
    assert body["fuel"]["plan"] == "premium"
    assert body["fuel"]["limit"] == ai_settings().monthly_af_premium
    assert body["fuel"]["daily"]["limit"] == ai_settings().daily_af_premium

    owner = client.get("/api/v1/ai/quota", headers=OWNER).json()
    assert owner["fuel"]["plan"] == "owner"
    assert owner["fuel"]["limit"] == ai_settings().monthly_af_owner
    assert "daily" not in owner["fuel"]


def test_ultra_group_maps_to_ultra_plan(client):
    body = client.get("/api/v1/ai/quota", headers=ULTRA).json()
    assert body["fuel"]["plan"] == "ultra"
    assert body["fuel"]["limit"] == ai_settings().monthly_af_ultra
    assert body["fuel"]["daily"]["limit"] == ai_settings().daily_af_ultra


def test_pricing_endpoint(client):
    response = client.get("/api/v1/ai/pricing", headers=FREE)
    assert response.status_code == 200
    body = response.json()
    assert body["unit"] == "1 AF = ceil(total_tokens/1000 × rate)"
    assert body["defaultModel"] == ai_settings().default_model
    assert body["models"] == {ai_settings().default_model: 1.0}
    assert body["ocrFixedAf"] == ai_settings().af_ocr_fixed
    assert body["modelGate"] == ai_settings().model_gate


def test_chat_requires_plan_for_gated_model(client, monkeypatch):
    set_model_min_plan(ai_settings().default_model, "premium")

    denied = client.post(
        "/api/v1/ai/chat/completions",
        headers=FREE,
        json={**_chat_body(), "model": ai_settings().default_model},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "plan_required"

    async def fake_completion(payload, invocation=None):
        return {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 10}}

    monkeypatch.setattr(gateway.providers, "chat_completion", fake_completion)
    allowed = client.post(
        "/api/v1/ai/chat/completions",
        headers=PREMIUM,
        json={**_chat_body(), "model": ai_settings().default_model},
    )
    assert allowed.status_code == 200


def test_models_reports_gate(client):
    set_model_min_plan(ai_settings().default_model, "premium")
    body = client.get("/api/v1/ai/models", headers=FREE).json()
    assert body["modelGate"] == {ai_settings().default_model: "premium"}


def test_monthly_limit_zero_returns_429(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    target = user_id_of("uid-student")
    updated = client.put(
        f"/api/v1/ai/quota/{target}/limit", headers=OWNER, json={"limit_count": 0}
    )
    assert updated.status_code == 200
    denied = client.post("/api/v1/ai/chat/completions", headers=FREE, json=_chat_body())
    assert denied.status_code == 429
    assert denied.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"


def test_quota_admin_view_uses_target_plan(client):
    client.get("/api/v1/ai/quota", headers=PREMIUM)
    target = user_id_of("uid-premium")
    body = client.get(f"/api/v1/ai/quota/{target}", headers=OWNER).json()
    assert body["fuel"]["plan"] == "premium"
    assert body["fuel"]["limit"] == ai_settings().monthly_af_premium
