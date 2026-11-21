import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.jobs import Job
from app.models.user import User
from tests.conftest import auth_headers

OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
STUDENT = auth_headers()


def ensure_owner(client):
    assert client.get("/api/v1/admin/users", headers=OWNER).status_code == 200

    async def run():
        async with SessionLocal() as db:
            return await db.scalar(select(User.id).where(User.authentik_uid == "uid-owner"))

    return asyncio.run(run())


def seed_jobs(user_id, done_at):
    async def run():
        async with SessionLocal() as db:
            db.add_all(
                [
                    Job(user_id=user_id, kind="math.variant_generate", status="pending"),
                    Job(user_id=user_id, kind="math.variant_generate", status="pending"),
                    Job(user_id=user_id, kind="writing.grade", status="running"),
                    Job(
                        user_id=user_id,
                        kind="math.variant_generate",
                        status="done",
                        updated_at=done_at,
                    ),
                    Job(user_id=user_id, kind="ocr", status="failed"),
                ]
            )
            await db.commit()

    asyncio.run(run())


def test_admin_status_snapshot(client):
    owner_pk = ensure_owner(client)
    done_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    seed_jobs(owner_pk, done_at)

    body = client.get("/api/v1/admin/status", headers=OWNER).json()
    assert body["version"]
    assert body["idempotencyStore"] == "memory"
    assert body["rateLimitStore"] == "memory"
    ai = body["ai"]
    assert ai["upstreamConfigured"] == bool(ai_settings().upstream_api_key)
    assert ai["defaultModel"] == ai_settings().default_model
    assert ai["ocrMode"] == ai_settings().ocr_mode
    assert ai["ocrEngine"] == "none"
    assert body["jobs"]["pending"] == 2
    assert body["jobs"]["running"] == 1
    assert body["jobs"]["done"] == 1
    assert body["jobs"]["failed"] == 1
    assert datetime.fromisoformat(body["jobs"]["lastDoneAt"]) == done_at


def test_admin_status_empty_jobs(client):
    body = client.get("/api/v1/admin/status", headers=OWNER).json()
    assert body["jobs"] == {
        "pending": 0,
        "running": 0,
        "done": 0,
        "failed": 0,
        "lastDoneAt": None,
    }


def test_admin_status_requires_owner(client):
    assert client.get("/api/v1/admin/status", headers=STUDENT).status_code == 403
    assert client.get("/api/v1/admin/status").status_code == 401
