import asyncio

import pytest
from sqlalchemy import select

from app.core.deps import decode_header_value
from app.db.engine import SessionLocal
from app.models import User


def mojibake(value: str) -> str:
    return value.encode("utf-8").decode("latin-1")


def raw_utf8_headers(**overrides: str) -> dict[str, bytes]:
    """按 Authentik 的真实链路发送头：值是原始 UTF-8 字节。"""
    values = {
        "uid": "uid-student",
        "username": "student",
        "groups": "study-users",
        "email": "student@example.com",
        "name": "Student",
    }
    values.update(overrides)
    return {
        "X-Authentik-Uid": values["uid"].encode("utf-8"),
        "X-Authentik-Username": values["username"].encode("utf-8"),
        "X-Authentik-Email": values["email"].encode("utf-8"),
        "X-Authentik-Name": values["name"].encode("utf-8"),
        "X-Authentik-Groups": values["groups"].encode("utf-8"),
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", ""),
        ("XiaoBo2010", "XiaoBo2010"),
        ("student@example.com", "student@example.com"),
        (mojibake("江凌"), "江凌"),
        (mojibake("张三"), "张三"),
        ("江凌", "江凌"),
        ("æ±", "æ±"),
    ],
)
def test_decode_header_value(raw, expected):
    assert decode_header_value(raw) == expected


def test_session_restores_chinese_identity_from_latin1_headers(client):
    headers = raw_utf8_headers(username="江凌", name="江凌")
    response = client.get("/api/v1/auth/session", headers=headers)
    assert response.status_code == 200
    user = response.json()["user"]
    assert user["username"] == "江凌"
    assert user["name"] == "江凌"

    async def read_stored():
        async with SessionLocal() as db:
            row = (await db.execute(select(User))).scalar_one()
            return row.username, row.name

    assert asyncio.run(read_stored()) == ("江凌", "江凌")


def test_session_heals_previously_stored_mojibake(client):
    async def seed_garbled():
        async with SessionLocal() as db:
            db.add(
                User(
                    authentik_uid="uid-student",
                    username=mojibake("江凌"),
                    email="student@example.com",
                    name=mojibake("江凌"),
                    role="student",
                    plan="free",
                )
            )
            await db.commit()

    asyncio.run(seed_garbled())

    response = client.get(
        "/api/v1/auth/session",
        headers=raw_utf8_headers(username="江凌", name="江凌"),
    )
    assert response.status_code == 200
    assert response.json()["user"]["name"] == "江凌"

    async def read_stored():
        async with SessionLocal() as db:
            row = (await db.execute(select(User))).scalar_one()
            return row.username, row.name

    assert asyncio.run(read_stored()) == ("江凌", "江凌")


def test_chinese_group_names_are_decoded(client):
    headers = raw_utf8_headers(groups="study-users|高三一班")
    response = client.get("/api/v1/auth/session", headers=headers)
    assert response.status_code == 200
    assert response.json()["groups"] == ["study-users", "高三一班"]
    assert response.json()["role"] == "student"
