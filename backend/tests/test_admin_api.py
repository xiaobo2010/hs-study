import asyncio
import hashlib

from sqlalchemy import select, update

from app.ai import quota
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.ai import AiQuota, AiUsageLog
from app.models.redeem import RedeemCode
from app.models.user import User
from tests.conftest import auth_headers

STUDENT = auth_headers()
PREMIUM = auth_headers(uid="uid-premium", username="premium", groups="study-users,study-premium")
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
OTHER = auth_headers(uid="uid-other", username="other", email="other@example.com")


def uid_of(uid):
    async def run():
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return asyncio.run(run())


def ensure_user(client, headers):
    assert client.get("/api/v1/ai/quota", headers=headers).status_code == 200
    return uid_of(headers["X-Authentik-Uid"])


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


def set_quota_used(user_id, used):
    async def run():
        async with SessionLocal() as db:
            await db.execute(
                update(AiQuota)
                .where(
                    AiQuota.user_id == user_id,
                    AiQuota.period == quota.period_now(),
                    AiQuota.kind == quota.KIND,
                )
                .values(used=used)
            )
            await db.commit()

    asyncio.run(run())


def seed_usage(entries):
    async def run():
        async with SessionLocal() as db:
            for user_id, endpoint, units in entries:
                db.add(
                    AiUsageLog(
                        user_id=user_id,
                        request_id="req",
                        model="gpt-4o-mini",
                        endpoint=endpoint,
                        status="success",
                        units=units,
                    )
                )
            await db.commit()

    asyncio.run(run())


