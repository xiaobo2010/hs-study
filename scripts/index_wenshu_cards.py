#!/usr/bin/env python3
"""文枢公共素材卡入索引（ReferenceDocument 批次 wenshu-cards）。

默认 dry-run；`--apply --owner <user_id>` 才写库并入队 reference.index job。
幂等：source_key = wenshu-card:<content_id>，content_hash 由卡片内容稳定生成；
重复运行不重复建文档，不重复入队仍在 pending/running 且版本一致的 job。
消失或 failed 的源卡会被停用（status=quarantined），检索不再召回。

用法：
  backend/.venv/bin/python scripts/index_wenshu_cards.py --db <url>
  backend/.venv/bin/python scripts/index_wenshu_cards.py --db <url> --apply --owner 1
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.memory_config import memory_settings
from app.ai.quota import PLAN_RANK
from app.models import ContentItem, Job, User
from app.models.reference import ReferenceChunk, ReferenceDocument

BATCH_ID = "wenshu-cards"
SOURCE_PREFIX = "wenshu-card:"
CONTENT_PREFIX = "wenshu:materials:"
META_ORIGIN = "wenshu_card"
JOB_KIND = "reference.index"
PROMPT_VERSION = "reference-index-v1"

CARD_TEXT_FIELDS = ("text", "quote", "usage", "explain", "turn")


@dataclass
class Card:
    content_id: int
    card_id: str
    payload: dict
    content: str
    content_hash: str
    title: str
    source_key: str


@dataclass
class Plan:
    card: Card
    document: ReferenceDocument | None
    action: str


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="为文枢公共素材卡建立参考索引")
    parser.add_argument(
        "--db",
        default=os.environ.get("DATABASE_URL"),
        help="目标数据库连接串（默认取环境变量 DATABASE_URL）",
    )
    parser.add_argument(
        "--owner",
        default=None,
        help="job 归属用户：user_id 或 authentik_uid/username（--apply 必填）",
    )
    parser.add_argument("--apply", action="store_true", help="真正写库并入队（默认 dry-run）")
    parser.add_argument("--limit", type=int, default=None, help="最多处理 N 张卡")
    return parser.parse_args(argv)


def card_content(payload: dict) -> str:
    parts: list[str] = []
    title = payload.get("title")
    if isinstance(title, str) and title.strip():
        parts.append(title.strip())
    card_type = payload.get("type")
    if isinstance(card_type, str) and card_type.strip():
        parts.append(f"类型：{card_type.strip()}")
    for label in ("region", "era", "field"):
        value = payload.get(label)
        if isinstance(value, str) and value.strip():
            parts.append(f"{label}：{value.strip()}")
    for label in ("themes", "tags"):
        values = payload.get(label)
        if isinstance(values, list):
            joined = "、".join(str(item).strip() for item in values if str(item).strip())
            if joined:
                parts.append(f"{label}：{joined}")
    for key in CARD_TEXT_FIELDS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    return "\n".join(parts)


def build_card(item: ContentItem) -> Card | None:
    stem = item.stem if isinstance(item.stem, dict) else {}
    payload = stem.get("payload")
    if not isinstance(payload, dict):
        return None
    content = card_content(payload)
    if not content:
        return None
    card_id = payload.get("id")
    card_id = str(card_id) if card_id is not None else str(item.id)
    title = payload.get("title")
    title = title.strip() if isinstance(title, str) and title.strip() else card_id
    return Card(
        content_id=item.id,
        card_id=card_id,
        payload=payload,
        content=content,
        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        title=title[:255],
        source_key=f"{SOURCE_PREFIX}{item.id}",
    )


async def load_cards(db, limit: int | None) -> list[Card]:
    stmt = (
        select(ContentItem)
        .where(
            ContentItem.subject == "chinese",
            ContentItem.kind == "material",
            ContentItem.source_key.startswith(CONTENT_PREFIX),
            ContentItem.stem["collection"].as_string() == "materials",
            ContentItem.verification_status != "failed",
        )
        .order_by(ContentItem.id)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    cards: list[Card] = []
    for item in (await db.scalars(stmt)).all():
        card = build_card(item)
        if card is not None:
            cards.append(card)
    return cards


async def has_chunks(db, document_id: int) -> bool:
    return (
        await db.scalar(
            select(ReferenceChunk.id).where(ReferenceChunk.document_id == document_id).limit(1)
        )
    ) is not None


async def build_plan(db, cards: list[Card], documents: dict[str, ReferenceDocument], model: str) -> list[Plan]:
    plans: list[Plan] = []
    for card in cards:
        document = documents.get(card.source_key)
        if document is None:
            action = "create"
        elif document.content_hash != card.content_hash or document.title != card.title:
            action = "update"
        elif document.status != "active":
            action = "reactivate"
        elif document.embedding_model != model or not await has_chunks(db, document.id):
            action = "index"
        else:
            action = "unchanged"
        plans.append(Plan(card=card, document=document, action=action))
    return plans


def stale_documents(documents: dict[str, ReferenceDocument], cards: list[Card]) -> list[ReferenceDocument]:
    live = {card.source_key for card in cards}
    return [
        document
        for key, document in documents.items()
        if key not in live and document.status != "quarantined"
    ]


async def active_job(db, document: ReferenceDocument) -> bool:
    meta = document.meta or {}
    job_id = meta.get("index_job_id")
    if not isinstance(job_id, int):
        return False
    job = await db.get(Job, job_id)
    if job is None or job.kind != JOB_KIND or job.status not in {"pending", "running"}:
        return False
    params = job.params or {}
    return (
        params.get("documentId") == document.id
        and params.get("contentHash") == document.content_hash
        and params.get("version") == document.version
    )


async def enqueue(db, document: ReferenceDocument, owner: User, priority: int) -> Job | None:
    if await active_job(db, document):
        return None
    job = Job(
        user_id=owner.id,
        kind=JOB_KIND,
        params={},
        status="pending",
        priority=priority,
        prompt_version=PROMPT_VERSION,
    )
    db.add(job)
    await db.flush()
    document.meta = {
        **(document.meta or {}),
        "index_status": "pending",
        "last_index_error": None,
        "index_job_id": job.id,
    }
    await db.flush()
    job.params = {
        "documentId": document.id,
        "contentHash": document.content_hash,
        "version": document.version,
    }
    return job


async def resolve_owner(db, value: str | None) -> User | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.isdigit():
        return await db.get(User, int(text))
    return await db.scalar(
        select(User).where(or_(User.authentik_uid == text, User.username == text))
    )


def summarize(plans: list[Plan], stale: list[ReferenceDocument], applied: bool) -> dict:
    counts: dict[str, int] = {}
    for plan in plans:
        counts[plan.action] = counts.get(plan.action, 0) + 1
    return {
        "apply": applied,
        "cards": len(plans),
        "actions": counts,
        "disabled": len(stale),
    }


async def run(args: argparse.Namespace) -> int:
    if not args.db:
        print("缺少数据库连接串：--db 或环境变量 DATABASE_URL", file=sys.stderr)
        return 2
    if args.apply and args.owner is None:
        print("--apply 需要显式 --owner <user_id>", file=sys.stderr)
        return 2

    model = memory_settings().embeddings_model
    engine = create_async_engine(args.db)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            cards = await load_cards(db, args.limit)
            documents = {
                document.source_key: document
                for document in (
                    await db.scalars(
                        select(ReferenceDocument).where(ReferenceDocument.batch_id == BATCH_ID)
                    )
                ).all()
            }
            plans = await build_plan(db, cards, documents, model)
            stale = stale_documents(documents, cards) if args.limit is None else []
            summary = summarize(plans, stale, args.apply)

            owner: User | None = None
            if args.apply:
                owner = await resolve_owner(db, args.owner)
                if owner is None:
                    print(f"owner 不存在：{args.owner}", file=sys.stderr)
                    return 2
            priority = PLAN_RANK.get(owner.plan, 0) if owner else 0

            if not args.apply:
                print(json.dumps(summary, ensure_ascii=False))
                for plan in plans[:50]:
                    if plan.action != "unchanged":
                        print(f"  {plan.action:10s} {plan.card.source_key} {plan.card.title}")
                if len(plans) > 50:
                    print(f"  ...（其余 {len(plans) - 50} 张省略）")
                for document in stale[:50]:
                    print(f"  disable    {document.source_key}")
                print("确认无误后加 --apply --owner <user_id> 执行。")
                return 0

            queued = 0
            for plan in plans:
                if plan.action == "unchanged":
                    continue
                card, document = plan.card, plan.document
                if document is None:
                    document = ReferenceDocument(
                        source_key=card.source_key,
                        batch_id=BATCH_ID,
                        subject="chinese",
                        title=card.title,
                        source_url="",
                        content=card.content,
                        content_hash=card.content_hash,
                        status="active",
                        review_status="pending",
                        meta={"origin": META_ORIGIN, "card_id": card.card_id},
                    )
                    db.add(document)
                    await db.flush()
                elif plan.action in {"update", "reactivate"}:
                    if plan.action == "update":
                        document.title = card.title
                        document.content = card.content
                        document.content_hash = card.content_hash
                    document.status = "active"
                    document.embedding_model = None
                    document.meta = {
                        **(document.meta or {}),
                        "origin": META_ORIGIN,
                        "card_id": card.card_id,
                        "index_status": "pending",
                        "last_index_error": None,
                    }
                    await db.flush()
                if await enqueue(db, document, owner, priority) is not None:
                    queued += 1

            for document in stale:
                document.status = "quarantined"
                document.meta = {**(document.meta or {}), "index_status": "disabled"}

            await db.commit()
            summary["queued"] = queued
            summary["disabled"] = len(stale)
            print(json.dumps(summary, ensure_ascii=False))
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str]) -> int:
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
