import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models.study import ContentItem, ReviewTask
from app.models.user import User
from app.models.writing import WritingMaterial
from app.routers.today import clear_today_cache
from tests.conftest import auth_headers

API = "/api/v1"
OWNER = auth_headers(uid="uid-contract-owner", username="contract-owner", groups="study-users,admins")
STUDENT = auth_headers(uid="uid-contract-student", username="contract-student")
ROUTE_USER = auth_headers(uid="uid-contract-route", username="contract-route")


def seed_variant() -> int:
    async def run():
        async with SessionLocal() as db:
            row = ContentItem(
                subject="math",
                kind="exercise",
                source_type="ai_generated",
                stem={"text": "1+1"},
                verification_status="pending",
            )
            db.add(row)
            await db.commit()
            return row.id

    return asyncio.run(run())


def seed_material(user_id: int) -> int:
    async def run():
        async with SessionLocal() as db:
            row = WritingMaterial(
                user_id=user_id,
                kind="essay",
                title="契约素材",
                content="正文",
                origin="ai",
                source="model",
                verification="unverified",
            )
            db.add(row)
            await db.commit()
            return row.id

    return asyncio.run(run())


def ensure_student(client: TestClient) -> int:
    assert client.get(f"{API}/ai/quota", headers=STUDENT).status_code == 200

    async def run():
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == "uid-contract-student"))
            ).scalar_one()

    return asyncio.run(run())


def test_variant_verification_contract(client: TestClient) -> None:
    item_id = seed_variant()

    verified = client.patch(
        f"{API}/admin/content/variants/{item_id}/verification",
        headers=OWNER,
        json={"status": "verified"},
    )
    assert verified.status_code == 200
    body = verified.json()
    assert set(body) == {"id", "verificationStatus"}
    assert body["id"] == item_id
    assert body["verificationStatus"] == "verified"

    invalid = client.patch(
        f"{API}/admin/content/variants/{item_id}/verification",
        headers=OWNER,
        json={"status": "rejected"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_status"

    missing = client.patch(
        f"{API}/admin/content/variants/999999/verification",
        headers=OWNER,
        json={"status": "failed"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "content_not_found"


def test_material_verification_contract(client: TestClient) -> None:
    uid = ensure_student(client)
    item_id = seed_material(uid)

    failed = client.patch(
        f"{API}/admin/content/materials/{item_id}/verification",
        headers=OWNER,
        json={"status": "failed", "note": "出处存疑"},
    )
    assert failed.status_code == 200
    body = failed.json()
    assert set(body) == {"id", "verification", "note"}
    assert body["id"] == item_id
    assert body["verification"] == "failed"
    assert body["note"] == "出处存疑"

    invalid = client.patch(
        f"{API}/admin/content/materials/{item_id}/verification",
        headers=OWNER,
        json={"status": "unverified"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_status"

    missing = client.patch(
        f"{API}/admin/content/materials/999999/verification",
        headers=OWNER,
        json={"status": "verified"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "content_not_found"


def test_english_writing_review_kind_in_registry() -> None:
    import app.workers as workers

    assert "english.writing_review" in workers._handlers
    assert "writing.review" not in workers._handlers


def test_today_math_task_route(client: TestClient) -> None:
    clear_today_cache()
    session = client.get(f"{API}/auth/session", headers=ROUTE_USER)
    assert session.status_code == 200
    user_id = session.json()["user"]["id"]

    async def seed():
        async with SessionLocal() as db:
            db.add(ReviewTask(user_id=user_id, subject="math", status="pending"))
            await db.commit()

    asyncio.run(seed())
    clear_today_cache()

    tasks = client.get(f"{API}/today/tasks", headers=ROUTE_USER).json()["tasks"]
    math_tasks = [task for task in tasks if task["subject"] == "math"]
    assert len(math_tasks) == 1
    assert math_tasks[0]["route"] == "/math/mistakes"
