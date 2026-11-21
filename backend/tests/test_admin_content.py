import asyncio

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models.study import ContentItem
from app.models.user import User
from app.models.writing import WritingMaterial
from tests.conftest import auth_headers

OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
STUDENT = auth_headers()


def uid_of(uid):
    async def run():
        async with SessionLocal() as db:
            return (await db.execute(select(User.id).where(User.authentik_uid == uid))).scalar_one()

    return asyncio.run(run())


def ensure_user(client, headers):
    assert client.get("/api/v1/ai/quota", headers=headers).status_code == 200
    return uid_of(headers["X-Authentik-Uid"])


def seed_variants():
    async def run():
        async with SessionLocal() as db:
            rows = [
                ContentItem(
                    subject="math",
                    kind="exercise",
                    source_type="ai_generated",
                    difficulty=3,
                    stem={"text": "1+1"},
                    answer={"text": "2"},
                    explanation={"text": "basic"},
                    knowledge_point_ids=[1, 2],
                    verification_status="pending",
                    created_by=None,
                ),
                ContentItem(
                    subject="chinese",
                    kind="reading",
                    source_type="ai_generated",
                    verification_status="pending",
                ),
            ]
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(run())


def seed_materials(user_id):
    async def run():
        async with SessionLocal() as db:
            rows = [
                WritingMaterial(
                    user_id=user_id,
                    kind="essay",
                    title="AI 素材",
                    content="正文",
                    themes=["坚持"],
                    angles=["成长"],
                    origin="ai",
                    source="model",
                    note="check",
                    verification="unverified",
                ),
                WritingMaterial(
                    user_id=user_id,
                    kind="essay",
                    title="自建素材",
                    content="正文",
                    origin="self",
                    verification="unverified",
                ),
                WritingMaterial(
                    user_id=user_id,
                    kind="essay",
                    title="已审素材",
                    content="正文",
                    origin="ai",
                    verification="verified",
                ),
            ]
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(run())


def test_pending_variant_queue(client):
    first, second = seed_variants()

    async def add_verified():
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject="math",
                    kind="exercise",
                    source_type="ai_generated",
                    verification_status="verified",
                )
            )
            await db.commit()

    asyncio.run(add_verified())

    listing = client.get("/api/v1/admin/content/pending", headers=OWNER).json()
    assert [item["id"] for item in listing["items"]] == [first, second]
    assert listing["nextCursor"] is None
    item = listing["items"][0]
    assert item["subject"] == "math"
    assert item["kind"] == "exercise"
    assert item["sourceType"] == "ai_generated"
    assert item["difficulty"] == 3
    assert item["stem"] == {"text": "1+1"}
    assert item["answer"] == {"text": "2"}
    assert item["explanation"] == {"text": "basic"}
    assert item["knowledgePointIds"] == [1, 2]
    assert item["createdBy"] is None

    by_subject = client.get("/api/v1/admin/content/pending?subject=math", headers=OWNER).json()
    assert [item["id"] for item in by_subject["items"]] == [first]
    by_kind = client.get("/api/v1/admin/content/pending?kind=reading", headers=OWNER).json()
    assert [item["id"] for item in by_kind["items"]] == [second]

    page = client.get("/api/v1/admin/content/pending?limit=1", headers=OWNER).json()
    assert len(page["items"]) == 1
    assert page["nextCursor"] == str(first)
    rest = client.get(
        f"/api/v1/admin/content/pending?limit=1&cursor={page['nextCursor']}", headers=OWNER
    ).json()
    assert [item["id"] for item in rest["items"]] == [second]


