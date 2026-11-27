import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.ai import quota
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.ai import AiQuota
from app.models.redeem import RedeemCode, Redemption, UserPlanGrant
from app.models.user import User
from tests.conftest import auth_headers

STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other", email="other@example.com")
PREMIUM = auth_headers(uid="uid-premium", username="premium", groups="study-users,study-premium")
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")


def mint(client, grants, max_uses=1, expires_in_days=None, note=None):
    response = client.post(
        "/api/v1/admin/redeem-codes",
        headers=OWNER,
        json={
            "grants": grants,
            "maxUses": max_uses,
            "expiresInDays": expires_in_days,
            "note": note,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def redeem(client, code, headers=STUDENT, key=None):
    extra = {"Idempotency-Key": key} if key else {}
    return client.post(
        "/api/v1/sponsor/redeem", headers={**headers, **extra}, json={"code": code}
    )


def uid_of(uid):
    async def run():
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return asyncio.run(run())


def quota_row(uid, kind=quota.KIND, period=None):
    async def run():
        async with SessionLocal() as db:
            user_id = (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()
            return await db.scalar(
                select(AiQuota).where(
                    AiQuota.user_id == user_id,
                    AiQuota.period == (period or quota.period_now()),
                    AiQuota.kind == kind,
                )
            )

    return asyncio.run(run())


def code_row(code_id):
    async def run():
        async with SessionLocal() as db:
            return await db.get(RedeemCode, code_id)

    return asyncio.run(run())


def set_code(code_id, **values):
    async def run():
        async with SessionLocal() as db:
            await db.execute(update(RedeemCode).where(RedeemCode.id == code_id).values(**values))
            await db.commit()

    asyncio.run(run())


def expire_grants(uid):
    async def run():
        async with SessionLocal() as db:
            user_id = (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()
            await db.execute(
                update(UserPlanGrant)
                .where(UserPlanGrant.user_id == user_id)
                .values(expires_at=datetime.now(timezone.utc) - timedelta(days=1))
            )
            await db.commit()

    asyncio.run(run())


def fuel(client, headers=STUDENT):
    return client.get("/api/v1/ai/quota", headers=headers).json()["fuel"]


def test_redeem_af_topup(client):
    minted = mint(client, {"af": 100})
    response = redeem(client, minted["code"])
    assert response.status_code == 200
    assert response.json() == {"granted": {"af": 100}}

    body = fuel(client)
    assert body["limit"] == ai_settings().monthly_af_free + 100
    assert body["source"] == "override"
    assert body["used"] == 0


def test_redeem_plan_upgrades_and_expiry_falls_back(client):
    minted = mint(client, {"plan": "premium", "planDays": 30})
    response = redeem(client, minted["code"])
    assert response.status_code == 200
    granted = response.json()["granted"]
    assert granted["plan"] == "premium"
    assert granted["planExpiresAt"]

    body = fuel(client)
    assert body["plan"] == "premium"
    assert body["limit"] == ai_settings().monthly_af_premium
    assert body["daily"]["limit"] == ai_settings().daily_af_premium

    status = client.get("/api/v1/sponsor/status", headers=STUDENT).json()
    assert status["groupPlan"] == "free"
    assert status["effectivePlan"] == "premium"
    assert status["grant"]["plan"] == "premium"
    assert status["grant"]["source"] == "redeem"
    assert status["fuel"]["plan"] == "premium"
    assert len(status["redeemHistory"]) == 1
    assert status["redeemHistory"][0]["codeHint"] == minted["codeHint"]
    assert status["redeemHistory"][0]["granted"]["plan"] == "premium"

    expire_grants("uid-student")
    assert fuel(client)["plan"] == "free"
    status = client.get("/api/v1/sponsor/status", headers=STUDENT).json()
    assert status["effectivePlan"] == "free"
    assert status["grant"] is None


def test_redeem_invalid_code(client):
    response = redeem(client, "STAIRS-NOPE-NOPE")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "redeem_invalid_code"


def test_redeem_disabled_code(client):
    minted = mint(client, {"af": 10})
    patched = client.patch(
        f"/api/v1/admin/redeem-codes/{minted['id']}",
        headers=OWNER,
        json={"enabled": False},
    )
    assert patched.status_code == 200
    response = redeem(client, minted["code"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "redeem_code_disabled"
    assert code_row(minted["id"]).used_count == 0


def test_redeem_expired_code(client):
    minted = mint(client, {"af": 10}, expires_in_days=1)
    set_code(minted["id"], expires_at=datetime.now(timezone.utc) - timedelta(days=1))
    response = redeem(client, minted["code"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "redeem_code_expired"
    assert code_row(minted["id"]).used_count == 0


def test_redeem_exhausted_code(client):
    minted = mint(client, {"af": 10}, max_uses=1)
    assert redeem(client, minted["code"]).status_code == 200
    response = redeem(client, minted["code"], headers=OTHER)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "redeem_code_exhausted"
    assert code_row(minted["id"]).used_count == 1


def test_redeem_same_user_once_per_code(client):
    minted = mint(client, {"af": 10}, max_uses=5)
    assert redeem(client, minted["code"]).status_code == 200
    response = redeem(client, minted["code"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "redeem_already_used"
    assert code_row(minted["id"]).used_count == 1
    assert quota_row("uid-student").limit_count == ai_settings().monthly_af_free + 10

    async def run():
        async with SessionLocal() as db:
            return len((await db.execute(select(Redemption))).scalars().all())

    assert asyncio.run(run()) == 1


def test_multi_use_code_second_user(client):
    minted = mint(client, {"af": 10}, max_uses=2)
    assert redeem(client, minted["code"]).status_code == 200
    assert redeem(client, minted["code"], headers=OTHER).status_code == 200
    assert code_row(minted["id"]).used_count == 2
    third = auth_headers(uid="uid-third", username="third", email="third@example.com")
    response = redeem(client, minted["code"], headers=third)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "redeem_code_exhausted"


def test_redeem_idempotent_replay(client):
    minted = mint(client, {"af": 50})
    first = redeem(client, minted["code"], key="key-1")
    second = redeem(client, minted["code"], key="key-1")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json() == {"granted": {"af": 50}}
    assert quota_row("uid-student").limit_count == ai_settings().monthly_af_free + 50
    assert code_row(minted["id"]).used_count == 1

    conflict = redeem(client, "STAIRS-OTHER-CODE0", key="key-1")
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"


def test_plan_grant_lifts_daily_budget(client):
    minted = mint(client, {"plan": "premium", "planDays": 3})
    assert redeem(client, minted["code"]).status_code == 200
    body = fuel(client)
    assert body["daily"]["limit"] == ai_settings().daily_af_premium
    assert body["plan"] == "premium"


def test_ultra_plan_grant_lifts_budget(client):
    minted = mint(client, {"plan": "ultra", "planDays": 30})
    response = redeem(client, minted["code"])
    assert response.status_code == 200
    assert response.json()["granted"]["plan"] == "ultra"
    body = fuel(client)
    assert body["plan"] == "ultra"
    assert body["limit"] == ai_settings().monthly_af_ultra
    assert body["daily"]["limit"] == ai_settings().daily_af_ultra


def test_combined_af_and_plan_keep_topup_after_plan_sync(client):
    minted = mint(client, {"af": 100, "plan": "ultra", "planDays": 30})
    response = redeem(client, minted["code"])
    assert response.status_code == 200
    granted = response.json()["granted"]
    assert granted["af"] == 100
    assert granted["plan"] == "ultra"
    row = quota_row("uid-student")
    assert row.limit_count == ai_settings().monthly_af_ultra + 100
    assert row.used == 0
    daily = quota_row("uid-student", quota.DAILY_KIND, quota.day_period_now())
    assert daily.limit_count == ai_settings().daily_af_ultra


def test_af_topup_before_plan_grant_is_preserved(client):
    first = mint(client, {"af": 50})
    assert redeem(client, first["code"]).status_code == 200
    second = mint(client, {"plan": "ultra", "planDays": 30})
    assert redeem(client, second["code"]).status_code == 200
    row = quota_row("uid-student")
    assert row.limit_count == ai_settings().monthly_af_free + 50
