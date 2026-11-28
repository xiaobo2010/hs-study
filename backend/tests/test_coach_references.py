import asyncio
import hashlib
import re

from sqlalchemy import select

from app.ai import providers
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import MemoryItem, User
from app.models.library import Courseware, LibraryResource
from app.services.coach_references import (
    COACH_LIBRARY_HEADER,
    COACH_LIBRARY_ITEM_CHAR_LIMIT,
    COACH_LIBRARY_TOTAL_CHAR_LIMIT,
    _courseware_outline,
    build_library_context,
)
from tests.conftest import auth_headers
from tests.test_coach_chat import create_session, make_fake_stream, stream_chat

OTHER = auth_headers(uid="uid-other", username="other")


def run(coro):
    return asyncio.run(coro)


def seed_courseware(title, pages, page_count=None, uid="uid-student"):
    async def seed():
        async with SessionLocal() as db:
            user = (
                await db.execute(select(User).where(User.authentik_uid == uid))
            ).scalar_one()
            resource = LibraryResource(
                user_id=user.id,
                kind="courseware",
                title=title,
                summary="课件摘要",
                status="ready",
                size_bytes=100,
                source_type="upload",
            )
            db.add(resource)
            await db.flush()
            db.add(
                Courseware(
                    resource_id=resource.id,
                    user_id=user.id,
                    source_type="pdf",
                    original_name=f"{title}.pdf",
                    status="ready",
                    page_count=page_count if page_count is not None else len(pages),
                    converted_bytes=100,
                    pages=pages,
                )
            )
            await db.commit()
            return f"courseware:{resource.id}"

    return run(seed())


def seed_memory(title, content, uid="uid-student"):
    async def seed():
        async with SessionLocal() as db:
            user = (
                await db.execute(select(User).where(User.authentik_uid == uid))
            ).scalar_one()
            item = MemoryItem(user_id=user.id, kind="personal", title=title, content=content)
            db.add(item)
            await db.commit()
            return f"memory:{item.id}"

    return run(seed())


def rewrite_page(token, number, text):
    async def update():
        async with SessionLocal() as db:
            row = await db.scalar(
                select(Courseware).where(Courseware.resource_id == int(token.split(":", 1)[1]))
            )
            current = await db.scalar(
                select(Courseware.pages).where(Courseware.id == row.id)
            )
            pages = [dict(page) for page in current]
            for page in pages:
                if page.get("number") == number:
                    page["text"] = text
            row.pages = pages
            await db.commit()

    run(update())


def rewrite_page_title(token, number, title):
    async def update():
        async with SessionLocal() as db:
            row = await db.scalar(
                select(Courseware).where(Courseware.resource_id == int(token.split(":", 1)[1]))
            )
            current = await db.scalar(
                select(Courseware.pages).where(Courseware.id == row.id)
            )
            pages = [dict(page) for page in current]
            for page in pages:
                if page.get("number") == number:
                    page["title"] = title
            row.pages = pages
            await db.commit()

    run(update())


def build_context(tokens):
    async def build():
        async with SessionLocal() as db:
            user_id = (
                await db.execute(select(User.id).where(User.authentik_uid == "uid-student"))
            ).scalar_one()
            user = CurrentUser(
                id=user_id,
                authentik_uid="uid-student",
                username="student",
                email=None,
                name=None,
                role="user",
            )
            return await build_library_context(db, user, tokens)

    return run(build())


def library_block(captured):
    return next(
        message["content"]
        for message in captured[-1]["messages"]
        if isinstance(message.get("content"), str)
        and message["content"].startswith(COACH_LIBRARY_HEADER)
    )


def long_pages(count=40, chunk="知识点" * 160, missing=(7,)):
    pages = []
    for number in range(1, count + 1):
        if number in missing:
            pages.append({"number": number, "title": f"第{number}节", "text": ""})
        else:
            pages.append(
                {
                    "number": number,
                    "title": f"第{number}节",
                    "text": f"第{number}页要点：" + chunk,
                }
            )
    return pages




