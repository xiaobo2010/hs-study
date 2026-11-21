import asyncio
import uuid

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import Attempt, ContentItem, KnowledgePoint, Mastery, ReviewTask, User
from tests.conftest import auth_headers

UID = "uid-student"
OTHER_UID = "uid-classmate"


def seed_source_item(answer_text: str = "42", owner_uid: str = UID) -> dict:
    async def run():
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == owner_uid))
            if user is None:
                user = User(authentik_uid=owner_uid, username=owner_uid, role="student")
                db.add(user)
                await db.flush()
            kp = KnowledgePoint(
                subject="math", code=f"kp-{uuid.uuid4().hex[:10]}", name="二次函数的图像与性质"
            )
            db.add(kp)
            await db.flush()
            item = ContentItem(
                subject="math",
                kind="exercise",
                stem={"text": "已知 f(x)=x²-2x+3，求顶点。", "knowledge": kp.name},
                answer={"text": answer_text},
                explanation={"text": "配方得 f(x)=(x-1)²+2。"},
                knowledge_point_ids=[kp.id],
                source_type="bank",
                created_by=user.id,
            )
            db.add(item)
            await db.commit()
            return {"userId": user.id, "itemId": item.id, "kpId": kp.id}

    return asyncio.run(run())


def seed_variant(
    source: dict,
    *,
    owner_uid: str = UID,
    label: str = "变式一",
    kind: str | None = None,
    answer_text: str = "(2, -3)",
) -> int:
    async def run():
        async with SessionLocal() as db:
            owner = await db.scalar(select(User).where(User.authentik_uid == owner_uid))
            if owner is None:
                owner = User(authentik_uid=owner_uid, username="classmate", role="student")
                db.add(owner)
                await db.flush()
            stem: dict = {
                "text": "已知二次函数 g(x)=x²-4x+1，求其顶点坐标。",
                "label": label,
                "hint": "先配方成 (x-2)² + 常数。",
                "knowledge": "二次函数的图像与性质",
                "sourceItemId": source["itemId"],
            }
            if kind is not None:
                stem["kind"] = kind
            item = ContentItem(
                subject="math",
                kind="exercise",
                stem=stem,
                answer={"text": answer_text},
                explanation={"text": "g(x)=(x-2)²-3，顶点为 (2,-3)。"},
                knowledge_point_ids=[source["kpId"]],
                source_type="ai_generated",
                verification_status="pending",
                created_by=owner.id,
            )
            db.add(item)
            await db.commit()
            return item.id

    return asyncio.run(run())


def seed_mistake(source: dict) -> int:
    async def run():
        async with SessionLocal() as db:
            attempt = Attempt(
                user_id=source["userId"],
                content_item_id=source["itemId"],
                raw_answer={"answer": "0"},
                correct=False,
                hint_used=False,
                error_tags=["审题失误"],
            )
            db.add(attempt)
            await db.commit()
            return attempt.id

    return asyncio.run(run())


def seed_mastery(source: dict, level: int) -> None:
    async def run():
        async with SessionLocal() as db:
            db.add(
                Mastery(
                    user_id=source["userId"],
                    knowledge_point_id=source["kpId"],
                    level=level,
                    evidence={"diagnose": True},
                )
            )
            await db.commit()

    asyncio.run(run())


def fetch_state() -> dict:
    async def run():
        async with SessionLocal() as db:
            attempts = list((await db.scalars(select(Attempt))).all())
            mastery = list((await db.scalars(select(Mastery))).all())
            tasks = list((await db.scalars(select(ReviewTask))).all())
        return {"attempts": attempts, "mastery": mastery, "tasks": tasks}

    return asyncio.run(run())


