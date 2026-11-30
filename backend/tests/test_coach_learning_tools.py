import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core import storage
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import (
    Asset,
    Attempt,
    ContentItem,
    KnowledgePoint,
    LibraryResource,
    MemoryItem,
    ReviewTask,
    User,
    VocabState,
    Word,
)
from app.services import coach_learning_tools
from app.services.coach_tools import ToolState, execute_tool
from tests.conftest import auth_headers


def run(coro):
    return asyncio.run(coro)


def user_context(user):
    return CurrentUser(
        id=user.id,
        authentik_uid=user.authentik_uid,
        username=user.username,
        email=None,
        name=None,
        role=user.role,
        plan=user.plan,
    )


def seed_users(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    client.get("/api/v1/coach/sessions", headers=auth_headers(uid="uid-other", username="other"))

    async def load():
        async with SessionLocal() as db:
            users = list((await db.scalars(select(User).order_by(User.id))).all())
            return {user.authentik_uid: user_context(user) for user in users}

    return run(load())


def seed_asset(uid, *, text=None, mime="image/png", allowed=True, size=12):
    async def seed():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User).where(User.authentik_uid == uid))).one()
            asset = Asset(
                user_id=user.id,
                mime=mime,
                size_bytes=size,
                sha256=f"sha-{uuid.uuid4().hex}",
                filename=f"{uid}.png" if mime == "image/png" else f"{uid}.bin",
                original_name="题目截图.png",
                ocr_status="done" if text else "none",
                ocr_text=text,
                ocr_engine="fixture" if text else None,
            )
            db.add(asset)
            await db.flush()
            await storage.put_blob(db, asset, b"fake-image-bytes")
            await db.commit()
            return asset.id

    return run(seed())


def tool_state(user, asset_ids=()):
    return ToolState(allowed_asset_ids=set(asset_ids))