def test_pending_material_queue(client):
    uid = ensure_user(client, STUDENT)
    ai_id, self_id, verified_id = seed_materials(uid)

    listing = client.get(
        "/api/v1/admin/content/pending?itemType=material", headers=OWNER
    ).json()
    assert [item["id"] for item in listing["items"]] == [ai_id]
    item = listing["items"][0]
    assert item["userId"] == uid
    assert item["kind"] == "essay"
    assert item["title"] == "AI 素材"
    assert item["content"] == "正文"
    assert item["themes"] == ["坚持"]
    assert item["angles"] == ["成长"]
    assert item["source"] == "model"
    assert item["note"] == "check"
    assert item["createdAt"]

    by_kind = client.get(
        "/api/v1/admin/content/pending?itemType=material&kind=essay", headers=OWNER
    ).json()
    assert [row["id"] for row in by_kind["items"]] == [ai_id]
    empty = client.get(
        "/api/v1/admin/content/pending?itemType=material&kind=letter", headers=OWNER
    ).json()
    assert empty["items"] == []

    bad = client.get("/api/v1/admin/content/pending?itemType=nope", headers=OWNER)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_item_type"


def test_patch_variant_verification(client):
    first, _ = seed_variants()

    verified = client.patch(
        f"/api/v1/admin/content/variants/{first}/verification",
        headers=OWNER,
        json={"status": "verified"},
    )
    assert verified.status_code == 200
    assert verified.json() == {"id": first, "verificationStatus": "verified"}

    async def status_of():
        async with SessionLocal() as db:
            return await db.scalar(
                select(ContentItem.verification_status).where(ContentItem.id == first)
            )

    assert asyncio.run(status_of()) == "verified"

    failed = client.patch(
        f"/api/v1/admin/content/variants/{first}/verification",
        headers=OWNER,
        json={"status": "failed"},
    )
    assert failed.status_code == 200
    assert failed.json()["verificationStatus"] == "failed"
    assert asyncio.run(status_of()) == "failed"

    missing = client.patch(
        "/api/v1/admin/content/variants/999999/verification",
        headers=OWNER,
        json={"status": "verified"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "content_not_found"

    invalid = client.patch(
        f"/api/v1/admin/content/variants/{first}/verification",
        headers=OWNER,
        json={"status": "rejected"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_status"


def test_patch_material_verification(client):
    uid = ensure_user(client, STUDENT)
    ai_id, _, _ = seed_materials(uid)

    patched = client.patch(
        f"/api/v1/admin/content/materials/{ai_id}/verification",
        headers=OWNER,
        json={"status": "failed", "note": "内容重复"},
    )
    assert patched.status_code == 200
    assert patched.json() == {"id": ai_id, "verification": "failed", "note": "内容重复"}

    async def stored():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(WritingMaterial.verification, WritingMaterial.note).where(
                        WritingMaterial.id == ai_id
                    )
                )
            ).one()

    assert asyncio.run(stored()) == ("failed", "内容重复")

    missing = client.patch(
        "/api/v1/admin/content/materials/999999/verification",
        headers=OWNER,
        json={"status": "verified"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "content_not_found"

    invalid = client.patch(
        f"/api/v1/admin/content/materials/{ai_id}/verification",
        headers=OWNER,
        json={"status": "draft"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_status"


def test_failed_variant_hidden_from_students(client):
    async def insert():
        async with SessionLocal() as db:
            rows = []
            for status in ("pending", "verified", "failed"):
                row = ContentItem(
                    subject="math",
                    kind="exercise",
                    source_type="ai_generated",
                    stem={"text": f"变式-{status}", "label": "变式"},
                    verification_status=status,
                )
                db.add(row)
                rows.append(row)
            await db.commit()
            return {row.verification_status: row.id for row in rows}

    ids = asyncio.run(insert())
    listing = client.get("/api/v1/math/variants", headers=STUDENT).json()
    visible = {int(row["id"]): row["verificationStatus"] for row in listing}
    assert ids["failed"] not in visible
    assert visible[ids["pending"]] == "pending"
    assert visible[ids["verified"]] == "verified"


def test_content_review_requires_owner(client):
    assert client.get("/api/v1/admin/content/pending", headers=STUDENT).status_code == 403
    assert (
        client.patch(
            "/api/v1/admin/content/variants/1/verification",
            headers=STUDENT,
            json={"status": "verified"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/admin/content/materials/1/verification",
            headers=STUDENT,
            json={"status": "verified"},
        ).status_code
        == 403
    )