def test_variant_attempt_correct(client):
    source = seed_source_item()
    variant_id = seed_variant(source)
    seed_mastery(source, level=3)

    response = client.post(
        f"/api/v1/math/variants/{variant_id}/attempt",
        headers=auth_headers(),
        json={"answer": " (2, -3) ", "durationS": 45},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is True
    assert body["mastery"] == 3
    assert body["nextReviewAt"] is None
    assert body["analysis"] == "g(x)=(x-2)²-3，顶点为 (2,-3)。"
    assert isinstance(body["attemptId"], int)

    state = fetch_state()
    attempt = state["attempts"][0]
    assert attempt.id == body["attemptId"]
    assert attempt.user_id == source["userId"]
    assert attempt.content_item_id == variant_id
    assert attempt.correct is True
    assert attempt.hint_used is False
    assert attempt.duration_s == 45
    assert attempt.error_tags == []
    assert state["tasks"] == []


def test_variant_attempt_accepts_equivalent_math_answer(client):
    source = seed_source_item()
    variant_id = seed_variant(source, answer_text="x>=1")

    response = client.post(
        f"/api/v1/math/variants/{variant_id}/attempt",
        headers=auth_headers(),
        json={"answer": "1 <= x"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["correct"] is True


def test_variant_attempt_wrong_creates_review_task(client):
    source = seed_source_item()
    variant_id = seed_variant(source)

    response = client.post(
        f"/api/v1/math/variants/{variant_id}/attempt",
        headers=auth_headers(),
        json={"answer": "(0, 1)", "hintUsed": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is False
    assert body["nextReviewAt"] is not None

    state = fetch_state()
    attempt = state["attempts"][0]
    assert attempt.id == body["attemptId"]
    assert attempt.correct is False
    assert attempt.hint_used is True
    assert attempt.error_tags == ["variant_wrong"]
    assert len(state["tasks"]) == 1
    task = state["tasks"][0]
    assert task.subject == "math"
    assert task.content_item_id == variant_id
    assert task.origin == "variant_retrain"
    assert task.status == "pending"


def test_variant_attempt_other_users_item_not_found(client):
    source = seed_source_item()
    variant_id = seed_variant(source, owner_uid=OTHER_UID)

    response = client.post(
        f"/api/v1/math/variants/{variant_id}/attempt",
        headers=auth_headers(),
        json={"answer": "(2, -3)"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "content_not_found"


def test_variant_attempt_missing_item_not_found(client):
    response = client.post(
        "/api/v1/math/variants/999999/attempt",
        headers=auth_headers(),
        json={"answer": "1"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "content_not_found"


def test_variant_list_hides_other_users_items(client):
    source = seed_source_item()
    own_id = seed_variant(source)
    seed_variant(source, owner_uid=OTHER_UID, label="他人题目")

    response = client.get("/api/v1/math/variants", headers=auth_headers())

    assert response.status_code == 200
    assert [int(row["id"]) for row in response.json()] == [own_id]


def test_variant_generation_rejects_other_users_source(client):
    source = seed_source_item(owner_uid=OTHER_UID)

    response = client.post(
        "/api/v1/math/variants",
        headers=auth_headers(),
        json={"sourceItemId": source["itemId"]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "content_not_found"


def test_mastered_removed_from_default_mistakes_and_idempotent(client):
    source = seed_source_item()
    source_attempt_id = seed_mistake(source)

    before = client.get("/api/v1/math/mistakes", headers=auth_headers()).json()
    assert len(before) == 1
    assert before[0]["status"] == "unmastered"

    mastered = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/mastered", headers=auth_headers()
    )
    assert mastered.status_code == 200, mastered.text

    default_list = client.get("/api/v1/math/mistakes", headers=auth_headers()).json()
    assert default_list == []

    only_mastered = client.get(
        "/api/v1/math/mistakes?status=mastered", headers=auth_headers()
    ).json()
    assert len(only_mastered) == 1
    assert only_mastered[0]["status"] == "mastered"
    assert only_mastered[0]["id"] == str(source_attempt_id)

    only_unmastered = client.get(
        "/api/v1/math/mistakes?status=unmastered", headers=auth_headers()
    ).json()
    assert only_unmastered == []

    again = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/mastered", headers=auth_headers()
    )
    assert again.status_code == 200

    state = fetch_state()
    assert len(state["mastery"]) == 1
    assert state["mastery"][0].evidence["manualMastered"] is True


def test_variants_list_returns_kind(client):
    source = seed_source_item()
    stored = seed_variant(source, label="条件变式", kind="variant_conditional")
    derived = seed_variant(source, label="综合变式二")
    legacy = seed_variant(source, label="变式一")

    rows = client.get("/api/v1/math/variants", headers=auth_headers()).json()
    by_id = {int(row["id"]): row for row in rows}
    assert by_id[stored]["kind"] == "variant_conditional"
    assert by_id[derived]["kind"] == "variant_composite"
    assert by_id[legacy]["kind"] == "variant_isomorphic"
