import asyncio
import json

import pytest
from sqlalchemy import select

from app.ai import providers
from app.ai.providers import ModelRoute, UpstreamError
from app.db.engine import SessionLocal
from app.models import MemoryItem, User
from app.models.ai import AiModel
from app.models.asset import Asset
from app.models.library import Courseware, LibraryResource
from app.services import coach_context_cache
from tests.conftest import auth_headers
from tests.test_coach_chat import create_session, parse_data_frames, stream_chat

PREMIUM = auth_headers(uid="uid-premium", username="premium", groups="study-users,study-premium")
OTHER = auth_headers(uid="uid-other", username="other")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    monkeypatch.setattr(coach_context_cache, "_cache", coach_context_cache.ContextCache())


def user_id(uid="uid-student"):
    async def load():
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return run(load())


def configure_models(**updates):
    async def apply():
        async with SessionLocal() as db:
            for name, values in updates.items():
                row = await db.scalar(select(AiModel).where(AiModel.name == name))
                if row is None:
                    row = AiModel(name=name, rate=1, enabled=True)
                    db.add(row)
                for key, value in values.items():
                    setattr(row, key, value)
            await db.commit()

    run(apply())


def disable_all_models():
    async def apply():
        async with SessionLocal() as db:
            for row in (await db.scalars(select(AiModel))).all():
                row.enabled = False
            await db.commit()

    run(apply())


def frame(payload):
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode()


def simple_stream(captured, deltas=("回答",)):
    def stream(payload, meta, invocation=None):
        captured.append(payload)
        meta["content_type"] = "text/event-stream"

        async def gen():
            if payload.get("tools"):
                yield frame({"error": {"code": "AI_TOOLS_UNSUPPORTED", "message": "no tools"}})
                yield b"data: [DONE]\n\n"
                return
            for delta in deltas:
                yield frame({"choices": [{"delta": {"content": delta}}]})
            yield frame({"choices": [], "usage": {"total_tokens": 10}})
            yield b"data: [DONE]\n\n"

        return gen()

    return stream


def tool_reasoning_stream(captured, reasoning="先判断题目结构"):
    state = {"tools": 0}

    def stream(payload, meta, invocation=None):
        captured.append(payload)
        meta["content_type"] = "text/event-stream"

        async def gen():
            if payload.get("tools"):
                state["tools"] += 1
                if state["tools"] == 1:
                    yield frame({"choices": [{"delta": {"reasoning_content": reasoning}}]})
                    yield frame({"choices": [{"delta": {"tool_calls": [{
                        "index": 0,
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "plot_function",
                            "arguments": json.dumps({"expression": "x^2"}),
                        },
                    }]}}]})
                    yield frame({"choices": [], "usage": {"total_tokens": 10}})
                    yield b"data: [DONE]\n\n"
                    return
                yield frame({"choices": [{"delta": {"content": "最终回答"}}]})
                yield frame({"choices": [], "usage": {"total_tokens": 10}})
                yield b"data: [DONE]\n\n"
                return
            yield frame({"choices": [{"delta": {"content": "最终回答"}}]})
            yield b"data: [DONE]\n\n"

        return gen()

    return stream