def test_long_courseware_injects_outline_without_body(client, monkeypatch):
    create_session(client)
    token = seed_courseware("生物学大课件", long_pages())
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)

    stream_chat(
        client,
        session["id"],
        {"content": "看看这个课件", "useMemory": False, "libraryItemIds": [token]},
    )

    block = library_block(captured)
    item_text = block[len(COACH_LIBRARY_HEADER) + 1 :]
    assert len(item_text) <= COACH_LIBRARY_ITEM_CHAR_LIMIT
    assert "类型：课件（仅目录）" in item_text
    assert f"资料ID：{token}" in item_text
    assert "共 40 页；有提取文本 39 页" in item_text
    assert "第 1 页：第1节" in item_text
    assert "第 40 页：第40节" in item_text
    assert "无提取文本的页码：7" in item_text
    assert "read_courseware_pages" in item_text
    assert "知识点" * 20 not in item_text
    assert "第1页要点" not in item_text


def test_outline_hash_tracks_titles_not_body_text(client):
    create_session(client)
    token = seed_courseware("函数复习", long_pages())
    context = build_context([token])
    item_text = context.block[len(COACH_LIBRARY_HEADER) + 1 :]
    revision = context.revision[0]
    assert revision["outline"] is True
    assert revision["chars"] == len(item_text)
    assert revision["hash"] == hashlib.sha256(item_text.encode("utf-8")).hexdigest()

    rewrite_page(token, 2, "新的正文不会进入目录")
    assert build_context([token]).revision[0]["hash"] == revision["hash"]

    rewrite_page_title(token, 2, "函数定义域")
    updated = build_context([token])
    assert updated.revision[0]["hash"] != revision["hash"]
    assert "第 2 页：函数定义域" in updated.block


def test_missing_text_pages_are_reported_and_empty_courseware_is_outline_only(client, monkeypatch):
    create_session(client)
    token = seed_courseware("缺页课件", long_pages(missing=(3, 9)))
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    stream_chat(
        client,
        session["id"],
        {"content": "看看缺页课件", "useMemory": False, "libraryItemIds": [token]},
    )
    block = library_block(captured)
    assert "无提取文本的页码：3、9" in block
    assert "共 40 页；有提取文本 38 页" in block

    empty = seed_courseware(
        "空课件",
        [
            {"number": 1, "title": "无文字一", "text": "   "},
            {"number": 2, "title": "无文字二", "text": ""},
        ],
    )
    captured.clear()
    stream_chat(
        client,
        session["id"],
        {"content": "空课件也先看目录", "useMemory": False, "libraryItemIds": [empty]},
    )
    empty_block = library_block(captured)
    assert "有提取文本 0 页" in empty_block
    assert "第 1 页：无文字一" in empty_block
    assert "第 2 页：无文字二" in empty_block


