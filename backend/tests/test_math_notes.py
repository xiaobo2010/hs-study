import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import Job, KnowledgePoint, MathNote, MemoryChunk, MemoryItem, User
from tests.conftest import auth_headers

API = "/api/v1/math/notes"
MEM_API = "/api/v1/memories"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


@pytest.fixture(autouse=True)
def seed_knowledge_points():
    async def run() -> None:
        async with SessionLocal() as db:
            db.add(KnowledgePoint(subject="math", code="MATH-DER-01", name="导数与极值"))
            db.add(KnowledgePoint(subject="math", code="MATH-TRI-02", name="正弦定理"))
            await db.commit()

    asyncio.run(run())


def note_payload(**overrides) -> dict:
    base = {
        "knowledgeCode": "MATH-DER-01",
        "title": "极值判定笔记",
        "content": "定理：若 f'(x₀)=0 且 f' 在 x₀ 两侧变号，则 x₀ 为极值点。适用条件：函数可导。",
    }
    base.update(overrides)
    return base


def db_run(coro):
    return asyncio.run(coro)


def load_note(note_id: int) -> MathNote | None:
    async def run():
        async with SessionLocal() as db:
            return await db.get(MathNote, note_id)

    return db_run(run())


def load_source_memory(source_id: int, user_id: int | None = None) -> MemoryItem | None:
    async def run():
        async with SessionLocal() as db:
            stmt = select(MemoryItem).where(
                MemoryItem.source_type == "math_note",
                MemoryItem.source_id == str(source_id),
            )
            if user_id is not None:
                stmt = stmt.where(MemoryItem.user_id == user_id)
            return (await db.execute(stmt)).scalar_one_or_none()

    return db_run(run())


def student_id() -> int:
    async def run():
        async with SessionLocal() as db:
            return (
                await db.scalars(select(User).where(User.authentik_uid == "uid-student"))
            ).one().id

    return db_run(run())


def count_index_jobs() -> int:
    async def run():
        async with SessionLocal() as db:
            jobs = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).all()
            return len(jobs)

    return db_run(run())


def seed_chunks(memory_id: int, revision: int = 1) -> None:
    async def run():
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            db.add(
                MemoryChunk(
                    memory_id=memory_id,
                    user_id=item.user_id,
                    revision=revision,
                    chunk_index=0,
                    content="seed chunk",
                    token_count=5,
                    content_hash=f"seed-{memory_id}-{revision}",
                    embedding=[0.5] * 1024,
                    embedding_model="BAAI/bge-m3",
                )
            )
            await db.commit()

    db_run(run())


def test_create_note_writes_through_memory(client: TestClient):
    response = client.post(API, headers=STUDENT, json=note_payload())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["knowledgeCode"] == "MATH-DER-01"
    assert body["title"] == "极值判定笔记"
    assert "f'(x₀)=0" in body["content"]
    assert body["createdAt"] and body["updatedAt"]

    note_id = body["id"]
    memory = load_source_memory(note_id)
    assert memory is not None
    assert memory.user_id == student_id()
    assert memory.kind == "math_note"
    assert memory.subject == "math"
    assert memory.source_type == "math_note"
    assert memory.source_id == str(note_id)
    assert memory.status == "pending"
    assert memory.latest_revision == 1
    assert memory.content_hash
    assert memory.meta == {"knowledge_codes": ["MATH-DER-01"]}

    jobs = count_index_jobs()
    assert jobs == 1


def test_create_note_validations(client: TestClient):
    bad_code = client.post(API, headers=STUDENT, json=note_payload(knowledgeCode="NOPE-404"))
    assert bad_code.status_code == 422
    assert bad_code.json()["error"]["code"] == "math_note_bad_knowledge_code"

    too_many_chunks = "\n\n".join(f"段落{i}" + "补充。" * 124 for i in range(52))
    bad_chunks = client.post(
        API, headers=STUDENT, json=note_payload(content=too_many_chunks)
    )
    assert bad_chunks.status_code == 422
    assert bad_chunks.json()["error"]["code"] == "MEM_CHUNK_TOO_MANY"

    missing = client.post(API, headers=STUDENT, json={"title": "t", "content": "c"})
    assert missing.status_code == 422

    assert client.get(API, headers=STUDENT).json() == []
    assert count_index_jobs() == 0


def test_list_filters_and_cursor(client: TestClient):
    ids = []
    for code, title, content in (
        ("MATH-DER-01", "极值判定笔记", "定理：若 f'(x₀)=0 且两侧变号，则 x₀ 为极值点。"),
        ("MATH-TRI-02", "正弦定理笔记", "正弦定理：a/sinA = b/sinB = c/sinC。"),
        ("MATH-DER-01", "极值第二判定", "极值的第二充分条件：f''(x₀)<0。"),
    ):
        ids.append(
            client.post(
                API,
                headers=STUDENT,
                json=note_payload(knowledgeCode=code, title=title, content=content),
            ).json()["id"]
        )
    client.post(
        API,
        headers=OTHER,
        json=note_payload(knowledgeCode="MATH-DER-01", title="别人的笔记"),
    )

    all_notes = client.get(API, headers=STUDENT).json()
    assert [n["id"] for n in all_notes] == ids

    by_code = client.get(API, headers=STUDENT, params={"knowledgeCode": "MATH-DER-01"}).json()
    assert [n["id"] for n in by_code] == [ids[0], ids[2]]

    by_keyword = client.get(API, headers=STUDENT, params={"keyword": "正弦"}).json()
    assert [n["id"] for n in by_keyword] == [ids[1]]

    by_keyword_content = client.get(API, headers=STUDENT, params={"keyword": "极值"}).json()
    assert [n["id"] for n in by_keyword_content] == ids[:1] + ids[2:]

    paged = client.get(API, headers=STUDENT, params={"limit": 2}).json()
    assert [n["id"] for n in paged] == ids[:2]
    next_page = client.get(
        API, headers=STUDENT, params={"limit": 2, "cursor": str(paged[-1]["id"])}
    ).json()
    assert [n["id"] for n in next_page] == [ids[2]]

    assert client.get(API, headers=OTHER).json()[0]["title"] == "别人的笔记"


