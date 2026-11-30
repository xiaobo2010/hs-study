from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core import storage_quota
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import Asset, LibraryResource, ReviewTask, User, VocabState, Word
from app.models.asset_blob import AssetBlob
from app.routers import assets
from tests.conftest import auth_headers
from tests.test_today_jobs import make_user

TZ = ZoneInfo("Asia/Shanghai")
API = "/api/v1"
LIBRARY = "/api/v1/me/library"
STUDENT = auth_headers()


class _SpyUpload:
    def __init__(self, content: bytes, mime: str = "image/png", name: str = "page.png"):
        self.content = content
        self.content_type = mime
        self.filename = name
        self.calls: list[int] = []

    async def read(self, size: int = -1) -> bytes:
        self.calls.append(size)
        if size < 0:
            return self.content
        return self.content[:size]


def _run(coro):
    return asyncio.run(coro)


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return _run(run())


def _current_user(user_id: int, plan: str = "free") -> CurrentUser:
    return CurrentUser(
        id=user_id,
        authentik_uid="uid-student",
        username="student",
        email=None,
        name=None,
        role="student",
        groups=["study-users"],
        plan=plan,
    )


def _asset_count(sha256: str) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            rows = (
                await db.execute(select(Asset.id).where(Asset.sha256 == sha256))
            ).scalars().all()
            return len(rows)

    return _run(run())


def test_upload_reads_at_most_limit_plus_one(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(storage_quota, "max_upload_bytes", lambda plan: 8)
    upload = _SpyUpload(b"\x89PNG\r\n\x1a\n payload")
    with pytest.raises(HTTPException) as caught:
        _run(
            assets.upload_asset(
                file=upload,
                user=_current_user(1),
                db=None,
            )
        )
    assert caught.value.status_code == 413
    assert upload.calls == [9]


def test_asset_unique_conflict_classification():
    unique = IntegrityError(
        "insert",
        {},
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: assets.user_id, assets.sha256"
        ),
    )
    assert assets._is_asset_sha_conflict(unique)

    class _PgUnique(Exception):
        pgcode = "23505"

        def __str__(self) -> str:
            return 'duplicate key value violates unique constraint "uq_assets_user_sha256"'

    assert assets._is_asset_sha_conflict(IntegrityError("insert", {}, _PgUnique()))
    assert not assets._is_asset_sha_conflict(
        IntegrityError("insert", {}, Exception("NOT NULL constraint failed: assets.mime"))
    )


def test_concurrent_same_sha_upload_returns_existing(client):
    client.get(f"{API}/auth/session", headers=STUDENT)
    user = _current_user(_user_id())
    content = b"\x89PNG\r\n\x1a\n concurrent payload"

    async def run():
        async with SessionLocal() as first, SessionLocal() as second:
            return await asyncio.gather(
                assets.upload_asset(file=_SpyUpload(content), user=user, db=first),
                assets.upload_asset(file=_SpyUpload(content), user=user, db=second),
            )

    responses = _run(run())
    assert sorted(response.status_code for response in responses) == [200, 201]
    bodies = [json.loads(response.body) for response in responses]
    assert bodies[0]["id"] == bodies[1]["id"]
    assert _asset_count(bodies[0]["sha256"]) == 1

    async def blob_count() -> int:
        async with SessionLocal() as db:
            rows = (await db.execute(select(AssetBlob.asset_id))).scalars().all()
            return len(rows)

    assert _run(blob_count()) == 1


def test_trusted_header_login_write_is_throttled(client):
    client.get(f"{API}/auth/session", headers=STUDENT)
    user_id = _user_id()

    async def last_login() -> datetime | None:
        async with SessionLocal() as db:
            return await db.scalar(select(User.last_login_at).where(User.id == user_id))

    before = _run(last_login())
    response = client.get(f"{API}/me/storage", headers=STUDENT)
    assert response.status_code == 200
    assert _run(last_login()) == before


def test_trusted_header_role_plan_revocation_is_immediate(client):
    owner_headers = auth_headers(groups="admins,study-users")
    created = client.get(f"{API}/auth/session", headers=owner_headers)
    assert created.status_code == 200
    assert created.json()["role"] == "owner"
    assert client.get(f"{API}/me/storage", headers=owner_headers).json()["plan"] == "owner"

    revoked = auth_headers(uid="uid-student", username="student", groups="study-users")
    session = client.get(f"{API}/auth/session", headers=revoked)
    assert session.status_code == 200
    assert session.json()["role"] == "student"
    assert client.get(f"{API}/me/storage", headers=revoked).json()["plan"] == "free"
    user_id = _user_id()

    async def stored_role_plan() -> tuple[str, str]:
        async with SessionLocal() as db:
            row = await db.get(User, user_id)
            return row.role, row.plan

    assert _run(stored_role_plan()) == ("student", "free")


