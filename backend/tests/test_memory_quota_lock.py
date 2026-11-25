import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.core.memory_quota import lock_memory_quota
from app.services import memory_sync
from tests.conftest import auth_headers

MEMORIES = "/api/v1/memories"
MATERIALS = "/api/v1/chinese/materials"
STUDENT = auth_headers()
OWNER = auth_headers(uid="uid-owner", username="owner", groups="admins,study-users")


class _Dialect:
    def __init__(self, name: str):
        self.name = name


class _Bind:
    def __init__(self, name: str):
        self.dialect = _Dialect(name)


class _FakeSession:
    def __init__(self, dialect: str):
        self.bind = _Bind(dialect)
        self.statements: list[str] = []

    async def execute(self, statement):
        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))


def test_lock_helper_emits_for_update_on_postgresql():
    db = _FakeSession("postgresql")
    asyncio.run(lock_memory_quota(db, 7))
    assert len(db.statements) == 1
    assert "FOR UPDATE" in db.statements[0]


def test_lock_helper_is_noop_outside_postgresql():
    db = _FakeSession("sqlite")
    asyncio.run(lock_memory_quota(db, 7))
    assert db.statements == []


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def test_create_memory_locks_quota_before_count(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    calls: list[int] = []

    async def spy(db, user_id: int) -> None:
        calls.append(user_id)

    monkeypatch.setattr("app.routers.memory.lock_memory_quota", spy)
    response = client.post(
        MEMORIES,
        headers=STUDENT,
        json={"kind": "personal", "title": "锁", "content": "容量检查前加锁"},
    )
    assert response.status_code == 201, response.text
    assert len(calls) == 1


def test_owner_create_skips_quota_lock(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    calls: list[int] = []

    async def spy(db, user_id: int) -> None:
        calls.append(user_id)

    monkeypatch.setattr("app.routers.memory.lock_memory_quota", spy)
    response = client.post(
        MEMORIES,
        headers=OWNER,
        json={"kind": "personal", "title": "Owner", "content": "不限量不锁"},
    )
    assert response.status_code == 201, response.text
    assert calls == []


def test_material_sync_locks_before_source_lookup(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    events: list[str] = []
    original_load = memory_sync.load_source_memory

    async def spy_lock(db, user_id: int) -> None:
        events.append("lock")

    async def spy_load(db, user_id: int, source_type: str, source_id):
        events.append("load")
        return await original_load(db, user_id, source_type, source_id)

    monkeypatch.setattr(memory_sync, "lock_memory_quota", spy_lock)
    monkeypatch.setattr(memory_sync, "load_source_memory", spy_load)

    response = client.post(
        MATERIALS,
        headers=STUDENT,
        json={
            "kind": "quote",
            "title": "并发素材",
            "content": "先锁用户再查同步条目。",
            "themes": ["并发"],
            "angles": ["串行化"],
        },
    )
    assert response.status_code == 200, response.text
    assert events == ["lock", "load"]
