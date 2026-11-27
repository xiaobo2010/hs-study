import asyncio
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, update

from app.ai import keys, quota
from app.ai.config import ai_settings
from app.core.deps import plan_from_groups
from app.core.memory_quota import limit_for
from app.db.engine import SessionLocal
from app.models.ai import AiModel, AiQuota
from app.models.redeem import UserPlanGrant
from app.models.user import User
from tests.conftest import auth_headers

BACKEND = Path(__file__).resolve().parents[1]

FREE = auth_headers()
ULTRA = auth_headers(uid="uid-student", username="student", groups="study-users,study-ultra")
OWNER = auth_headers(uid="uid-owner", username="owner", groups="admins,study-users")


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return asyncio.run(run())


def _quota_row(uid: str = "uid-student", kind: str = quota.KIND, period: str | None = None) -> AiQuota:
    async def run() -> AiQuota:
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


def _consume(user_id: int, plan: str, amount: int):
    async def run():
        async with SessionLocal() as db:
            return await quota.consume(db, user_id, plan, amount)

    return asyncio.run(run())


def _set_monthly_used(user_id: int, value: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            row = await quota._get_row(db, user_id, quota.period_now())
            row.used = value
            await db.commit()

    asyncio.run(run())


def _mint(client, grants: dict) -> str:
    response = client.post(
        "/api/v1/admin/redeem-codes", headers=OWNER, json={"grants": grants}
    )
    assert response.status_code == 201, response.text
    return response.json()["code"]


def test_public_plan_contract_three_tiers(client):
    plans = {item["key"]: item for item in client.get("/api/v1/account/plans").json()["plans"]}
    assert set(plans) == {"free", "premium", "ultra"}
    assert plans["ultra"]["monthlyAf"] == 6000
    assert plans["ultra"]["dailyAf"] == 400
    assert plans["ultra"]["storageMb"] == 20480
    assert plans["ultra"]["maxUploadMb"] == 50
    assert plans["ultra"]["memoryLimit"] == 10000
    assert plans["ultra"]["rateMultiplier"] == 5
    assert plans["premium"]["monthlyAf"] == 3000
    assert plans["premium"]["rateMultiplier"] == 3
    assert limit_for("ultra") == 10000
    assert ai_settings().rate_multiplier_for("ultra") == 5


def test_ultra_storage_limits(client):
    body = client.get("/api/v1/me/storage", headers=ULTRA).json()
    assert body["plan"] == "ultra"
    assert body["limitBytes"] == 20480 * 1024 * 1024
    assert body["maxUploadMb"] == 50


def test_group_mapping_uses_max_rank_and_never_grants_owner(monkeypatch):
    assert (
        plan_from_groups(["study-users", "study-ultra", "study-premium"], "student")
        == "ultra"
    )
    assert plan_from_groups(["study-ultra", "study-premium"], "student") == "ultra"
    monkeypatch.setattr(
        ai_settings(),
        "plan_group_map",
        '{"study-vip":"owner","study-bad":"enterprise"}',
    )
    assert plan_from_groups(["study-vip", "study-bad"], "student") == "free"


def test_ultra_sees_premium_and_ultra_gates_not_owner(client):
    async def seed() -> None:
        async with SessionLocal() as db:
            await db.execute(update(AiModel).values(enabled=False))
            db.add_all(
                [
                    AiModel(name="u-free", rate=1, enabled=True),
                    AiModel(name="u-premium", rate=1, min_plan="premium", enabled=True),
                    AiModel(name="u-ultra", rate=1, min_plan="ultra", enabled=True),
                    AiModel(name="u-owner", rate=1, min_plan="owner", enabled=True),
                ]
            )
            await db.commit()

    asyncio.run(seed())
    plans = {item["key"]: item for item in client.get("/api/v1/account/plans").json()["plans"]}
    assert plans["premium"]["models"] == ["u-free", "u-premium"]
    assert plans["ultra"]["models"] == ["u-free", "u-premium", "u-ultra"]


def test_group_upgrade_and_downgrade_sync_budget(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    assert _consume(user_id, "free", 30) == (True, 30, 500)

    upgraded = client.get("/api/v1/ai/quota", headers=ULTRA).json()["fuel"]
    assert upgraded["plan"] == "ultra"
    assert upgraded["limit"] == 6000
    assert upgraded["used"] == 30
    assert upgraded["daily"]["limit"] == 400
    assert upgraded["daily"]["used"] == 30

    _set_monthly_used(user_id, 700)
    downgraded = client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]
    assert downgraded["plan"] == "free"
    assert downgraded["limit"] == 500
    assert downgraded["used"] == 700
    assert downgraded["daily"]["limit"] == 50
    assert downgraded["daily"]["used"] == 30
    assert _consume(user_id, "free", 1) == (False, 700, 500)


def test_explicit_override_survives_plan_change(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    updated = client.put(
        f"/api/v1/admin/users/{user_id}/quota/limit",
        headers=OWNER,
        json={"limit": 777},
    )
    assert updated.status_code == 200

    client.get("/api/v1/ai/quota", headers=ULTRA)
    row = _quota_row()
    assert row.limit_count == 777


def test_admin_plan_change_syncs_budget(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    assert _consume(user_id, "free", 20) == (True, 20, 500)

    upgraded = client.put(
        f"/api/v1/admin/users/{user_id}/plan",
        headers=OWNER,
        json={"plan": "ultra"},
    )
    assert upgraded.status_code == 200
    assert upgraded.json()["effectivePlan"] == "ultra"
    row = _quota_row()
    assert (row.used, row.limit_count) == (20, 6000)

    downgraded = client.put(
        f"/api/v1/admin/users/{user_id}/plan",
        headers=OWNER,
        json={"plan": "free"},
    )
    assert downgraded.status_code == 200
    row = _quota_row()
    assert (row.used, row.limit_count) == (20, 500)


def test_api_token_uses_effective_grant_plan(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    code = _mint(client, {"plan": "ultra", "planDays": 30})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": code}).status_code == 200

    async def make_key() -> str:
        async with SessionLocal() as db:
            return (await keys.create(db, user_id, "grant-key"))["token"]

    token = asyncio.run(make_key())
    body = client.get(
        "/api/v1/ai/quota", headers={"Authorization": f"Bearer {token}"}
    ).json()["fuel"]
    assert body["plan"] == "ultra"
    assert body["limit"] == 6000
    assert body["daily"]["limit"] == 400


def _expire_grants(uid: str = "uid-student") -> None:
    async def run() -> None:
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


def _sync(user_id: int, before: str, after: str) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            await quota.sync_plan_budget(db, user_id, before, after)
            await db.commit()

    asyncio.run(run())


def _insert_legacy_row(user_id: int, used: int, limit: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            db.add(
                AiQuota(
                    user_id=user_id,
                    period=quota.period_now(),
                    kind=quota.KIND,
                    used=used,
                    limit_count=limit,
                    budget_source=None,
                    budget_plan=None,
                )
            )
            await db.commit()

    asyncio.run(run())


def test_default_rows_follow_grant_and_expiry(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    assert _consume(user_id, "free", 30) == (True, 30, 500)
    code = _mint(client, {"plan": "ultra", "planDays": 1})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": code}).status_code == 200

    upgraded = client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]
    assert upgraded["plan"] == "ultra"
    assert upgraded["limit"] == 6000
    assert upgraded["used"] == 30
    assert upgraded["daily"]["limit"] == 400
    assert upgraded["daily"]["used"] == 30
    row = _quota_row()
    assert (row.budget_source, row.budget_plan) == ("plan", "ultra")

    _expire_grants()
    expired = client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]
    assert expired["plan"] == "free"
    assert expired["limit"] == 500
    assert expired["used"] == 30
    assert expired["daily"]["limit"] == 50
    assert expired["daily"]["used"] == 30
    row = _quota_row()
    assert (row.budget_source, row.budget_plan) == ("plan", "free")
    daily = _quota_row(kind=quota.DAILY_KIND, period=quota.day_period_now())
    assert (daily.budget_source, daily.budget_plan) == ("plan", "free")


def test_session_and_api_key_follow_grant_expiry(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    code = _mint(client, {"plan": "ultra", "planDays": 1})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": code}).status_code == 200

    async def make_key() -> str:
        async with SessionLocal() as db:
            return (await keys.create(db, user_id, "expiry-key"))["token"]

    token = asyncio.run(make_key())
    _expire_grants()

    session_body = client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]
    assert session_body["plan"] == "free"
    assert session_body["limit"] == 500
    key_body = client.get(
        "/api/v1/ai/quota", headers={"Authorization": f"Bearer {token}"}
    ).json()["fuel"]
    assert key_body["plan"] == "free"
    assert key_body["limit"] == 500


def test_explicit_override_equal_to_old_default_stays_protected(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    updated = client.put(
        f"/api/v1/admin/users/{user_id}/quota/limit",
        headers=OWNER,
        json={"limit": 500},
    )
    assert updated.status_code == 200
    code = _mint(client, {"plan": "ultra", "planDays": 30})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": code}).status_code == 200

    row = _quota_row()
    assert row.limit_count == 500
    assert (row.budget_source, row.budget_plan) == ("override", None)
    assert client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]["limit"] == 500


def test_af_topup_survives_grant_expiry(client):
    code = _mint(client, {"af": 100})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": code}).status_code == 200
    grant = _mint(client, {"plan": "ultra", "planDays": 1})
    assert client.post("/api/v1/sponsor/redeem", headers=FREE, json={"code": grant}).status_code == 200
    _expire_grants()

    body = client.get("/api/v1/ai/quota", headers=FREE).json()["fuel"]
    assert body["plan"] == "free"
    assert body["limit"] == 600
    row = _quota_row()
    assert (row.budget_source, row.budget_plan) == ("override", None)


def test_legacy_null_rows_follow_known_transition_rules(client):
    client.get("/api/v1/ai/quota", headers=FREE)
    user_id = _user_id()
    _insert_legacy_row(user_id, used=12, limit=500)
    _sync(user_id, "free", "free")
    row = _quota_row()
    assert (row.budget_source, row.budget_plan) == (None, None)

    _sync(user_id, "free", "ultra")
    row = _quota_row()
    assert (row.limit_count, row.budget_source, row.budget_plan) == (6000, "plan", "ultra")

    async def reset_legacy() -> None:
        async with SessionLocal() as db:
            row = await quota._get_row(db, user_id, quota.period_now())
            row.limit_count = 777
            row.used = 12
            row.budget_source = None
            row.budget_plan = None
            await db.commit()

    asyncio.run(reset_legacy())
    _sync(user_id, "ultra", "free")
    row = _quota_row()
    assert (row.limit_count, row.budget_source, row.budget_plan) == (777, None, None)


def test_migration_adds_budget_provenance_columns(tmp_path):
    db_path = tmp_path / "budget_provenance.db"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
        "HS_TEST_DB": str(db_path),
    }

    def alembic(revision: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", revision],
            cwd=BACKEND,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr

    alembic("c4a7e1d9b260")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO users (authentik_uid, role, created_at) "
            "VALUES ('mig-budget', 'student', CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "INSERT INTO ai_quota (user_id, period, kind, used, limit_count) "
            "VALUES (1, '202611', 'af', 42, 500)"
        )
        conn.commit()
    finally:
        conn.close()

    alembic("head")
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT used, limit_count, budget_source, budget_plan FROM ai_quota"
        ).fetchone()
    finally:
        conn.close()
    assert row == (42, 500, None, None)