def _seed_library(user_id: int) -> dict[str, int]:
    base = datetime(2026, 11, 1, tzinfo=timezone.utc)

    async def run() -> dict[str, int]:
        rows = [
            LibraryResource(
                user_id=user_id,
                kind="courseware",
                title="课件",
                summary="课件摘要",
                status="ready",
                size_bytes=1,
                source_type="html",
                created_at=base,
                updated_at=base + timedelta(seconds=1),
            ),
            LibraryResource(
                user_id=user_id,
                kind="function_plot",
                title="函数图",
                summary="f(x): x",
                status="ready",
                size_bytes=2,
                source_type="manual",
                payload={"svg": "<svg/>"},
                created_at=base,
                updated_at=base + timedelta(seconds=2),
            ),
            LibraryResource(
                user_id=user_id,
                kind="calculation",
                title="计算",
                summary="1+1 = 2",
                status="ready",
                size_bytes=3,
                source_type="manual",
                payload={"expression": "1+1", "result": 2, "angleMode": "deg"},
                created_at=base,
                updated_at=base + timedelta(seconds=3),
            ),
            LibraryResource(
                user_id=user_id,
                kind="writing_practice",
                title="提纲练习",
                summary="练习",
                status="ready",
                size_bytes=4,
                source_type="manual",
                payload={"kind": "outline"},
                created_at=base,
                updated_at=base + timedelta(seconds=4),
            ),
        ]
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return {row.kind: row.id for row in rows}

    return _run(run())


def test_library_all_and_kind_filters_do_not_mislabel_resources(client):
    client.get(f"{API}/auth/session", headers=STUDENT)
    ids = _seed_library(_user_id())

    all_items = client.get(LIBRARY, headers=STUDENT).json()["items"]
    assert len(all_items) == len(ids)
    assert {item["kind"] for item in all_items} == set(ids)
    assert {item["id"] for item in all_items} == {
        f"{kind}:{row_id}" for kind, row_id in ids.items()
    }

    for kind, row_id in ids.items():
        response = client.get(f"{LIBRARY}?kind={kind}", headers=STUDENT)
        assert response.status_code == 200
        items = response.json()["items"]
        assert [item["id"] for item in items] == [f"{kind}:{row_id}"]
        assert all(item["kind"] == kind for item in items)

    practice = client.get(f"{LIBRARY}?kind=writing_practice", headers=STUDENT).json()["items"]
    assert practice[0]["purpose"] == "outline"


def test_library_cursor_pagination_covers_all_kinds_once(client):
    client.get(f"{API}/auth/session", headers=STUDENT)
    ids = _seed_library(_user_id())
    expected = {f"{kind}:{row_id}" for kind, row_id in ids.items()}

    seen: list[str] = []
    cursor = None
    for _ in range(len(ids) + 2):
        params = {"limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        body = client.get(LIBRARY, headers=STUDENT, params=params).json()
        seen.extend(item["id"] for item in body["items"])
        cursor = body["nextCursor"]
        if cursor is None:
            break

    assert len(seen) == len(expected)
    assert set(seen) == expected


def test_today_ignores_non_iso_vocab_and_groups_review_tasks(client):
    user = make_user(client, "uid-boundary-today")
    review_user = make_user(client, "uid-boundary-review")
    today = datetime.now(TZ).date()
    today_moment = datetime.combine(today, time(12), tzinfo=TZ).astimezone(timezone.utc)
    old_moment = datetime.combine(
        today - timedelta(days=61), time(12), tzinfo=TZ
    ).astimezone(timezone.utc)

    async def seed() -> None:
        async with SessionLocal() as db:
            words = [Word(headword=f"boundary-{index}") for index in range(6)]
            db.add_all(words)
            await db.flush()
            db.add_all(
                [
                    VocabState(
                        user_id=user.id,
                        word_id=words[0].id,
                        fsrs_state={"last_attempt_at": today_moment.isoformat()},
                    ),
                    VocabState(
                        user_id=user.id,
                        word_id=words[1].id,
                        fsrs_state={"last_attempt_at": old_moment.isoformat()},
                    ),
                    VocabState(
                        user_id=user.id,
                        word_id=words[2].id,
                        fsrs_state={"last_attempt_at": "now"},
                    ),
                    VocabState(
                        user_id=user.id,
                        word_id=words[3].id,
                        fsrs_state={"last_attempt_at": "2026-02-31T00:00:00"},
                    ),
                    VocabState(
                        user_id=user.id,
                        word_id=words[4].id,
                        fsrs_state={"last_attempt_at": 123},
                    ),
                    VocabState(
                        user_id=user.id,
                        word_id=words[5].id,
                        fsrs_state={"last_attempt_at": "bad"},
                    ),
                ]
            )
            db.add_all(
                [
                    ReviewTask(user_id=review_user.id, subject="math", status="pending"),
                    ReviewTask(user_id=review_user.id, subject="math", status="pending"),
                    ReviewTask(user_id=review_user.id, subject="math", status="done"),
                    ReviewTask(
                        user_id=review_user.id,
                        subject="english",
                        status="pending",
                        due_at=datetime.now(timezone.utc) + timedelta(days=1),
                    ),
                ]
            )
            await db.commit()

    _run(seed())
    headers = auth_headers(uid="uid-boundary-today", username="uid-boundary-today")
    body = client.get(f"{API}/today/tasks", headers=headers).json()

    assert body["activity"]["today"]["words"] == 1
    assert body["activity"]["total"]["words"] == 2

    review_headers = auth_headers(uid="uid-boundary-review", username="uid-boundary-review")
    review_body = client.get(f"{API}/today/tasks", headers=review_headers).json()
    tasks = {task["subject"]: task for task in review_body["tasks"]}
    assert tasks["math"]["count"] == 2
    assert "english" not in tasks