def test_other_users_courseware_is_not_found(client):
    create_session(client)
    other = client.get("/api/v1/coach/sessions", headers=OTHER)
    assert other.status_code == 200
    token = seed_courseware("别人的课件", long_pages(), uid="uid-other")
    session = create_session(client)
    response = client.post(
        f"/api/v1/coach/sessions/{session['id']}/chat",
        headers=auth_headers(),
        json={"content": "偷看", "libraryItemIds": [token]},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "library_not_found"


def test_multiple_long_coursewares_share_total_budget(client, monkeypatch):
    create_session(client)
    tokens = [
        seed_courseware(f"多课件{index}", long_pages(count=30, chunk="考点" * 160, missing=()))
        for index in range(1, 4)
    ]
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    stream_chat(
        client,
        session["id"],
        {"content": "一起看三个课件", "useMemory": False, "libraryItemIds": tokens},
    )
    body = library_block(captured)[len(COACH_LIBRARY_HEADER) + 1 :]
    items = body.split("\n\n")
    assert len(items) == 3
    assert sum(len(item) for item in items) <= COACH_LIBRARY_TOTAL_CHAR_LIMIT
    assert body.count("类型：课件（仅目录）") == 3
    for index in range(1, 4):
        assert f"标题：多课件{index}" in body
    assert "考点考点" not in body

    context = build_context(tokens)
    assert all(entry["outline"] for entry in context.revision)
    assert sum(entry["chars"] for entry in context.revision) <= COACH_LIBRARY_TOTAL_CHAR_LIMIT


def test_mixed_library_keeps_small_items_whole(client, monkeypatch):
    create_session(client)
    memory_text = "记忆要点：" + "复习" * 3000
    memory = seed_memory("长期记忆", memory_text)
    tokens = [
        seed_courseware(f"混合{index}", long_pages(count=30, chunk="公式" * 160, missing=()))
        for index in range(1, 3)
    ]
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    stream_chat(
        client,
        session["id"],
        {"content": "混合引用", "useMemory": False, "libraryItemIds": [memory, *tokens]},
    )
    body = library_block(captured)[len(COACH_LIBRARY_HEADER) + 1 :]
    assert memory_text in body
    assert body.count("类型：课件（仅目录）") == 2
    assert "公式公式" not in body
    items = body.split("\n\n")
    assert sum(len(item) for item in items) <= COACH_LIBRARY_TOTAL_CHAR_LIMIT


def test_non_courseware_total_budget_still_enforced(client):
    create_session(client)
    first = seed_memory("记忆一", "甲" * 7900)
    second = seed_memory("记忆二", "乙" * 7900)
    third = seed_memory("记忆三", "丙" * 500)
    session = create_session(client)
    response = client.post(
        f"/api/v1/coach/sessions/{session['id']}/chat",
        headers=auth_headers(),
        json={"content": "三条记忆", "libraryItemIds": [first, second, third]},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "coach_library_too_large"


def test_small_courseware_is_outline_only(client):
    create_session(client)
    token = seed_courseware(
        "小课件",
        [
            {"number": 1, "title": "第一页", "text": "课件正文一"},
            {"number": 2, "title": "第二页", "text": "课件正文二"},
        ],
    )
    context = build_context([token])
    item_text = context.block[len(COACH_LIBRARY_HEADER) + 1 :]
    assert "课件正文一" not in item_text
    assert "课件正文二" not in item_text
    assert "第 1 页：第一页" in item_text
    assert "第 2 页：第二页" in item_text
    assert "类型：课件（仅目录）" in item_text
    assert context.revision[0]["outline"] is True
    assert context.revision[0]["chars"] == len(item_text)


def test_five_long_coursewares_keep_outline_with_budget_contract(client, monkeypatch):
    create_session(client)
    tokens = [
        seed_courseware(f"五课件{index}", long_pages(count=30, chunk="考点" * 160, missing=()))
        for index in range(1, 6)
    ]
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    stream_chat(
        client,
        session["id"],
        {"content": "五个课件一起看", "useMemory": False, "libraryItemIds": tokens},
    )
    block = library_block(captured)
    body = block[len(COACH_LIBRARY_HEADER) + 1 :]
    items = body.split("\n\n")
    assert len(items) == 5
    assert sum(len(item) for item in items) <= COACH_LIBRARY_TOTAL_CHAR_LIMIT
    for item in items:
        assert "类型：课件（仅目录）" in item
        assert "第 30 页" in item
        assert "考点考点" not in item

    context = build_context(tokens)
    assert all(entry["outline"] for entry in context.revision)
    assert sum(entry["chars"] for entry in context.revision) <= COACH_LIBRARY_TOTAL_CHAR_LIMIT


def test_long_courseware_title_budget_keeps_outline(client):
    create_session(client)
    title = "超长标题" + "甲" * 247
    token = seed_courseware(title, long_pages())
    context = build_context([token])
    item_text = context.block[len(COACH_LIBRARY_HEADER) + 1 :]
    assert "第 1 页：第1节" in item_text
    assert "第 40 页：第40节" in item_text
    assert context.revision[0]["outline"] is True

    pages = [(number, "很长的页面标题" * 20, "") for number in range(1, 81)]
    tight = _courseware_outline({"title": title}, "courseware:1", pages, [], 80, 480)
    assert len(tight) <= 480
    assert "目录过长" in tight or "目录空间不足" in tight
