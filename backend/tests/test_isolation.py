import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.deps import CurrentUser, apply_user_scope
from app.db.engine import SessionLocal
from app.main import app
from app.models import Attempt, Job, WritingWork
from tests.conftest import auth_headers


def as_user(uid: str, username: str) -> CurrentUser:
    client = TestClient(app)
    response = client.get(
        "/api/v1/auth/session",
        headers=auth_headers(uid=uid, username=username, email=f"{username}@example.com"),
    )
    assert response.status_code == 200
    data = response.json()["user"]
    return CurrentUser(
        id=data["id"],
        authentik_uid=data["authentikUid"],
        username=data["username"],
        email=data["email"],
        name=data["name"],
        role=data["role"],
        groups=["study-users"],
    )


def seed(user_a: int, user_b: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            db.add_all(
                [
                    Attempt(user_id=user_a, raw_answer={"text": "a"}, correct=False, error_tags=["x"]),
                    Attempt(user_id=user_b, raw_answer={"text": "b"}, correct=False, error_tags=["y"]),
                    WritingWork(user_id=user_a, subject="chinese", work_type="composition", title="A work"),
                    WritingWork(user_id=user_b, subject="chinese", work_type="composition", title="B work"),
                    Job(user_id=user_a, kind="math.diagnose", params={}, status="pending"),
                    Job(user_id=user_b, kind="math.diagnose", params={}, status="pending"),
                ]
            )
            await db.commit()

    asyncio.run(run())


def test_apply_user_scope_filters_rows() -> None:
    user_a = as_user("uid-a", "a")
    user_b = as_user("uid-b", "b")
    seed(user_a.id, user_b.id)

    async def run() -> list[Attempt]:
        async with SessionLocal() as db:
            stmt = apply_user_scope(select(Attempt), Attempt, user_a)
            return list((await db.execute(stmt)).scalars().all())

    rows = asyncio.run(run())
    assert len(rows) == 1
    assert rows[0].user_id == user_a.id
    assert rows[0].raw_answer == {"text": "a"}


def test_works_endpoint_isolates_users() -> None:
    user_a = as_user("uid-a", "a")
    user_b = as_user("uid-b", "b")
    seed(user_a.id, user_b.id)

    client_a = TestClient(app)
    headers_a = auth_headers(uid="uid-a", username="a")
    works = client_a.get("/api/v1/chinese/works", headers=headers_a)
    assert works.status_code == 200
    titles = [item["title"] for item in works.json()]
    assert titles == ["A work"]

    client_b = TestClient(app)
    headers_b = auth_headers(uid="uid-b", username="b")
    works_b = client_b.get("/api/v1/chinese/works", headers=headers_b)
    assert [item["title"] for item in works_b.json()] == ["B work"]


def test_job_endpoint_hides_other_users_job() -> None:
    user_a = as_user("uid-a", "a")
    user_b = as_user("uid-b", "b")
    seed(user_a.id, user_b.id)

    async def job_ids() -> tuple[int, int]:
        async with SessionLocal() as db:
            rows = (await db.execute(select(Job).order_by(Job.id))).scalars().all()
            return rows[0].id, rows[1].id

    job_a, job_b = asyncio.run(job_ids())
    client_a = TestClient(app)
    headers_a = auth_headers(uid="uid-a", username="a")
    assert client_a.get(f"/api/v1/jobs/{job_a}", headers=headers_a).status_code == 200
    assert client_a.get(f"/api/v1/jobs/{job_b}", headers=headers_a).status_code == 404


def test_apply_user_scope_requires_user_id_column() -> None:
    with pytest.raises(ValueError):
        apply_user_scope(select(Job), object, as_user("uid-c", "c"))