def test_read_update_delete_isolation(client: TestClient):
    note_id = client.post(API, headers=STUDENT, json=note_payload()).json()["id"]

    assert client.get(f"{API}/{note_id}", headers=OTHER).status_code == 404
    assert client.patch(f"{API}/{note_id}", headers=OTHER, json={"title": "x"}).status_code == 404
    assert client.delete(f"{API}/{note_id}", headers=OTHER).status_code == 404
    assert client.get(f"{API}/{note_id}", headers=STUDENT).status_code == 200

    assert client.patch(f"{API}/{note_id}", headers=STUDENT, json={}).status_code == 422


def test_update_content_bumps_memory_revision(client: TestClient):
    note_id = client.post(API, headers=STUDENT, json=note_payload()).json()["id"]
    first_memory = load_source_memory(note_id)

    response = client.patch(
        f"{API}/{note_id}",
        headers=STUDENT,
        json={"content": "补充易错点：f'(x₀)=0 只是必要条件，需再验变号。"},
    )
    assert response.status_code == 200
    assert response.json()["content"].startswith("补充易错点")

    memory = load_source_memory(note_id)
    assert memory.id == first_memory.id
    assert memory.latest_revision == 2
    assert memory.status == "pending"
    assert memory.content_hash != first_memory.content_hash
    assert memory.content.startswith("补充易错点")
    assert count_index_jobs() == 2

    same = client.patch(f"{API}/{note_id}", headers=STUDENT, json={"content": memory.content})
    assert same.status_code == 200
    assert load_source_memory(note_id).latest_revision == 2
    assert count_index_jobs() == 2


def test_update_knowledge_code_and_title_resync(client: TestClient):
    note_id = client.post(API, headers=STUDENT, json=note_payload()).json()["id"]
    response = client.patch(
        f"{API}/{note_id}",
        headers=STUDENT,
        json={"title": "变号法笔记", "knowledgeCode": "MATH-TRI-02"},
    )
    assert response.status_code == 200
    memory = load_source_memory(note_id)
    assert memory.title == "变号法笔记"
    assert memory.meta == {"knowledge_codes": ["MATH-TRI-02"]}
    assert memory.latest_revision == 2

    bad = client.patch(f"{API}/{note_id}", headers=STUDENT, json={"knowledgeCode": "NOPE"})
    assert bad.status_code == 422


def test_delete_note_cascades_memory_and_chunks(client: TestClient):
    note_id = client.post(API, headers=STUDENT, json=note_payload()).json()["id"]
    memory = load_source_memory(note_id)
    seed_chunks(memory.id)

    response = client.delete(f"{API}/{note_id}", headers=STUDENT)
    assert response.status_code == 204

    async def check():
        async with SessionLocal() as db:
            assert await db.get(MathNote, note_id) is None
            assert await db.get(MemoryItem, memory.id) is None
            chunks = (
                await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == memory.id))
            ).all()
            assert chunks == []

    db_run(check())


def test_memory_quota_exceeded_blocks_note_creation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 1)
    blocked_first = client.post(API, headers=STUDENT, json=note_payload())
    assert blocked_first.status_code == 201

    blocked = client.post(
        API, headers=STUDENT, json=note_payload(title="第二条", content="超限内容")
    )
    assert blocked.status_code == 409
    error = blocked.json()["error"]
    assert error["code"] == "MEMORY_LIMIT_EXCEEDED"
    assert error["detail"] == {"used": 1, "limit": 1, "plan": "free"}
    assert "memory" in error["message"].lower()

    assert len(client.get(API, headers=STUDENT).json()) == 1
    assert count_index_jobs() == 1


def test_memory_quota_shared_with_personal_memories(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 2)
    assert (
        client.post(
            MEM_API,
            headers=STUDENT,
            json={"kind": "personal", "title": "偏好", "content": "早起背单词。"},
        ).status_code
        == 201
    )
    assert client.post(API, headers=STUDENT, json=note_payload()).status_code == 201
    blocked = client.post(API, headers=STUDENT, json=note_payload(title="第三条"))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "MEMORY_LIMIT_EXCEEDED"


def test_owner_not_blocked_by_quota(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 1 if plan != "owner" else None)
    owner = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
    for index in range(3):
        response = client.post(API, headers=owner, json=note_payload(title=f"owner-{index}"))
        assert response.status_code == 201
