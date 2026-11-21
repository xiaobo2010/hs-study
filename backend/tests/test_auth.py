import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.deps import CurrentUser, require_owner, require_self
from app.db.engine import SessionLocal
from app.main import app
from app.models import User
from tests.conftest import auth_headers


def user_count() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (await db.execute(select(func.count()).select_from(User))).scalar_one()

    return asyncio.run(run())


def student() -> CurrentUser:
    return CurrentUser(
        id=2,
        authentik_uid="uid-2",
        username="s",
        email=None,
        name=None,
        role="student",
        groups=["study-users"],
    )


def owner() -> CurrentUser:
    return CurrentUser(
        id=1,
        authentik_uid="uid-1",
        username="o",
        email=None,
        name=None,
        role="owner",
        groups=["admins", "study-users"],
    )


def test_session_without_headers_returns_401(client: TestClient) -> None:
    response = client.get("/api/v1/auth/session")
    assert response.status_code == 401


def test_session_with_headers_creates_user_and_cookie(client: TestClient) -> None:
    response = client.get("/api/v1/auth/session", headers=auth_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["authentikUid"] == "uid-student"
    assert payload["role"] == "student"
    assert payload["groups"] == ["study-users"]
    assert response.cookies.get("sid")

    second = client.get("/api/v1/auth/session", headers=auth_headers())
    assert second.status_code == 200
    assert second.json()["user"]["id"] == payload["user"]["id"]
    assert response.cookies.get("sid") == second.cookies.get("sid")
    assert user_count() == 1


def test_session_upserts_changed_profile_fields_idempotently(client: TestClient) -> None:
    first = client.get("/api/v1/auth/session", headers=auth_headers())
    second = client.get(
        "/api/v1/auth/session",
        headers=auth_headers(username="renamed", name="Renamed", email="new@example.com"),
    )
    assert second.status_code == 200
    assert second.json()["user"]["id"] == first.json()["user"]["id"]
    assert second.json()["user"]["username"] == "renamed"
    assert user_count() == 1


def test_owner_role_comes_from_admins_group(client: TestClient) -> None:
    response = client.get("/api/v1/auth/session", headers=auth_headers(uid="uid-owner", groups="admins"))
    assert response.status_code == 200
    assert response.json()["role"] == "owner"
    assert asyncio.run(require_owner(owner())).is_owner

    with pytest.raises(HTTPException) as exc:
        asyncio.run(require_owner(student()))
    assert exc.value.status_code == 403


def test_require_self_blocks_other_student() -> None:
    assert asyncio.run(require_self(2, student())).id == 2
    assert asyncio.run(require_self(1, owner())).id == 1
    with pytest.raises(HTTPException) as exc:
        asyncio.run(require_self(99, student()))
    assert exc.value.status_code == 403


def test_session_rejects_unknown_when_headers_disabled(client: TestClient, monkeypatch) -> None:
    from app.core import config

    monkeypatch.setattr(config.settings, "trusted_header", False)
    response = client.get("/api/v1/auth/session", headers=auth_headers())
    assert response.status_code == 401