def create_session_for(client, headers, **body):
    response = client.post("/api/v1/coach/sessions", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def stream_chat_for(client, session_id, headers, body):
    with client.stream(
        "POST", f"/api/v1/coach/sessions/{session_id}/chat", headers=headers, json=body
    ) as response:
        assert response.status_code == 200, response.read().decode()
        raw = b"".join(response.iter_bytes())
    return raw.decode("utf-8")


def seed_library():
    async def seed():
        async with SessionLocal() as db:
            student = (
                await db.execute(select(User).where(User.authentik_uid == "uid-student"))
            ).scalar_one()
            memory = MemoryItem(
                user_id=student.id,
                kind="personal",
                title="我的偏好",
                content="喜欢先画图再列式",
                status="active",
            )
            asset = Asset(
                user_id=student.id,
                mime="image/png",
                size_bytes=10,
                sha256="a" * 64,
                filename="a.png",
                original_name="题目截图.png",
                ocr_status="done",
                ocr_text="图片识别文字：已知函数 f(x)=x^2",
            )
            failed_asset = Asset(
                user_id=student.id,
                mime="image/png",
                size_bytes=10,
                sha256="b" * 64,
                filename="b.png",
                original_name="未识别.png",
                ocr_status="failed",
            )
            resource = LibraryResource(
                user_id=student.id,
                kind="courseware",
                title="函数课件",
                summary="课件摘要",
                status="ready",
                size_bytes=100,
                source_type="upload",
            )
            db.add_all([memory, asset, failed_asset, resource])
            await db.flush()
            db.add(
                Courseware(
                    resource_id=resource.id,
                    user_id=student.id,
                    source_type="pdf",
                    original_name="函数.pdf",
                    status="ready",
                    page_count=2,
                    converted_bytes=100,
                    pages=[
                        {"number": 1, "title": "第一页", "text": "课件正文一", "html": "<p>一</p>"},
                        {"number": 2, "title": "第二页", "text": "课件正文二", "html": "<p>二</p>"},
                    ],
                )
            )
            await db.commit()
            return {
                "memory": f"memory:{memory.id}",
                "asset": f"asset:{asset.id}",
                "failed": f"asset:{failed_asset.id}",
                "courseware": f"courseware:{resource.id}",
                "memory_raw": memory.id,
            }

    return run(seed())


def test_default_model_resolves_to_enabled_registry_row(client, monkeypatch):
    configure_models(
        **{
            "test-model": {"enabled": False},
            "deepseek-flash": {
                "enabled": True,
                "capabilities": ["text", "reasoning", "thinking_toggle"],
                "reasoning_efforts": ["low", "high"],
                "default_reasoning_effort": "high",
            },
        }
    )
    body = client.get("/api/v1/ai/models", headers=auth_headers()).json()
    assert body["default"] == "deepseek-flash"
    assert body["modelInfo"]["deepseek-flash"]["thinkingToggle"] is True
    assert client.get("/api/v1/ai/pricing", headers=auth_headers()).json()["defaultModel"] == "deepseek-flash"

    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", simple_stream(captured))
    session = create_session(client)
    stream_chat(client, session["id"], {"content": "你好", "useMemory": False})
    assert captured[-1]["model"] == "deepseek-flash"


def test_explicit_disabled_model_is_rejected(client, monkeypatch):
    configure_models(**{"test-model": {"enabled": False}})
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", simple_stream(captured))
    session = create_session(client)
    response = client.post(
        f"/api/v1/coach/sessions/{session['id']}/chat",
        headers=auth_headers(),
        json={"content": "你好", "model": "test-model"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "coach_model_unavailable"
    assert captured == []

    direct = client.post(
        "/api/v1/ai/chat/completions",
        headers=auth_headers(),
        json={"model": "test-model", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert direct.status_code == 400
    assert direct.json()["error"]["code"] == "AI_MODEL_NOT_ALLOWED"


def test_no_enabled_model_reports_clear_errors(client):
    disable_all_models()
    assert client.get("/api/v1/ai/models", headers=auth_headers()).json()["default"] is None
    direct = client.post(
        "/api/v1/ai/chat/completions",
        headers=auth_headers(),
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert direct.status_code == 503
    assert direct.json()["error"]["code"] == "AI_NO_MODEL_CONFIGURED"
    session = create_session(client)
    response = client.post(
        f"/api/v1/coach/sessions/{session['id']}/chat",
        headers=auth_headers(),
        json={"content": "你好"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "coach_model_unavailable"


def test_plan_gate_and_tool_rounds_share_model_and_reasoning(client, monkeypatch):
    configure_models(
        **{
            "deepseek-flash": {
                "enabled": True,
                "min_plan": "premium",
                "capabilities": ["text", "reasoning", "thinking_toggle"],
                "reasoning_efforts": ["low", "high"],
                "default_reasoning_effort": "high",
            }
        }
    )
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", tool_reasoning_stream(captured))
    free_session = create_session(client)
    denied = client.post(
        f"/api/v1/coach/sessions/{free_session['id']}/chat",
        headers=auth_headers(),
        json={"content": "你好", "model": "deepseek-flash", "reasoningEnabled": True},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "plan_required"
    assert captured == []

    session = create_session_for(client, PREMIUM)
    raw = stream_chat_for(
        client,
        session["id"],
        PREMIUM,
        {
            "content": "画个图",
            "useMemory": False,
            "model": "deepseek-flash",
            "reasoningEnabled": True,
            "reasoningEffort": "low",
        },
    )
    frames = parse_data_frames(raw)
    assert frames[0]["type"] == "coach_meta"
    assert len(captured) == 2
    for payload in captured:
        assert payload["model"] == "deepseek-flash"
        assert payload["reasoningEnabled"] is True
        assert payload["reasoningEffort"] == "low"
    assistant_messages = [
        message
        for message in captured[1]["messages"]
        if message.get("role") == "assistant" and message.get("tool_calls")
    ]
    assert assistant_messages
    assert assistant_messages[0]["reasoning_content"] == "先判断题目结构"


def test_reasoning_controls_follow_capability_protocol():
    toggle = ModelRoute(
        candidates=(),
        upstream_model="upstream",
        capabilities=frozenset({"text", "reasoning", "thinking_toggle"}),
        reasoning_efforts=("low", "high"),
        default_reasoning_effort="high",
    )
    plain_reasoning = ModelRoute(
        candidates=(),
        upstream_model="upstream",
        capabilities=frozenset({"text", "reasoning"}),
        reasoning_efforts=("low", "high"),
        default_reasoning_effort="high",
    )
    no_reasoning = ModelRoute(candidates=(), upstream_model="upstream", capabilities=frozenset({"text"}))
    toggle_only = ModelRoute(
        candidates=(),
        upstream_model="upstream",
        capabilities=frozenset({"text", "thinking_toggle"}),
    )

    body = providers._apply_route({"reasoningEnabled": False}, toggle)
    assert "reasoning_effort" not in body
    assert body["thinking"] == {"type": "disabled"}

    body = providers._apply_route({}, toggle)
    assert body["reasoning_effort"] == "high"
    assert "thinking" not in body

    body = providers._apply_route({"reasoningEnabled": True}, toggle)
    assert body["reasoning_effort"] == "high"
    assert body["thinking"] == {"type": "enabled"}

    with pytest.raises(UpstreamError):
        providers._apply_route({"reasoningEnabled": False, "reasoningEffort": "high"}, toggle)

    body = providers._apply_route({"reasoningEnabled": False}, toggle_only)
    assert body["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in body

    body = providers._apply_route({"reasoningEnabled": True}, toggle_only)
    assert body["thinking"] == {"type": "enabled"}
    assert "reasoning_effort" not in body

    with pytest.raises(UpstreamError):
        providers._apply_route({"reasoningEffort": "low"}, toggle_only)

    body = providers._apply_route({"reasoningEnabled": False}, plain_reasoning)
    assert body["reasoning_effort"] == "high"
    assert "thinking" not in body

    body = providers._apply_route(
        {"reasoningEnabled": False, "reasoningEffort": "low"}, plain_reasoning
    )
    assert body["reasoning_effort"] == "low"
    assert "thinking" not in body

    with pytest.raises(UpstreamError):
        providers._apply_route({"reasoningEnabled": True}, plain_reasoning)

    body = providers._apply_route({"reasoningEnabled": False}, no_reasoning)
    assert "reasoning_effort" not in body and "thinking" not in body

    with pytest.raises(UpstreamError):
        providers._apply_route({"reasoningEffort": "low"}, no_reasoning)


def test_coach_rejects_invalid_reasoning_controls(client, monkeypatch):
    configure_models(
        **{
            "plain-model": {"enabled": True, "capabilities": ["text"]},
            "toggle-only": {"enabled": True, "capabilities": ["text", "thinking_toggle"]},
            "reasoning-only": {
                "enabled": True,
                "capabilities": ["text", "reasoning"],
                "reasoning_efforts": ["low", "high"],
                "default_reasoning_effort": "high",
            },
            "deepseek-flash": {
                "enabled": True,
                "capabilities": ["text", "reasoning", "thinking_toggle"],
                "reasoning_efforts": ["low", "high"],
                "default_reasoning_effort": "high",
            },
        }
    )
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", simple_stream(captured))
    session = create_session(client)
    cases = [
        ({"model": "plain-model", "reasoningEnabled": True}, "coach_reasoning_unsupported"),
        ({"model": "plain-model", "reasoningEffort": "low"}, "coach_reasoning_unsupported"),
        (
            {"model": "deepseek-flash", "reasoningEnabled": False, "reasoningEffort": "high"},
            "coach_reasoning_conflict",
        ),
        ({"model": "deepseek-flash", "reasoningEffort": "max"}, "coach_reasoning_unsupported"),
    ]
    for extra, code in cases:
        response = client.post(
            f"/api/v1/coach/sessions/{session['id']}/chat",
            headers=auth_headers(),
            json={"content": "你好", **extra},
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == code
    assert captured == []

    stream_chat(
        client,
        session["id"],
        {"content": "普通模型默认关闭", "useMemory": False, "model": "plain-model", "reasoningEnabled": False},
    )
    assert captured[-1]["model"] == "plain-model"
    assert captured[-1]["reasoningEnabled"] is False

    stream_chat(
        client,
        session["id"],
        {"content": "只开思考", "useMemory": False, "model": "toggle-only", "reasoningEnabled": True},
    )
    assert captured[-1]["model"] == "toggle-only"
    assert captured[-1]["reasoningEnabled"] is True
    assert "reasoningEffort" not in captured[-1]

    response = client.post(
        f"/api/v1/coach/sessions/{session['id']}/chat",
        headers=auth_headers(),
        json={
            "content": "只开思考但给强度",
            "model": "toggle-only",
            "reasoningEnabled": True,
            "reasoningEffort": "low",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "coach_reasoning_unsupported"

    stream_chat(
        client,
        session["id"],
        {
            "content": "没有思考开关但选强度",
            "useMemory": False,
            "model": "reasoning-only",
            "reasoningEnabled": False,
            "reasoningEffort": "low",
        },
    )
    assert captured[-1]["model"] == "reasoning-only"
    assert captured[-1]["reasoningEnabled"] is False
    assert captured[-1]["reasoningEffort"] == "low"


def test_library_references_owned_extracted_and_isolated(client, monkeypatch):
    session = create_session(client)
    library = seed_library()
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", simple_stream(captured))
    body = {
        "content": "参考这些资料",
        "useMemory": False,
        "libraryItemIds": [library["memory"], library["asset"], library["courseware"]],
    }
    raw = stream_chat(client, session["id"], body)
    frames = parse_data_frames(raw)
    assert frames[0]["contextCache"] == {"hit": False}
    joined = "\n".join(
        message["content"]
        for message in captured[-1]["messages"]
        if isinstance(message.get("content"), str)
    )
    assert "喜欢先画图再列式" in joined
    assert "图片识别文字" in joined
    assert "类型：课件（仅目录）" in joined
    assert f"资料ID：{library['courseware']}" in joined
    assert "第 1 页：第一页" in joined and "第 2 页：第二页" in joined
    assert "课件正文一" not in joined and "课件正文二" not in joined
    tool_names = {
        entry["function"]["name"] for entry in captured[0].get("tools", [])
        if isinstance(entry, dict) and isinstance(entry.get("function"), dict)
    }
    assert "read_courseware_pages" in tool_names

    other = client.get("/api/v1/coach/sessions", headers=OTHER)
    assert other.status_code == 200
    async def seed_other():
        async with SessionLocal() as db:
            other_user = (
                await db.execute(select(User).where(User.authentik_uid == "uid-other"))
            ).scalar_one()
            item = MemoryItem(
                user_id=other_user.id, kind="personal", title="别人的", content="别人的记忆"
            )
            db.add(item)
            await db.commit()
            return f"memory:{item.id}"

    other_memory = run(seed_other())

    async def seed_large():
        async with SessionLocal() as db:
            student = (
                await db.execute(select(User).where(User.authentik_uid == "uid-student"))
            ).scalar_one()
            item = MemoryItem(
                user_id=student.id, kind="personal", title="超长记忆", content="字" * 8001
            )
            db.add(item)
            await db.commit()
            return f"memory:{item.id}"

    large_memory = run(seed_large())
    cases = [
        ({"libraryItemIds": [other_memory]}, 404, "library_not_found"),
        ({"libraryItemIds": ["coach_session:1"]}, 422, "coach_library_kind_unsupported"),
        ({"libraryItemIds": [library["failed"]]}, 422, "coach_library_text_unavailable"),
        ({"libraryItemIds": [large_memory]}, 422, "coach_library_item_too_large"),
        ({"libraryItemIds": [f"memory:{index}" for index in range(1, 7)]}, 422, "coach_library_too_many"),
    ]
    for extra, status_code, code in cases:
        response = client.post(
            f"/api/v1/coach/sessions/{session['id']}/chat",
            headers=auth_headers(),
            json={"content": "看看", **extra},
        )
        assert response.status_code == status_code, response.text
        assert response.json()["error"]["code"] == code


def test_library_reference_content_change_invalidates_context_cache(client, monkeypatch):
    session = create_session(client)
    library = seed_library()
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", simple_stream(captured))
    body = {"content": "看看资料", "useMemory": False, "libraryItemIds": [library["memory"]]}
    first = parse_data_frames(stream_chat(client, session["id"], body))[0]
    assert first["contextCache"] == {"hit": False}
    second = parse_data_frames(
        stream_chat(client, session["id"], {"content": None, "useMemory": False, "libraryItemIds": [library["memory"]]})
    )[0]
    assert second["contextCache"] == {"hit": True}

    async def update_memory():
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, library["memory_raw"])
            item.content = "现在喜欢先列式再画图"
            await db.commit()

    run(update_memory())
    third = parse_data_frames(
        stream_chat(client, session["id"], {"content": None, "useMemory": False, "libraryItemIds": [library["memory"]]})
    )[0]
    assert third["contextCache"] == {"hit": False}
    joined = "\n".join(
        message["content"]
        for message in captured[-1]["messages"]
        if isinstance(message.get("content"), str)
    )
    assert "现在喜欢先列式再画图" in joined
