import asyncio
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, Job, User
from app.models.reference import ReferenceDocument

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "index_wenshu_cards.py"


def load_script():
    spec = importlib.util.spec_from_file_location("wenshu_card_index_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def db_run(coro):
    return asyncio.run(coro)


def seed_owner() -> User:
    async def run():
        async with SessionLocal() as db:
            user = User(authentik_uid="owner-uid", username="owner", role="owner", plan="free")
            db.add(user)
            await db.commit()
            await db.refresh(user)
            return user

    return db_run(run())


def seed_cards() -> list[ContentItem]:
    def card(card_id: str, title: str, text: str, verification: str = "pending") -> ContentItem:
        return ContentItem(
            subject="chinese",
            kind="material",
            stem={
                "collection": "materials",
                "payload": {
                    "id": card_id,
                    "type": "person",
                    "title": title,
                    "text": text,
                    "themes": ["旷达"],
                },
            },
            source_type="bank",
            verification_status=verification,
            source_key=f"wenshu:materials:{card_id}",
        )

    async def run():
        async with SessionLocal() as db:
            rows = [
                card("m01", "伦勃朗", "夜巡被拒收，他选择继续凝视。"),
                card("m02", "苏轼", "苏轼在黄州写下《赤壁赋》。"),
            ]
            db.add_all(rows)
            await db.commit()
            for row in rows:
                await db.refresh(row)
            return rows

    return db_run(run())


def documents() -> list[ReferenceDocument]:
    async def run():
        async with SessionLocal() as db:
            return (
                await db.scalars(
                    select(ReferenceDocument).order_by(ReferenceDocument.source_key)
                )
            ).all()

    return db_run(run())


def jobs() -> list[Job]:
    async def run():
        async with SessionLocal() as db:
            return (await db.scalars(select(Job).order_by(Job.id))).all()

    return db_run(run())


def run_script(module, *extra: str) -> None:
    code = module.main(["--db", os.environ["DATABASE_URL"], *extra])
    assert code == 0


def test_dry_run_does_not_write(client):
    module = load_script()
    owner = seed_owner()
    seed_cards()

    run_script(module)

    assert documents() == []
    assert jobs() == []
    assert owner.plan == "free"


def test_apply_indexes_idempotently_and_reindexes_on_change(client, capsys):
    module = load_script()
    owner = seed_owner()
    cards = seed_cards()

    run_script(module, "--apply", "--owner", str(owner.id))
    docs = documents()
    assert len(docs) == 2
    assert {doc.source_key for doc in docs} == {"wenshu-card:1", "wenshu-card:2"}
    assert all(doc.batch_id == "wenshu-cards" and doc.subject == "chinese" for doc in docs)
    assert all(doc.status == "active" for doc in docs)
    assert all((doc.meta or {}).get("origin") == "wenshu_card" for doc in docs)
    assert [(doc.meta or {}).get("card_id") for doc in docs] == ["m01", "m02"]

    queued = jobs()
    assert len(queued) == 2
    assert all(job.kind == "reference.index" and job.status == "pending" for job in queued)
    assert all(job.user_id == owner.id for job in queued)
    by_document = {job.params["documentId"]: job for job in queued}
    for doc in docs:
        job = by_document[doc.id]
        assert job.params["version"] == doc.version
        assert job.params["contentHash"] == doc.content_hash
        assert (doc.meta or {}).get("index_job_id") == job.id
        assert (doc.meta or {}).get("index_status") == "pending"

    # 幂等：内容未变且 job 仍 pending -> 不新建文档/任务
    capsys.readouterr()
    run_script(module, "--apply", "--owner", str(owner.id))
    assert len(documents()) == 2
    assert len(jobs()) == 2

    # 内容变更 -> 版本递增、新 hash、重新入队
    target = cards[0]

    def edit():
        async def inner():
            async with SessionLocal() as db:
                row = await db.get(ContentItem, target.id)
                stem = dict(row.stem)
                payload = dict(stem["payload"])
                payload["text"] = "新的卡片正文。"
                stem["payload"] = payload
                row.stem = stem
                await db.commit()

        asyncio.run(inner())

    edit()
    run_script(module, "--apply", "--owner", str(owner.id))
    docs = {doc.source_key: doc for doc in documents()}
    changed = docs["wenshu-card:1"]
    assert changed.version > 1
    assert changed.embedding_model is None
    assert changed.content_hash == hashlib.sha256(
        "伦勃朗\n类型：person\nthemes：旷达\n新的卡片正文。".encode()
    ).hexdigest()
    queued = jobs()
    assert len(queued) == 3
    latest = queued[-1]
    assert latest.params["version"] == changed.version
    assert latest.params["contentHash"] == changed.content_hash
    assert changed.meta["index_job_id"] == latest.id
    assert changed.meta["index_status"] == "pending"


def test_disappeared_and_failed_sources_are_disabled(client):
    module = load_script()
    owner = seed_owner()
    cards = seed_cards()

    run_script(module, "--apply", "--owner", str(owner.id))
    assert len(documents()) == 2

    def remove_second():
        async def inner():
            async with SessionLocal() as db:
                row = await db.get(ContentItem, cards[1].id)
                row.verification_status = "failed"
                await db.commit()

        asyncio.run(inner())

    remove_second()
    run_script(module, "--apply", "--owner", str(owner.id))

    docs = {doc.source_key: doc for doc in documents()}
    assert docs["wenshu-card:1"].status == "active"
    assert docs["wenshu-card:2"].status == "quarantined"
    assert docs["wenshu-card:2"].meta["index_status"] == "disabled"
    assert len(jobs()) == 2


def test_apply_requires_owner_and_card_content_is_stable(client):
    module = load_script()
    seed_owner()
    seed_cards()

    assert module.main(["--db", os.environ["DATABASE_URL"], "--apply"]) != 0

    payload = {"id": "m09", "title": "稳定", "type": "event", "text": "正文", "themes": ["甲", "乙"]}
    first = module.card_content(payload)
    second = module.card_content(json.loads(json.dumps(payload)))
    assert first == second
    args = SimpleNamespace(db=os.environ["DATABASE_URL"], owner=None, apply=False, limit=None)
    assert asyncio.run(module.run(args)) == 0