def test_admin_requires_owner(client):
    assert client.get("/api/v1/admin/users", headers=STUDENT).status_code == 403
    assert (
        client.post(
            "/api/v1/admin/redeem-codes", headers=STUDENT, json={"grants": {"af": 1}}
        ).status_code
        == 403
    )
    assert client.get("/api/v1/admin/redeem-codes", headers=STUDENT).status_code == 403
    assert client.get("/api/v1/admin/usage/summary", headers=STUDENT).status_code == 403
    response = client.put(
        "/api/v1/admin/users/1/plan", headers=STUDENT, json={"plan": "premium"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "owner_required"


def test_mint_plaintext_only_in_post_response(client):
    created = mint(client, {"af": 10, "plan": "premium", "planDays": 7}, note="batch-1")
    code = created["code"]
    assert code.startswith("STAIRS-")
    parts = code.split("-")
    assert len(parts) == 3
    assert len(parts[1]) == 8 and len(parts[2]) == 8
    assert parts[1].isupper() and parts[2].isupper()
    assert created["codeHint"] == f"STAIRS-{parts[1]}…{code[-2:]}"
    assert created["grants"] == {"af": 10, "plan": "premium", "planDays": 7}
    assert created["maxUses"] == 1
    assert created["usedCount"] == 0
    assert created["enabled"] is True
    assert created["note"] == "batch-1"
    assert created["createdAt"]

    listing = client.get("/api/v1/admin/redeem-codes", headers=OWNER).json()
    assert len(listing["items"]) == 1
    item = listing["items"][0]
    assert "code" not in item
    assert item["codeHint"] == created["codeHint"]

    async def run():
        async with SessionLocal() as db:
            return await db.scalar(select(RedeemCode.code_hash))

    assert asyncio.run(run()) == hashlib.sha256(code.encode()).hexdigest()


def test_mint_validation(client):
    bad_plans = [
        {"grants": {}},
        {"grants": {"plan": "owner"}},
        {"grants": {"planDays": 30}},
        {"grants": {"af": -1}},
        {"grants": {"plan": "premium", "planDays": 0}},
        {"grants": {"af": 5}, "maxUses": 0},
        {"grants": {"af": 5}, "maxUses": 1001},
        {"grants": {"af": 5}, "expiresInDays": 0},
    ]
    for payload in bad_plans:
        response = client.post("/api/v1/admin/redeem-codes", headers=OWNER, json=payload)
        assert response.status_code == 422, payload


def test_patch_code_and_expires(client):
    created = mint(client, {"af": 10}, expires_in_days=2)
    assert created["expiresAt"]
    patched = client.patch(
        f"/api/v1/admin/redeem-codes/{created['id']}",
        headers=OWNER,
        json={"enabled": False, "note": "disabled"},
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert patched.json()["note"] == "disabled"

    missing = client.patch(
        "/api/v1/admin/redeem-codes/999999", headers=OWNER, json={"enabled": True}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "redeem_code_not_found"


def test_users_list_search_and_quota(client):
    student_id = ensure_user(client, STUDENT)
    premium_id = ensure_user(client, PREMIUM)
    created = mint(client, {"af": 100})
    assert (
        client.post(
            "/api/v1/sponsor/redeem", headers=STUDENT, json={"code": created["code"]}
        ).status_code
        == 200
    )

    listing = client.get("/api/v1/admin/users", headers=OWNER).json()
    assert listing["nextCursor"] is None
    by_id = {item["id"]: item for item in listing["items"]}
    student = by_id[student_id]
    assert student["groupPlan"] == "free"
    assert student["effectivePlan"] == "free"
    assert student["role"] == "student"
    assert student["quota"]["limit"] == ai_settings().monthly_af_free + 100
    assert student["quota"]["used"] == 0
    premium = by_id[premium_id]
    assert premium["groupPlan"] == "premium"
    assert premium["effectivePlan"] == "premium"
    assert premium["quota"]["limit"] == ai_settings().monthly_af_premium

    search = client.get("/api/v1/admin/users?q=uid-premium", headers=OWNER).json()
    assert [item["id"] for item in search["items"]] == [premium_id]

    page = client.get("/api/v1/admin/users?limit=1", headers=OWNER).json()
    assert len(page["items"]) == 1
    assert page["nextCursor"] == str(page["items"][0]["id"])
    second = client.get(
        f"/api/v1/admin/users?limit=1&cursor={page['nextCursor']}", headers=OWNER
    ).json()
    assert second["items"][0]["id"] > page["items"][0]["id"]


def test_user_detail(client):
    student_id = ensure_user(client, STUDENT)
    created = mint(client, {"plan": "premium", "planDays": 30})
    assert (
        client.post(
            "/api/v1/sponsor/redeem", headers=STUDENT, json={"code": created["code"]}
        ).status_code
        == 200
    )
    assert client.post("/api/v1/ai/keys", headers=STUDENT, json={"name": "laptop"}).status_code == 201
    seed_usage([(student_id, "chat", 4), (student_id, "chat", 6)])

    detail = client.get(f"/api/v1/admin/users/{student_id}", headers=OWNER).json()
    assert detail["groupPlan"] == "free"
    assert detail["effectivePlan"] == "premium"
    assert detail["fuel"]["plan"] == "premium"
    assert detail["fuel"]["limit"] == ai_settings().monthly_af_premium
    assert detail["usage"] == {"period": quota.period_now(), "calls": 2, "units": 10}
    assert detail["apiKeyCount"] == 1
    assert detail["storage"] == {"usedBytes": 0, "limitBytes": 10 * 1024 * 1024 * 1024}
    assert detail["grants"][0]["plan"] == "premium"
    assert detail["grants"][0]["source"] == "redeem"
    assert len(detail["redemptions"]) == 1
    assert detail["redemptions"][0]["codeHint"] == created["codeHint"]

    missing = client.get("/api/v1/admin/users/999999", headers=OWNER)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "user_not_found"


def test_quota_limit_and_reset(client):
    student_id = ensure_user(client, STUDENT)
    updated = client.put(
        f"/api/v1/admin/users/{student_id}/quota/limit", headers=OWNER, json={"limit": 42}
    )
    assert updated.status_code == 200
    assert updated.json()["limit"] == 42
    body = client.get("/api/v1/ai/quota", headers=STUDENT).json()["fuel"]
    assert body["limit"] == 42
    assert body["source"] == "override"

    set_quota_used(student_id, 7)
    reset = client.post(f"/api/v1/admin/users/{student_id}/quota/reset", headers=OWNER)
    assert reset.status_code == 200
    assert reset.json()["used"] == 0

    missing = client.put(
        "/api/v1/admin/users/999999/quota/limit", headers=OWNER, json={"limit": 1}
    )
    assert missing.status_code == 404


def test_manual_plan_override_and_revoke(client):
    student_id = ensure_user(client, STUDENT)
    upgraded = client.put(
        f"/api/v1/admin/users/{student_id}/plan",
        headers=OWNER,
        json={"plan": "premium", "expiresAt": None},
    )
    assert upgraded.status_code == 200
    assert upgraded.json()["effectivePlan"] == "premium"
    assert upgraded.json()["expiresAt"] is None
    body = client.get("/api/v1/ai/quota", headers=STUDENT).json()["fuel"]
    assert body["plan"] == "premium"

    revoked = client.put(
        f"/api/v1/admin/users/{student_id}/plan",
        headers=OWNER,
        json={"plan": "free", "expiresAt": None},
    )
    assert revoked.status_code == 200
    assert revoked.json()["effectivePlan"] == "free"
    assert client.get("/api/v1/ai/quota", headers=STUDENT).json()["fuel"]["plan"] == "free"

    owner_plan = client.put(
        f"/api/v1/admin/users/{student_id}/plan", headers=OWNER, json={"plan": "owner"}
    )
    assert owner_plan.status_code == 422
    assert owner_plan.json()["error"]["code"] == "invalid_plan"

    missing = client.put(
        "/api/v1/admin/users/999999/plan", headers=OWNER, json={"plan": "premium"}
    )
    assert missing.status_code == 404

    async def run():
        async with SessionLocal() as db:
            return await db.scalar(select(User.plan).where(User.id == student_id))

    assert asyncio.run(run()) == "free"


def test_usage_summary(client):
    student_id = ensure_user(client, STUDENT)
    other_id = ensure_user(client, OTHER)
    seed_usage(
        [
            (student_id, "chat", 10),
            (student_id, "chat", 5),
            (other_id, "ocr", 3),
        ]
    )
    summary = client.get("/api/v1/admin/usage/summary", headers=OWNER).json()
    assert summary["period"] == quota.period_now()
    assert summary["totals"] == {"calls": 3, "units": 18}
    by_endpoint = {row["endpoint"]: row for row in summary["byEndpoint"]}
    assert by_endpoint["chat"] == {"endpoint": "chat", "calls": 2, "units": 15}
    assert by_endpoint["ocr"] == {"endpoint": "ocr", "calls": 1, "units": 3}
    assert summary["topUsers"][0]["userId"] == student_id
    assert summary["topUsers"][0]["units"] == 15
    assert summary["topUsers"][1]["userId"] == other_id

    empty = client.get("/api/v1/admin/usage/summary?period=202001", headers=OWNER).json()
    assert empty["totals"] == {"calls": 0, "units": 0}
    assert empty["byEndpoint"] == []
    assert empty["topUsers"] == []

    bad = client.get("/api/v1/admin/usage/summary?period=nope", headers=OWNER)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_period"
