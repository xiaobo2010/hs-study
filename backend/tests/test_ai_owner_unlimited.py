from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.ai import billing, quota
from app.ai.config import AiSettings, ai_settings
from app.models.ai import AiQuota, AiUsageLog
from tests._ai_db import add_user, make_session, prepare, run
from tests.conftest import auth_headers


def test_owner_default_is_unlimited():
    assert AiSettings.model_fields["monthly_af_owner"].default == 0


@pytest.mark.parametrize("explicit_limit", [None, 0, 1, 20000])
def test_owner_ignores_legacy_settings_and_exhausted_rows(monkeypatch, explicit_limit):
    monkeypatch.setattr(ai_settings(), "monthly_af_owner", 20000)
    monkeypatch.setattr(ai_settings(), "daily_af_owner", 1)

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, role="owner", plan="owner")
            user_id = user.id
            initial_used = 0 if explicit_limit is None else 25000
            if explicit_limit is not None:
                db.add(AiQuota(user_id=user_id, period=quota.period_now(), kind=quota.KIND,
                               used=initial_used, limit_count=explicit_limit))
            db.add(AiQuota(user_id=user_id, period=quota.day_period_now(), kind=quota.DAILY_KIND,
                           used=100, limit_count=1))
            await db.commit()

            assert quota.default_limit_for("owner") == 0
            assert quota.daily_limit_for("owner") == 0
            assert await quota.peek(db, user_id, "owner", 50000) == (True, initial_used, 0)
            assert await quota.consume(db, user_id, "owner", 50000) == (
                True, initial_used + 50000, 0
            )
            assert await quota.consume(db, user_id, "owner", 2) == (
                True, initial_used + 50002, 0
            )
            fuel = (await quota.snapshot(db, user_id, "owner"))["fuel"]
            assert fuel["unlimited"] is True
            assert fuel["limit"] == 0
            assert fuel["used"] == initial_used + 50002
            assert "daily" not in fuel
            row = await quota._get_row(db, user_id, quota.period_now())
            assert row.used == initial_used + 50002
        await engine.dispose()

    run(scenario())


@pytest.mark.parametrize("plan", ["free", "premium", "ultra"])
def test_non_owner_zero_limit_still_denies(plan):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, plan=plan)
            user_id = user.id
            await quota.set_user_limit(db, user_id, 0, plan)
            assert await quota.peek(db, user_id, plan) == (False, 0, 0)
            assert await quota.consume(db, user_id, plan, 1) == (False, 0, 0)
            assert (await quota.snapshot(db, user_id, plan))["fuel"]["unlimited"] is False
        await engine.dispose()

    run(scenario())


def test_owner_billing_keeps_quota_and_usage_log():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, role="owner", plan="owner")
            user_id = user.id
            await quota.set_user_limit(db, user_id, 0, "owner")
            principal = SimpleNamespace(user_id=user_id, plan="owner", api_key_id=None)
            units = await billing.settle(
                db, principal, "owner-unlimited-regression", model="test-model", status="ok",
                fixed_units=25000,
            )
            assert units == 25000
            assert (await quota.snapshot(db, user_id, "owner"))["fuel"]["used"] == 25000
            log = await db.scalar(select(AiUsageLog).where(AiUsageLog.user_id == user_id))
            assert log is not None
            assert log.units == 25000
        await engine.dispose()

    run(scenario())


def test_public_plans_exclude_owner(client):
    response = client.get("/api/v1/account/plans")
    assert response.status_code == 200
    assert [plan["key"] for plan in response.json()["plans"]] == ["free", "premium", "ultra"]


def test_owner_quota_api_reports_unlimited(client, monkeypatch):
    monkeypatch.setattr(ai_settings(), "monthly_af_owner", 20000)
    monkeypatch.setattr(ai_settings(), "daily_af_owner", 1)
    response = client.get("/api/v1/ai/quota", headers=auth_headers(groups="admins,study-users"))
    assert response.status_code == 200
    fuel = response.json()["fuel"]
    assert fuel["plan"] == "owner"
    assert fuel["unlimited"] is True
    assert fuel["limit"] == 0
    assert "daily" not in fuel
