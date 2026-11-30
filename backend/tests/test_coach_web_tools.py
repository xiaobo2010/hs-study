import asyncio
import json

import pytest
from sqlalchemy import select

from app.ai import providers
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import CoachMessage, User
from app.services import coach_context_cache, coach_tools
from app.services.coach_tools import (
    ToolState, execute_tool, runtime_tool_schemas, tool_schemas, valid_tool_payload,
)
from tests.conftest import auth_headers
from tests.test_coach_chat import create_session, make_fake_stream, parse_data_frames, stream_chat
from tests.test_coach_tools import completion, fake_completions, tool_call


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    monkeypatch.setattr(coach_context_cache, "_cache", coach_context_cache.ContextCache())


SEARCHED_AT = "2026-11-27T08:00:00+00:00"
FETCHED_AT = "2026-11-27T08:05:00+00:00"


def install_web(monkeypatch, *, results=None, page=None, error=None, available=True):
    calls = []

    async def fake_search_web(query, max_results=5, time_range=None, *, user_id=None):
        calls.append(("search", query, max_results, time_range, user_id))
        if error:
            raise coach_tools.WebSearchError(error, 502)
        return {
            "provider": "tavily", "query": query, "searched_at": SEARCHED_AT,
            "request_id": "tavily-req", "results": results or [],
        }

    async def fake_extract_web(url, *, user_id=None):
        calls.append(("extract", url, user_id))
        if error:
            raise coach_tools.WebSearchError(error, 502)
        return page or {}

    monkeypatch.setattr(coach_tools, "search_web", fake_search_web)
    monkeypatch.setattr(coach_tools, "extract_web", fake_extract_web)
    monkeypatch.setattr(coach_tools, "search_available", lambda: available)
    return calls


def user_context(user):
    return CurrentUser(id=user.id, role=user.role, plan=user.plan,
                       username=user.username, authentik_uid=user.authentik_uid, email=None, name=None)


def seed_user(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())

    async def load():
        async with SessionLocal() as db:
            return user_context((await db.scalars(select(User))).one())

    return run(load())


def test_web_schemas_are_static_for_gateway_but_runtime_respects_flags(monkeypatch):
    static = tool_schemas(True, True)
    names = [entry["function"]["name"] for entry in static]
    assert {"search_web", "read_web_page"} <= set(names)
    assert valid_tool_payload({"tools": static, "tool_choice": "auto"})
    assert "search_web" not in [entry["function"]["name"] for entry in tool_schemas(True, False)]
    without_memory = [entry["function"]["name"] for entry in tool_schemas(False, True)]
    assert "search_web" in without_memory and "search_memories" not in without_memory

    install_web(monkeypatch, available=False)
    assert "search_web" not in [entry["function"]["name"] for entry in runtime_tool_schemas(True, True)]
    assert valid_tool_payload({"tools": static, "tool_choice": "auto"})


def test_search_web_artifact_is_clean_deduped_and_reused_within_turn(client, monkeypatch):
    calls = install_web(monkeypatch, results=[
        {"title": "A", "url": "https://example.com/a", "content": "alpha" * 400,
         "published_date": "2026-11-01", "score": 0.91},
        {"title": "duplicate", "url": "https://example.com/a", "content": "again"},
        {"title": "bad", "url": "javascript:alert(1)", "content": "x"},
        {"title": "B", "url": "https://example.com/b", "content": "beta", "score": "NaN"},
    ])
    user = seed_user(client)

    async def check():
        async with SessionLocal() as db:
            state = ToolState()
            first = await execute_tool(
                db, user, "search_web", json.dumps({"query": "作文素材", "topK": 5}),
                use_memory=False, use_search=True, request_id="req", call_id="one", state=state,
            )
            second = await execute_tool(
                db, user, "search_web", json.dumps({"query": "作文素材", "topK": 5}),
                use_memory=False, use_search=True, request_id="req", call_id="two", state=state,
            )
            assert first == second
            assert len(calls) == 1 and calls[0][4] == user.id
            assert [item["url"] for item in first["results"]] == [
                "https://example.com/a", "https://example.com/b",
            ]
            assert len(first["results"][0]["content"]) == 2000
            assert first["results"][0]["truncated"] is False
            assert first["results"][1]["score"] is None
            artifact = state.artifacts[0]
            assert set(artifact) == {
                "type", "title", "query", "provider", "searchedAt", "requestId",
                "truncated", "results",
            }
            assert artifact["type"] == "web_sources" and artifact["title"] == "网页来源"
            assert artifact["query"] == "作文素材" and artifact["provider"] == "tavily"
            assert artifact["searchedAt"] == SEARCHED_AT and artifact["requestId"] == "tavily-req"
            assert artifact["truncated"] is False
            assert len(state.artifacts) == 1

    run(check())


def test_search_web_respects_use_search_flag(client):
    user = seed_user(client)

    async def check():
        async with SessionLocal() as db:
            with pytest.raises(ValueError, match="search_disabled"):
                await execute_tool(
                    db, user, "search_web", json.dumps({"query": "x"}), use_memory=True,
                    use_search=False, request_id="req", call_id="one", state=ToolState(),
                )

    run(check())