def bank_item(number, *, verified=True, source_key=None, year=2030, text=None):
    options = [{"key": key, "text": f"选项 {key}"} for key in "ABCD"]
    return ContentItem(
        subject="math",
        kind="exercise",
        source_type="bank",
        created_by=None,
        source_key=source_key or f"gaokao-math:{year}:fixture:q{number:02d}",
        difficulty=2,
        verification_status="verified" if verified else "pending",
        stem={
            "question_format": "single_choice",
            "title": f"合成题 {number}",
            "text": text or f"合成题面 {number}：求函数定义域",
            "options": options,
            "blank_count": 0,
            "subquestion_count": 0,
            "figures": [],
            "source": {"year": year, "paper": "fixture", "number": number},
            "scoring": {"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
            "needs_review": False,
            "warnings": [],
        },
        answer={"kind": "single", "value": "B"},
        explanation={"text": "参考解析：先求定义域。"},
        knowledge_point_ids=[],
    )


def test_learning_profile_and_mistakes_are_user_scoped(client):
    users = seed_users(client)
    other = users["uid-other"]

    async def seed():
        async with SessionLocal() as db:
            student = await db.scalars(select(User).where(User.authentik_uid == "uid-student"))
            student = student.one()
            point = KnowledgePoint(subject="math", code="kp-fixture", name="函数定义域")
            db.add(point)
            await db.flush()
            item = ContentItem(
                subject="math",
                kind="exercise",
                stem={"text": "求定义域", "knowledge": "函数定义域"},
                answer={"kind": "single", "value": "A"},
                explanation={"text": "注意分母不为零"},
                knowledge_point_ids=[point.id],
                created_by=student.id,
                verification_status="verified",
            )
            db.add(item)
            await db.flush()
            own_wrong = Attempt(
                user_id=student.id,
                content_item_id=item.id,
                raw_answer={"value": "C"},
                correct=False,
                hint_used=True,
                error_tags=["符号错误"],
                created_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
            old_wrong = Attempt(
                user_id=student.id,
                content_item_id=item.id,
                raw_answer={"value": "D"},
                correct=False,
                created_at=datetime.now(timezone.utc) - timedelta(days=90),
            )
            foreign_wrong = Attempt(
                user_id=other.id,
                content_item_id=item.id,
                raw_answer={"value": "B"},
                correct=False,
                error_tags=["他人"],
                created_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
            newer_wrong = Attempt(
                user_id=student.id,
                content_item_id=item.id,
                raw_answer={"value": "D"},
                correct=False,
                error_tags=["计算错误"],
                created_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
            db.add_all([own_wrong, old_wrong, foreign_wrong, newer_wrong])
            db.add(
                Attempt(
                    user_id=student.id,
                    content_item_id=item.id,
                    raw_answer={"value": "A"},
                    correct=True,
                    created_at=datetime.now(timezone.utc) - timedelta(days=2),
                )
            )
            db.add_all([
                ReviewTask(
                    user_id=student.id,
                    subject="math",
                    content_item_id=item.id,
                    due_at=datetime.now(timezone.utc) - timedelta(hours=2),
                    status="pending",
                ),
                ReviewTask(
                    user_id=student.id,
                    subject="english",
                    due_at=None,
                    status="pending",
                ),
            ])
            word = Word(headword="fixture", definitions=[{"pos": "n.", "meaning": "测试"}])
            db.add(word)
            await db.flush()
            db.add_all([
                VocabState(
                    user_id=student.id,
                    word_id=word.id,
                    due_at=datetime.now(timezone.utc) - timedelta(hours=1),
                ),
            ])
            word_two = Word(headword="fixture-two", definitions=[{"pos": "n.", "meaning": "测试2"}])
            db.add(word_two)
            await db.flush()
            db.add(
                VocabState(user_id=student.id, word_id=word_two.id, due_at=None)
            )
            await db.commit()
            return point.id, item.id, own_wrong.id, newer_wrong.id, foreign_wrong.id

    point_id, item_id, own_id, newer_id, foreign_id = run(seed())

    async def check():
        async with SessionLocal() as db:
            student = users["uid-student"]
            profile = await coach_learning_tools.get_learning_profile(db, student)
            assert profile["activity"]["attempts"] == 3
            assert profile["activity"]["correct"] == 1
            assert profile["activity"]["activeDays"] >= 1
            assert profile["dueReviews"]["total"] == 2
            assert profile["dueReviews"]["vocabularyDue"] == 2
            assert len(profile["dueReviews"]["tasks"]) == 2
            assert profile["weakKnowledgePoints"][0]["knowledgePointId"] == point_id
            assert profile["weakKnowledgePoints"][0]["accuracy"] == 33
            assert profile["weakKnowledgePointScan"]["truncated"] is False

            mistakes = await coach_learning_tools.list_mistakes(
                db, student, type("A", (), {
                    "subject": None, "days": 30, "limit": 10, "cursor": None,
                })()
            )
            assert [entry["attemptId"] for entry in mistakes["items"]] == [newer_id, own_id]
            assert mistakes["items"][1]["errorType"] == "符号错误"
            assert "answer" not in mistakes["items"][0]

            page = await coach_learning_tools.list_mistakes(
                db, student, type("A", (), {
                    "subject": None, "days": 30, "limit": 1, "cursor": None,
                })()
            )
            assert page["nextCursor"] == newer_id
            second_page = await coach_learning_tools.list_mistakes(
                db, student, type("A", (), {
                    "subject": None, "days": 30, "limit": 1, "cursor": page["nextCursor"],
                })()
            )
            assert second_page["items"][0]["attemptId"] == own_id

            filtered = await coach_learning_tools.list_mistakes(
                db, student, type("A", (), {
                    "subject": "chinese", "days": 30, "limit": 10, "cursor": None,
                })()
            )
            assert filtered["items"] == []

            detail = await coach_learning_tools.read_mistake(db, student, own_id)
            assert detail["attemptId"] == own_id
            assert detail["question"] == "求定义域"
            assert detail["analysis"] == "注意分母不为零"
            with pytest.raises(ValueError, match="mistake_not_found"):
                await coach_learning_tools.read_mistake(db, student, foreign_id)

    run(check())


def test_search_my_library_respects_memory_flag_and_scope(client):
    users = seed_users(client)

    async def seed():
        async with SessionLocal() as db:
            student = users["uid-student"]
            other = users["uid-other"]
            db.add(
                LibraryResource(
                    user_id=student.id, kind="courseware", title="函数讲义", summary="数学复习",
                    status="ready", size_bytes=10, source_type="pdf",
                )
            )
            db.add(
                LibraryResource(
                    user_id=other.id, kind="courseware", title="他人讲义", summary="不应出现",
                    status="ready", size_bytes=10, source_type="pdf",
                )
            )
            db.add(
                MemoryItem(
                    user_id=student.id, kind="personal", title="我的偏好", content="先看提示",
                    subject="math",
                )
            )
            await db.commit()

    run(seed())

    async def check():
        async with SessionLocal() as db:
            student = users["uid-student"]
            without_memory = await coach_learning_tools.search_my_library(
                db, student, query="", kind=None, limit=10, use_memory=False
            )
            kinds = [entry["kind"] for entry in without_memory["items"]]
            assert "memory" not in kinds
            assert without_memory["memoryIncluded"] is False
            assert all(entry["title"] != "他人讲义" for entry in without_memory["items"])
            assert all("content" not in entry for entry in without_memory["items"])

            with_memory = await coach_learning_tools.search_my_library(
                db, student, query="偏好", kind=None, limit=10, use_memory=True
            )
            assert [entry["kind"] for entry in with_memory["items"]] == ["memory"]
            assert "content" not in with_memory["items"][0]

            with pytest.raises(ValueError, match="memory_disabled"):
                await coach_learning_tools.search_my_library(
                    db, student, query="", kind="memory", limit=10, use_memory=False
                )

    run(check())


def test_math_bank_tools_show_verified_questions_and_unlock_answers_by_attempt(client):
    users = seed_users(client)

    async def seed():
        async with SessionLocal() as db:
            verified = bank_item(1)
            pending = bank_item(2, verified=False)
            private = bank_item(3, source_key="private:math:q3")
            older = bank_item(4, year=2029, text="合成题面 4：求导")
            third = bank_item(5)
            db.add_all([verified, pending, private, older, third])
            await db.flush()
            await db.commit()
            return verified.id, verified.source_key, pending.source_key, older.source_key, third.source_key

    item_id, verified_key, pending_key, older_key, third_key = run(seed())

    async def check():
        async with SessionLocal() as db:
            student = users["uid-student"]
            args = type("A", (), {"query": "定义域", "year": None, "format": None, "limit": 10, "cursor": None})()
            result = await coach_learning_tools.search_math_bank(db, args)
            keys = [entry["source_key"] for entry in result["items"]]
            assert keys == [verified_key, third_key]
            assert result["items"][0]["answerIncluded"] is False
            assert "answer" not in result["items"][0]
            assert result["nextCursor"] is None

            first_page = await coach_learning_tools.search_math_bank(
                db, type("A", (), {"query": "", "year": None, "format": None, "limit": 2, "cursor": None})()
            )
            assert [item["source_key"] for item in first_page["items"]] == [verified_key, older_key]
            assert first_page["nextCursor"] == first_page["items"][-1]["contentItemId"]
            assert first_page["scanCursor"] >= first_page["nextCursor"]
            assert first_page["truncated"] is True
            second_page = await coach_learning_tools.search_math_bank(
                db, type("A", (), {
                    "query": "", "year": None, "format": None, "limit": 2,
                    "cursor": first_page["nextCursor"],
                })()
            )
            assert [item["source_key"] for item in second_page["items"]] == [third_key]
            assert second_page["nextCursor"] is None
            assert second_page["truncated"] is False

            by_year = await coach_learning_tools.search_math_bank(
                db, type("A", (), {"query": "", "year": 2030, "format": "single_choice", "limit": 10, "cursor": None})()
            )
            assert [item["source_key"] for item in by_year["items"]] == [verified_key, third_key]

            locked = await coach_learning_tools.read_math_bank_question(db, student, verified_key)
            assert locked["answerUnlocked"] is False
            assert "answer" not in locked and "explanation" not in locked

            db.add(Attempt(user_id=student.id, content_item_id=item_id, correct=True, raw_answer={"value": "B"}))
            await db.commit()
            unlocked = await coach_learning_tools.read_math_bank_question(db, student, verified_key)
            assert unlocked["answerUnlocked"] is True
            assert unlocked["answer"]["value"] == "B"
            assert unlocked["explanation"]["text"]

            with pytest.raises(ValueError, match="math_question_not_found"):
                await coach_learning_tools.read_math_bank_question(db, student, pending_key)

    run(check())


def test_ocr_attached_asset_owner_allowlist_cache_and_budget(client, monkeypatch):
    users = seed_users(client)
    asset_id = seed_asset("uid-student", text=None)
    cached_asset = seed_asset("uid-student", text="已识别文字")
    budget_asset = seed_asset("uid-student", text=None)
    foreign_asset = seed_asset("uid-other", text=None)
    calls = []

    async def fake_recognize(db, principal, content, mime, request_id):
        calls.append((principal.user_id, content, mime, request_id))
        return {"text": "识别结果", "engine": "fixture", "units": 1}

    monkeypatch.setattr("app.ai.ocr.recognize", fake_recognize)

    async def check():
        async with SessionLocal() as db:
            student = users["uid-student"]
            state = tool_state(student, [asset_id, cached_asset])
            first = await execute_tool(
                db, student, "ocr_attached_asset", json.dumps({"assetId": asset_id}),
                use_memory=False, request_id="req", call_id="c1", state=state,
            )
            assert first["text"] == "识别结果" and first["cached"] is False
            assert state.ocr_executions == 1 and len(calls) == 1
            row = await db.get(Asset, asset_id)
            assert row.ocr_status == "done" and row.ocr_text == "识别结果"

            second = await execute_tool(
                db, student, "ocr_attached_asset", json.dumps({"assetId": asset_id}),
                use_memory=False, request_id="req", call_id="c2", state=state,
            )
            assert second["cached"] is True and len(calls) == 1

            cached = await execute_tool(
                db, student, "ocr_attached_asset", json.dumps({"assetId": cached_asset}),
                use_memory=False, request_id="req", call_id="c3", state=state,
            )
            assert cached["cached"] is True and cached["text"] == "已识别文字"
            assert len(calls) == 1

            with pytest.raises(ValueError, match="asset_not_attached"):
                await execute_tool(
                    db, student, "ocr_attached_asset", json.dumps({"assetId": foreign_asset}),
                    use_memory=False, request_id="req", call_id="c4", state=state,
                )
            foreign_state = tool_state(users["uid-other"], [foreign_asset])
            with pytest.raises(ValueError, match="asset_not_found"):
                await coach_learning_tools.ocr_attached_asset(
                    db, student, asset_id=foreign_asset, state=foreign_state, request_id="req"
                )
            exhausted = tool_state(student, [budget_asset])
            exhausted.ocr_executions = 1
            with pytest.raises(ValueError, match="asset_ocr_budget_exhausted"):
                await coach_learning_tools.ocr_attached_asset(
                    db, student, asset_id=budget_asset, state=exhausted, request_id="req"
                )

    run(check())


def test_ocr_budget_and_unsupported_media_do_not_call_upstream(client, monkeypatch):
    users = seed_users(client)
    image_id = seed_asset("uid-student", text=None)
    text_id = seed_asset("uid-student", text=None, mime="text/plain")
    calls = []

    async def fake_recognize(*args, **kwargs):
        calls.append(args)
        return {"text": "x", "engine": "fixture", "units": 0}

    monkeypatch.setattr("app.ai.ocr.recognize", fake_recognize)

    async def check():
        async with SessionLocal() as db:
            student = users["uid-student"]
            state = tool_state(student, [image_id, text_id])
            with pytest.raises(ValueError, match="asset_ocr_unsupported"):
                await coach_learning_tools.ocr_attached_asset(
                    db, student, asset_id=text_id, state=state, request_id="r"
                )
            state.ocr_executions = 1
            with pytest.raises(ValueError, match="asset_ocr_budget_exhausted"):
                await coach_learning_tools.ocr_attached_asset(
                    db, student, asset_id=image_id, state=state, request_id="r"
                )
            assert calls == []

    run(check())


def test_read_mistake_output_is_hard_capped(client):
    users = seed_users(client)

    async def seed():
        async with SessionLocal() as db:
            student = await db.scalars(select(User).where(User.authentik_uid == "uid-student"))
            student = student.one()
            item = ContentItem(
                subject="math",
                kind="exercise",
                stem={"text": "题干" * 4000, "knowledge": "函数"},
                answer={"kind": "solution", "text": "答案" * 4000},
                explanation={"text": "解析" * 4000},
                created_by=student.id,
                verification_status="verified",
            )
            db.add(item)
            await db.flush()
            attempt = Attempt(
                user_id=student.id,
                content_item_id=item.id,
                raw_answer={"blob": "作答" * 4000},
                correct=False,
                created_at=datetime.now(timezone.utc),
            )
            db.add(attempt)
            await db.commit()
            return attempt.id

    attempt_id = run(seed())

    async def check():
        async with SessionLocal() as db:
            result = await coach_learning_tools.read_mistake(
                db, users["uid-student"], attempt_id
            )
            assert len(json.dumps(result, ensure_ascii=False)) <= 4000

    run(check())


def test_read_math_bank_question_output_hard_capped_with_large_answer(client):
    users = seed_users(client)

    async def seed():
        async with SessionLocal() as db:
            student = await db.scalars(select(User).where(User.authentik_uid == "uid-student"))
            student = student.one()
            item = bank_item(9, text="题干" * 4000)
            item.answer = {"kind": "solution", "text": "答案" * 4000}
            item.explanation = {"text": "解析" * 4000}
            db.add(item)
            await db.flush()
            db.add(
                Attempt(
                    user_id=student.id,
                    content_item_id=item.id,
                    correct=True,
                    raw_answer={"value": "B"},
                )
            )
            await db.commit()
            return item.source_key

    source_key = run(seed())

    async def check():
        async with SessionLocal() as db:
            result = await coach_learning_tools.read_math_bank_question(
                db, users["uid-student"], source_key
            )
            assert result["answerUnlocked"] is True
            assert len(json.dumps(result, ensure_ascii=False)) <= 4000

    run(check())


def test_search_math_bank_fit_trim_keeps_cursor_on_last_returned_item(client):
    seed_users(client)

    async def seed():
        async with SessionLocal() as db:
            for number in range(1, 12):
                item = bank_item(number, text=f"题干 {number}")
                item.stem["title"] = "长标题" * 1200
                db.add(item)
            await db.commit()
            return [item.id for item in (await db.scalars(select(ContentItem))).all()]

    item_ids = run(seed())

    async def check():
        async with SessionLocal() as db:
            result = await coach_learning_tools.search_math_bank(
                db, type("A", (), {
                    "query": "", "year": None, "format": None, "limit": 10, "cursor": None,
                })()
            )
            assert len(result["items"]) < 10
            assert result["nextCursor"] == result["items"][-1]["contentItemId"]
            assert result["scanCursor"] == max(item_ids)
            assert result["truncated"] is True
            follow = await coach_learning_tools.search_math_bank(
                db, type("A", (), {
                    "query": "", "year": None, "format": None, "limit": 10,
                    "cursor": result["nextCursor"],
                })()
            )
            assert follow["items"]
            assert follow["items"][0]["contentItemId"] > result["nextCursor"]

    run(check())
