import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.ai import billing, quota
from app.core import config
from app.core.deps import parse_groups
from app.db.engine import SessionLocal
from app.models import User
from app.models.ai import AiUsageLog
from app.models.profile import UserProfile
from tests.conftest import auth_headers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, []),
        ("", []),
        (" , | \t ", []),
        ("study-users,admins", ["study-users", "admins"]),
        ("study-users|admins", ["study-users", "admins"]),
        ("study-users|admins,study-premium", ["study-users", "admins", "study-premium"]),
        (" study-users | , admins ,| study-premium ", ["study-users", "admins", "study-premium"]),
    ],
)
def test_parse_group_delimiters(raw, expected):
    assert parse_groups(raw) == expected


@pytest.mark.parametrize("groups", ["study-users,admins", "study-users|admins",
                                    "study-users|admins,study-premium", " study-users | admins "])
def test_session_accepts_admin_group_delimiters(client, groups):
    response = client.get("/api/v1/auth/session", headers=auth_headers(groups=groups))
    assert response.status_code == 200
    assert response.json()["role"] == "owner"
    assert "admins" in response.json()["groups"]
    fuel = client.get("/api/v1/ai/quota", headers=auth_headers(groups=groups)).json()["fuel"]
    assert fuel["plan"] == "owner"
    assert fuel["unlimited"] is True


def test_existing_student_session_upgrades_without_losing_usage(client, monkeypatch):
    headers = auth_headers(username="XiaoBo2010")
    first = client.get("/api/v1/auth/session", headers=headers)
    assert first.status_code == 200
    assert first.json()["role"] == "student"
    user_id = first.json()["user"]["id"]
    sid = first.cookies.get(config.settings.cookie_name)
    assert sid

    async def record_usage():
        async with SessionLocal() as db:
            user = await db.get(User, user_id)
            assert (user.role, user.plan) == ("student", "free")
            principal = SimpleNamespace(user_id=user_id, plan=user.plan, api_key_id=None)
            assert await billing.settle(db, principal, "delimiter-upgrade-usage",
                                        model="test-model", status="ok", fixed_units=7) == 7

    asyncio.run(record_usage())
    upgraded_headers = auth_headers(username="XiaoBo2010", groups="study-users|admins")
    upgraded = client.get("/api/v1/auth/session", headers=upgraded_headers)
    assert upgraded.status_code == 200
    assert upgraded.json()["user"]["id"] == user_id
    assert upgraded.json()["role"] == "owner"
    assert upgraded.json()["groups"] == ["study-users", "admins"]
    assert upgraded.cookies.get(config.settings.cookie_name) == sid

    monkeypatch.setattr(config.settings, "trusted_header", False)
    session = client.get("/api/v1/auth/session")
    assert session.status_code == 200
    assert session.json()["role"] == "owner"
    assert session.json()["user"]["id"] == user_id
    fuel = client.get("/api/v1/ai/quota").json()["fuel"]
    assert (fuel["plan"], fuel["used"], fuel["limit"], fuel["unlimited"]) == ("owner", 7, 0, True)

    async def verify_persisted_identity_and_usage():
        async with SessionLocal() as db:
            user = await db.get(User, user_id)
            assert (user.role, user.plan) == ("owner", "owner")
            assert await db.scalar(select(func.count()).select_from(User)) == 1
            row = await quota._get_row(db, user_id, quota.period_now())
            assert row.used == 7
            logs = list(await db.scalars(select(AiUsageLog).where(AiUsageLog.user_id == user_id)))
            assert len(logs) == 1
            assert (logs[0].request_id, logs[0].units) == ("delimiter-upgrade-usage", 7)

    asyncio.run(verify_persisted_identity_and_usage())


@pytest.mark.parametrize("groups", ["study-users|superadmins", "study-users|admins-extra",
                                    "study-users|not-admins", "study-users|Admins"])
def test_similar_groups_do_not_grant_owner(client, groups):
    headers = auth_headers(groups=groups)
    response = client.get("/api/v1/auth/session", headers=headers)
    assert response.status_code == 200
    assert response.json()["role"] == "student"
    fuel = client.get("/api/v1/ai/quota", headers=headers).json()["fuel"]
    assert fuel["plan"] == "free"
    assert fuel["unlimited"] is False


@pytest.mark.parametrize("identity_name", ["XiaoBo2010", "admins", "owner"])
def test_username_and_nickname_do_not_grant_permissions(client, identity_name):
    headers = auth_headers(username=identity_name, name=identity_name, groups="study-users")
    first = client.get("/api/v1/auth/session", headers=headers)
    assert first.status_code == 200
    user_id = first.json()["user"]["id"]

    async def set_nickname():
        async with SessionLocal() as db:
            db.add(UserProfile(user_id=user_id, nickname=identity_name))
            await db.commit()

    asyncio.run(set_nickname())
    response = client.get("/api/v1/auth/session", headers=headers)
    assert response.status_code == 200
    assert response.json()["role"] == "student"
    assert response.json()["user"]["id"] == user_id
    fuel = client.get("/api/v1/ai/quota", headers=headers).json()["fuel"]
    assert fuel["plan"] == "free"
    assert fuel["unlimited"] is False