def test_search_success_persists_artifact_and_emits_sse(client, monkeypatch):
    install_web(monkeypatch, results=[
        {"title": "素材一", "url": "https://example.com/material", "content": "真实内容",
         "published_date": "2026-11-20", "score": 0.88},
    ])
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    rounds = fake_completions(monkeypatch, [
        completion([tool_call("search_web", {"query": "作文素材", "topK": 1})]),
        completion(),
    ])
    session = create_session(client)
    frames = parse_data_frames(stream_chat(
        client, session["id"], {"content": "找点素材", "useMemory": False, "useSearch": True},
    ))
    artifact = next(
        frame["artifact"] for frame in frames
        if isinstance(frame, dict) and frame.get("type") == "coach_artifact"
    )
    assert artifact["type"] == "web_sources" and artifact["title"] == "网页来源"
    assert artifact["provider"] == "tavily" and artifact["searchedAt"] == SEARCHED_AT
    assert artifact["results"] == [{
        "title": "素材一", "url": "https://example.com/material", "content": "真实内容",
        "truncated": False, "publishedDate": "2026-11-20", "score": 0.88,
    }]
    assert "search_web" in [tool["function"]["name"] for tool in rounds[0]["tools"]]
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    message = detail["messages"][-1]
    assert message["meta"]["artifacts"] == [artifact]
    assert message["meta"]["contextCache"]["useSearch"] is True
    assert {"round": 1, "name": "search_web", "code": "success"}.items() <= message["meta"]["toolEvents"][0].items()


def test_failed_search_has_no_fake_sources_and_sanitized_error(client, monkeypatch):
    install_web(monkeypatch, error="WEB_SEARCH_RATE_LIMITED")
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    rounds = fake_completions(monkeypatch, [
        completion([tool_call("search_web", {"query": "真题"})]),
        completion(),
    ])
    session = create_session(client)
    frames = parse_data_frames(stream_chat(
        client, session["id"], {"content": "搜真题", "useMemory": True, "useSearch": True},
    ))
    assert not any(isinstance(frame, dict) and frame.get("type") == "coach_artifact" for frame in frames)
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    message = detail["messages"][-1]
    assert message["meta"]["artifacts"] == []
    assert message["meta"]["toolEvents"][0]["code"] == "WEB_SEARCH_RATE_LIMITED"
    tool_message = next(item for item in rounds[1]["messages"] if item["role"] == "tool")
    payload = json.loads(tool_message["content"])
    assert payload == {"error": {"code": "WEB_SEARCH_RATE_LIMITED"}}
    assert "WEB_SEARCH_RATE_LIMITED" in rounds[1]["messages"][-1]["content"]
    assert "search_web" in [tool["function"]["name"] for tool in rounds[0]["tools"]]


def test_read_web_page_returns_single_source_artifact(client, monkeypatch):
    calls = install_web(monkeypatch, page={
        "provider": "tavily", "title": "文章标题", "url": "https://example.com/article",
        "content": "正" * 5000, "fetched_at": FETCHED_AT, "request_id": "tavily-extract",
        "truncated": True,
    })
    user = seed_user(client)

    async def check():
        async with SessionLocal() as db:
            state = ToolState()
            result = await execute_tool(
                db, user, "read_web_page", json.dumps({"url": "https://example.com/article"}),
                use_memory=False, use_search=True, request_id="req", call_id="one", state=state,
            )
            assert calls == [("extract", "https://example.com/article", user.id)]
            artifact = state.artifacts[0]
            assert artifact["type"] == "web_sources" and artifact["query"] == "https://example.com/article"
            assert artifact["fetchedAt"] == FETCHED_AT and artifact["searchedAt"] == FETCHED_AT
            assert len(artifact["results"]) == 1
            assert artifact["results"][0]["url"] == "https://example.com/article"
            assert len(artifact["results"][0]["content"]) == 4000
            assert artifact["results"][0]["truncated"] is True and artifact["truncated"] is True
            assert len(result["content"]) == 4000 and result["truncated"] is True
            with pytest.raises(ValueError, match="invalid_web_url"):
                await execute_tool(
                    db, user, "read_web_page", json.dumps({"url": "javascript:alert(1)"}),
                    use_memory=False, use_search=True, request_id="req", call_id="two", state=state,
                )

    run(check())


def test_replay_meta_carries_use_search_digest(client, monkeypatch):
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    fake_completions(monkeypatch, [completion()])
    session = create_session(client)
    headers = {**auth_headers(), "Idempotency-Key": "web-toggle"}
    body = {"content": "你好", "useMemory": False, "useSearch": False}
    url = f"/api/v1/coach/sessions/{session['id']}/chat"
    first = client.post(url, headers=headers, json=body)
    replay = client.post(url, headers=headers, json=body)
    assert first.status_code == replay.status_code == 200
    frames = parse_data_frames(replay.text)
    assert frames[0]["contextCache"] == {"hit": False, "useSearch": False}
    assert frames[0]["useSearch"] is False
    async def check():
        async with SessionLocal() as db:
            message = (await db.scalars(select(CoachMessage).where(
                CoachMessage.role == "assistant"))).one()
            assert message.meta["contextCache"]["useSearch"] is False
    run(check())


def test_new_read_only_tools_are_not_filtered_by_web_or_memory_flags():
    offline = [entry["function"]["name"] for entry in tool_schemas(False, False)]
    assert "search_math_bank" in offline
    assert "get_learning_profile" in offline
    assert "search_my_library" in offline
    assert "search_web" not in offline and "read_web_page" not in offline
