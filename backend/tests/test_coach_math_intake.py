import asyncio
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.engine import SessionLocal
from app.models import ContentItem, LibraryResource, User
from app.services import coach_tools
from app.services.coach_tools import ToolState, execute_tool, runtime_tool_schemas, valid_tool_payload
from app.services.web_fetch import WebFetchError
from tests.conftest import auth_headers
from tests.test_coach_tools import user_context


def _user(client, uid="intake-student"):
    client.get("/api/v1/coach/sessions", headers=auth_headers(uid=uid, username=uid))

    async def load():
        async with SessionLocal() as db:
            return user_context(await db.scalar(select(User).where(User.authentik_uid == uid)))

    return asyncio.run(load())


def test_fetch_tool_without_search_provider_and_flag_gate(client, monkeypatch):
    from app.services import web_captures

    user = _user(client)
    monkeypatch.setattr(coach_tools, "search_available", lambda: False)
    names = {entry["function"]["name"] for entry in runtime_tool_schemas(False, True)}
    assert {"fetch_web_resource", "read_web_capture", "propose_math_questions"} <= names
    assert "search_web" not in names and "read_web_page" not in names
    assert "fetch_web_resource" not in {entry["function"]["name"] for entry in runtime_tool_schemas(False, False)}
    assert valid_tool_payload({"tools": runtime_tool_schemas(False, True)})
    calls = []

    async def capture(db, current_user, url):
        calls.append((current_user.id, url))
        return {
            "id": 7, "title": "合成资料", "url": url, "mime": "text/plain",
            "sha256": "a" * 64, "text_length": 5, "extraction_status": "ready",
            "truncated": False, "text": "合成题干", "links": [],
        }

    monkeypatch.setattr(web_captures, "capture_url", capture)

    async def check():
        async with SessionLocal() as db:
            state = ToolState()
            args = json.dumps({"url": "https://example.com/paper"})
            for call_id in ("first", "second"):
                result = await execute_tool(
                    db, user, "fetch_web_resource", args, use_memory=False, use_search=True,
                    request_id="intake", call_id=call_id, state=state,
                )
                assert result["id"] == 7
            assert len(calls) == 1
            assert state.artifacts == [{
                "type": "web_capture", "title": "合成资料", "captureId": 7,
                "url": "https://example.com/paper", "mime": "text/plain", "sha256": "a" * 64,
                "textLength": 5, "extractionStatus": "ready", "truncated": False,
            }]
            with pytest.raises(ValueError, match="search_disabled"):
                await execute_tool(
                    db, user, "fetch_web_resource", args, use_memory=False, use_search=False,
                    request_id="off", call_id="third", state=ToolState(),
                )
            assert len(calls) == 1

    asyncio.run(check())


def test_math_proposal_creates_private_draft_without_shared_bank_write(client):
    user = _user(client)
    other = _user(client, "other-intake-student")

    async def check():
        async with SessionLocal() as db:
            capture = LibraryResource(
                user_id=user.id, kind="web_capture", title="合成原文", size_bytes=200,
                source_type="web_fetch", status="ready", payload={
                    "url": "https://example.com/paper", "requested_url": "https://example.com/paper",
                    "sha256": "b" * 64, "text": "合成题面：1+1 等于几？",
                    "fetched_at": "2026-11-27T16:00:00+00:00", "extraction_status": "ready",
                },
            )
            db.add(capture)
            await db.commit()
            capture_id = capture.id
            args = json.dumps({
                "title": "合成候选", "revision": "20261128010101", "year": 2030,
                "paper": "fixture", "questions": [{"capture_id": capture_id, "record": {
                    "stem": {"question_format": "fill_blank", "title": "合成题", "text": "1+1=____",
                             "blank_count": 1, "source": {"number": 1}},
                    "answer": {"kind": "fill", "blanks": [["2"]]},
                }}],
            }, ensure_ascii=False)
            state = ToolState()
            result = await execute_tool(
                db, user, "propose_math_questions", args, use_memory=False, use_search=False,
                request_id="proposal", call_id="propose", state=state,
            )
            assert result["public_bank_written"] is False
            assert await db.scalar(select(func.count()).select_from(ContentItem)) == 0
            draft = await db.get(LibraryResource, result["draft_id"])
            assert draft.user_id == user.id and draft.kind == "math_bank_draft"
            assert state.artifacts[0]["type"] == "math_bank_draft"
            assert state.artifacts[0]["status"] == "draft"
            with pytest.raises((HTTPException, WebFetchError)) as exc:
                await execute_tool(
                    db, other, "propose_math_questions", args, use_memory=False, use_search=True,
                    request_id="foreign", call_id="propose", state=ToolState(),
                )
            assert exc.value.status_code == 404

    asyncio.run(check())


def test_contract_exposes_unknowns_and_never_offers_apply_tool(client):
    user = _user(client)

    async def check():
        async with SessionLocal() as db:
            result = await execute_tool(
                db, user, "get_math_bank_contract", "{}", use_memory=False,
                request_id="contract", call_id="contract", state=ToolState(),
            )
            assert result["schema"]["$defs"]["QuestionStem"]["properties"]["difficulty_status"]
            assert all("apply" not in entry["function"]["name"] for entry in runtime_tool_schemas(True, True))
            proposal_schema = coach_tools.ProposeMathArguments.model_json_schema()["properties"]
            assert "license" not in proposal_schema and "permission_evidence" not in proposal_schema

    asyncio.run(check())


def test_capture_tool_limits_context_and_keeps_paging_metadata(client, monkeypatch):
    from app.services import web_captures

    user = _user(client)

    async def capture(db, current_user, url):
        return {
            "id": 8, "title": "长原文", "url": url, "mime": "text/plain",
            "sha256": "c" * 64, "text_length": 30000, "extraction_status": "ready",
            "truncated": False, "text": "题" * 20000, "links": [],
        }

    monkeypatch.setattr(web_captures, "capture_url", capture)

    async def check():
        async with SessionLocal() as db:
            state = ToolState()
            result = await execute_tool(
                db, user, "fetch_web_resource", json.dumps({"url": "https://example.com/long"}),
                use_memory=False, use_search=True, request_id="long", call_id="fetch", state=state,
            )
            assert len(result["text"]) == 4000 and result["next_offset"] == 4000
            assert result["text_length"] == 30000 and result["tool_preview"] is True
            assert state.capture_text_chars == 4000
            assert state.artifacts[0]["truncated"] is False

    asyncio.run(check())


def test_capture_text_budget_is_shared_across_calls_in_one_turn(client, monkeypatch):
    from app.services import web_captures

    user = _user(client)
    calls = []

    async def capture(db, current_user, url):
        calls.append(url)
        return {
            "id": len(calls), "title": f"原文 {len(calls)}", "url": url, "mime": "text/plain",
            "sha256": (str(len(calls)) * 64)[:64], "text_length": 50000,
            "extraction_status": "ready", "truncated": False, "text": "题" * 20000, "links": [],
        }

    monkeypatch.setattr(web_captures, "capture_url", capture)

    async def check():
        async with SessionLocal() as db:
            state = ToolState()
            total = 0
            lengths = []
            for index in range(7):
                result = await execute_tool(
                    db, user, "fetch_web_resource",
                    json.dumps({"url": f"https://example.com/paper-{index}"}),
                    use_memory=False, use_search=True, request_id="budget", call_id=f"fetch-{index}", state=state,
                )
                lengths.append(len(result["text"]))
                total += len(result["text"])
            assert lengths[:6] == [4000] * 6
            assert lengths[6] == 0 and total == 24000
            assert state.capture_text_chars == 24000

    asyncio.run(check())
