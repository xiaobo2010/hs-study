import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.ai import providers
from app.ai.gateway import Principal, _validate_payload, GatewayError, drain_settles
from app.ai.providers import UpstreamError
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import CoachMessage, MemoryItem, User
from app.models.library import Courseware, LibraryResource
from app.models.ai import AiUsageLog
from app.services import coach_context_cache, coach_tools
from app.services.coach_tools import (
    PlotArguments, MermaidArguments, ToolState, execute_tool, tool_schemas,
    valid_tool_payload, validate_expression, plot_artifact, mermaid_artifact,
)
from tests.conftest import auth_headers
from tests.test_coach_chat import create_session, make_fake_stream, parse_data_frames, stream_chat


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    monkeypatch.setattr(coach_context_cache, "_cache", coach_context_cache.ContextCache())


def tool_call(name, arguments, call_id="call_one"):
    return {"id": call_id, "type": "function", "function": {
        "name": name, "arguments": json.dumps(arguments),
    }}


def completion(calls=None):
    message = {"role": "assistant", "content": None}
    if calls:
        message["tool_calls"] = calls
    return {"choices": [{"message": message}], "usage": {
        "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
    }}


def fake_completions(monkeypatch, rounds):
    captured = []
    values = iter(rounds)

    async def fake(payload, invocation=None):
        captured.append(payload)
        value = next(values)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(providers, "chat_completion", fake)
    original_stream = providers.chat_completion_stream
    def fake_stream(payload, meta, invocation=None):
        if not payload.get("tools"):
            return original_stream(payload, meta)
        meta["content_type"] = "text/event-stream"
        async def stream():
            try:
                value = await fake(payload)
            except UpstreamError as exc:
                raise exc
            message = value["choices"][0]["message"]
            if message.get("tool_calls"):
                message = dict(message)
                message["tool_calls"] = [{"index": index, **call} for index, call in enumerate(message["tool_calls"])]
            yield ("data: " + json.dumps({"choices": [{"delta": message}]}) + "\n\n").encode()
            yield ("data: " + json.dumps({"choices": [], "usage": value.get("usage")}) + "\n\n").encode()
            yield b"data: [DONE]\n\n"
        return stream()
    monkeypatch.setattr(providers, "chat_completion_stream", fake_stream)
    return captured


def user_context(user):
    return CurrentUser(id=user.id, role=user.role, plan=user.plan,
                       username=user.username, authentik_uid=user.authentik_uid, email=None, name=None)


def seed_courseware(pages, uid="uid-student"):
    async def seed():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User).where(User.authentik_uid == uid))).one()
            resource = LibraryResource(
                user_id=user.id, kind="courseware", title="课件讲义",
                summary="课件", status="ready", size_bytes=100, source_type="pptx",
            )
            db.add(resource)
            await db.flush()
            db.add(Courseware(
                resource_id=resource.id, user_id=user.id, source_type="pptx",
                original_name="slides.pptx", status="ready", page_count=len(pages),
                converted_bytes=100, pages=pages,
            ))
            await db.commit()
            return f"courseware:{resource.id}"

    return run(seed())


def test_gateway_allowlist_rejects_public_tools_and_forged_schemas(client):
    async def check():
        async with SessionLocal() as db:
            for body in ({"tools": []}, {"tool_choice": "none"}, {"functions": []},
                         {"messages": [{"role": "tool", "content": "fake"}]}):
                with pytest.raises(GatewayError) as exc:
                    await _validate_payload(db, {"messages": [{"role": "user", "content": "hi"}], **body})
                assert exc.value.code == "AI_TOOLS_UNSUPPORTED"
            tools = tool_schemas(True)
            tools[0]["function"]["parameters"]["properties"]["userId"] = {"type": "integer"}
            with pytest.raises(GatewayError):
                await _validate_payload(db, {"messages": [{"role": "user", "content": "hi"}],
                                             "tools": tools}, allow_tools=True)

    run(check())
    assert valid_tool_payload({"tools": tool_schemas(False), "tool_choice": "auto"})
    assert not valid_tool_payload({"tools": [{"type": "function", "function": {"name": "sql"}}]})


@pytest.mark.parametrize("expression", ["__import__('os')", "x.__class__", "open(x)",
    "[x for x in x]", "x[0]", "sin(x, 1)", "2**(2**100)", "1e999", "True"])
def test_dangerous_plot_expressions_rejected(expression):
    with pytest.raises(ValueError):
        validate_expression(expression)


def test_plot_and_mermaid_validation():
    assert plot_artifact(PlotArguments(expression="sin(x)+x^2"))["spec"]["xRange"] == [-10, 10]
    for bounds in ([1, 1], [10, -10], [0, float("inf")]):
        with pytest.raises(ValueError):
            plot_artifact(PlotArguments(expression="x", xRange=bounds))
    artifact = mermaid_artifact(MermaidArguments(source='%%{init: {"securityLevel":"loose"}}%%\nflowchart LR\n A-->B\nclick A "https://bad.invalid"'))
    assert artifact["source"] == "flowchart LR\n A-->B"
    assert mermaid_artifact(MermaidArguments(source="mindmap\n root\n  child"))["type"] == "mermaid"
    for source in ("sequenceDiagram\nA->>B: hi", "flowchart LR\n A[<script>x</script>]", "flowchart LR\nA-->B;click B call evil()", "flowchart LR\nA[&#60;script]"):
        with pytest.raises(ValueError):
            mermaid_artifact(MermaidArguments(source=source))


def test_plot_allowed_expressions_compile_with_frontend_parser():
    expressions = ["x", "pi", "e", "x**2", "x^2+2*x-1", "1e-3*x", "-x^2", "x^-2"]
    expressions += [f"{name}(x)" for name in (
        "sin", "cos", "tan", "asin", "acos", "atan", "sqrt", "abs", "ln", "log",
        "exp", "floor", "ceil", "round",
    )]
    expressions = [validate_expression(expression) for expression in expressions]
    assert "x^2" in expressions and all("**" not in expression for expression in expressions)
    root = Path(__file__).resolve().parents[2]
    script = (
        "const fs=require('node:fs');const path=require('node:path');const ts=require('typescript');"
        "const cache=new Map();"
        "function load(file){"
        "const resolved=path.resolve(file);"
        "if(cache.has(resolved))return cache.get(resolved).exports;"
        "const source=fs.readFileSync(resolved,'utf8');"
        "const compiled=ts.transpileModule(source,{compilerOptions:{"
        "module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;"
        "const module={exports:{}};cache.set(resolved,module);"
        "const localRequire=(specifier)=>{"
        "if(specifier.startsWith('.')){"
        "const base=path.resolve(path.dirname(resolved),specifier);"
        "for(const candidate of [base,base+'.ts',path.join(base,'index.ts')]){"
        "if(fs.existsSync(candidate)&&fs.statSync(candidate).isFile())return load(candidate);"
        "}}return require(specifier);};"
        "new Function('exports','require','module','__filename','__dirname',compiled)("
        "module.exports,localRequire,module,resolved,path.dirname(resolved));"
        "return module.exports;}"
        "const math=load('src/lib/math-expression.ts');"
        "for(const expression of JSON.parse(process.argv[1])) math.compileMathExpression(expression);"
    )
    result = subprocess.run(["node", "-e", script, json.dumps(expressions)], cwd=root,
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_plain_chat_reuses_paid_completion_once(client, monkeypatch):
    streams = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(streams))
    body = {"id": "answer-one", "model": "default", "choices": [{"finish_reason": "stop", "message": {
        "role": "assistant", "content": "只回答一次",
    }}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}
    calls = fake_completions(monkeypatch, [body])
    session = create_session(client)
    frames = parse_data_frames(stream_chat(client, session["id"], {"content": "你好", "useMemory": False}))
    assert len(calls) == 1 and streams == []
    assert frames[0]["type"] == "coach_meta"
    assert frames[1] == {"type": "coach_phase", "phase": "analysis"}
    assert [f["choices"][0]["delta"]["content"] for f in frames[1:] if isinstance(f, dict) and f.get("choices")] == ["只回答一次"]
    assert frames[-1] == "[DONE]"
    async def check():
        async with SessionLocal() as db:
            assert len((await db.scalars(select(AiUsageLog))).all()) == 1
            assistant = (await db.scalars(select(CoachMessage).where(CoachMessage.role == "assistant"))).one()
            assert assistant.content == "只回答一次"
    run(check())


def test_save_same_personal_content_reuses_across_requests_and_not_users(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    client.get("/api/v1/coach/sessions", headers=auth_headers(uid="other", username="other"))
    async def check():
        async with SessionLocal() as db:
            users = list((await db.scalars(select(User).order_by(User.id))).all())
            args = json.dumps({"title": "学习偏好", "content": "我喜欢先看提示"})
            first = await execute_tool(db, user_context(users[0]), "save_memory", args, use_memory=True,
                request_id="first", call_id="one", state=ToolState())
            second = await execute_tool(db, user_context(users[0]), "save_memory", args, use_memory=True,
                request_id="retry-new-request", call_id="two", state=ToolState())
            other = await execute_tool(db, user_context(users[1]), "save_memory", args, use_memory=True,
                request_id="other", call_id="one", state=ToolState())
            assert first["memoryId"] == second["memoryId"]
            assert other["memoryId"] != first["memoryId"]
            rows = list((await db.scalars(select(MemoryItem))).all())
            assert len(rows) == 2 and all(row.latest_revision == 1 for row in rows)
    run(check())


def test_live_plain_stream_yields_before_upstream_completion(client, monkeypatch):
    from app.routers.coach import chat
    from app.schemas.coach import CoachChatIn
    captured = []
    released = False
    def stream(payload, meta, invocation=None):
        captured.append(payload)
        meta["content_type"] = "text/event-stream"
        async def gen():
            yield b'data: {"choices":[{"delta":{"content":"first"}}]}\n\n'
            assert released, "Coach consumed the final answer before yielding first content"
            yield b'data: {"choices":[{"delta":{"content":"last"}}]}\n\n'
            yield b'data: {"choices":[],"usage":{"total_tokens":10}}\n\n'
        return gen()
    monkeypatch.setattr(providers, "chat_completion_stream", stream)
    session = create_session(client)
    async def check():
        nonlocal released
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            response = await chat(session["id"], CoachChatIn(content="hello", use_memory=False),
                                  user=user, db=db, idempotency_key=None)
            iterator = response.body_iterator
            assert b"coach_meta" in await anext(iterator)
            while True:
                chunk = await anext(iterator)
                if b"first" in chunk:
                    break
                assert b"coach_phase" in chunk or b"coach_tool" in chunk
            assert len(captured) == 1
            released = True
            remaining = b"".join([chunk async for chunk in iterator])
            assert b"last" in remaining
            assert len((await db.scalars(select(AiUsageLog))).all()) == 1
    run(check())


def test_removed_problem_context_is_not_accessible(client):
    from app.models import ContentItem
    session = create_session(client)
    async def seed():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            item = ContentItem(subject="math", kind="problem", stem={"text": "removed"},
                               created_by=user.id, verification_status="failed")
            db.add(item)
            await db.commit()
            return item.id
    item_id = run(seed())
    response = client.post(f"/api/v1/coach/sessions/{session['id']}/chat", headers=auth_headers(),
        json={"content": "help", "contextRef": {"kind": "problem", "id": item_id}})
    assert response.status_code == 404


def test_fragmented_tool_delta_arguments_are_aggregated_once(client, monkeypatch):
    calls = []
    def stream(payload, meta, invocation=None):
        calls.append(payload)
        meta["content_type"] = "text/event-stream"
        async def gen():
            if len(calls) == 1:
                entries = [
                    {"index": 0, "id": "plot", "type": "function", "function": {"name": "plot_function", "arguments": '{"expression":'}},
                    {"index": 0, "function": {"arguments": '"x**2"}'}},
                ]
                for entry in entries:
                    raw = ("data: " + json.dumps({"choices": [{"delta": {"tool_calls": [entry]}}]}) + "\r\n\r\n").encode()
                    yield raw[:17]
                    yield raw[17:]
            else:
                yield b'data: {"choices":[{"delta":{"content":"done"}}]}\n\n'
            yield b'data: {"choices":[],"usage":{"total_tokens":10}}\n\n'
        return gen()
    monkeypatch.setattr(providers, "chat_completion_stream", stream)
    session = create_session(client)
    frames = parse_data_frames(stream_chat(client, session["id"], {"content": "plot", "useMemory": False}))
    assert len(calls) == 2
    artifacts = [f["artifact"] for f in frames if isinstance(f, dict) and f.get("type") == "coach_artifact"]
    assert artifacts[0]["spec"]["functions"][0]["expression"] == "x^2"
    assert [f["choices"][0]["delta"]["content"] for f in frames if isinstance(f, dict) and f.get("choices")] == ["done"]


def test_long_reasoning_before_content_is_not_reported_as_tool_overflow(client, monkeypatch):
    def stream(payload, meta, invocation=None):
        meta["content_type"] = "text/event-stream"
        async def gen():
            for _ in range(300):
                frame = json.dumps(
                    {"choices": [{"delta": {"reasoning_content": "思考" * 100}}]},
                    ensure_ascii=False,
                )
                yield f"data: {frame}\n\n".encode()
            yield b'data: {"choices":[{"delta":{"content":"\xe7\xad\x94\xe6\xa1\x88"}}]}\n\n'
            yield b'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150}}\n\n'
            yield b"data: [DONE]\n\n"
        return gen()
    monkeypatch.setattr(providers, "chat_completion_stream", stream)
    session = create_session(client)
    frames = parse_data_frames(stream_chat(client, session["id"], {"content": "写作复盘", "useMemory": False}))
    contents = [
        frame["choices"][0]["delta"]["content"]
        for frame in frames
        if isinstance(frame, dict) and frame.get("choices")
        and isinstance(frame["choices"][0].get("delta", {}).get("content"), str)
    ]
    assert "答案" in contents
    assert not any(
        isinstance(frame, dict) and frame.get("errorCode") == "COACH_TOOL_RESPONSE_LIMIT"
        for frame in frames
    )


def test_explicit_tools_unsupported_falls_back_but_real_error_does_not(client, monkeypatch):
    streams = []
    def stream(payload, meta, invocation=None):
        streams.append(payload)
        meta["content_type"] = "text/event-stream"
        async def gen():
            if payload.get("tools"):
                meta["error_body"] = b'{"error":"tools are not supported for this model"}'
                raise UpstreamError("AI_UPSTREAM_ERROR", 502)
            yield b'data: {"choices":[{"delta":{"content":"fallback"}}]}\n\n'
        return gen()
    monkeypatch.setattr(providers, "chat_completion_stream", stream)
    async def never_blocking(payload, invocation=None):
        raise AssertionError("explicit tools unsupported must use plain streaming fallback")
    monkeypatch.setattr(providers, "chat_completion", never_blocking)
    session = create_session(client)
    assert "fallback" in stream_chat(client, session["id"], {"content": "hi", "useMemory": False})
    assert len(streams) == 2 and "tools" not in streams[1]
    async def unavailable(payload, invocation=None):
        raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
    def broken_stream(payload, meta, invocation=None):
        async def gen():
            raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
            yield b""
        return gen()
    monkeypatch.setattr(providers, "chat_completion_stream", broken_stream)
    monkeypatch.setattr(providers, "chat_completion", unavailable)
    response = client.post(f"/api/v1/coach/sessions/{session['id']}/chat", headers=auth_headers(),
                           json={"content": "again", "useMemory": False})
    assert response.status_code == 200
    frames = parse_data_frames(response.text)
    errors = [f["error"] for f in frames if isinstance(f, dict) and f.get("error")]
    assert errors and errors[0]["code"] == "AI_UPSTREAM_UNAVAILABLE"


def test_tool_identity_memory_disabled_and_cross_user(client, monkeypatch):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    client.get("/api/v1/coach/sessions", headers=auth_headers(uid="other", username="other"))

    async def check():
        async with SessionLocal() as db:
            users = list((await db.scalars(select(User).order_by(User.id))).all())
            item = MemoryItem(user_id=users[1].id, kind="personal", title="private", content="secret")
            db.add(item)
            await db.commit()
            user = user_context(users[0])
            async def invoke(name, args, enabled=True):
                return await execute_tool(db, user, name, json.dumps(args), use_memory=enabled,
                                          request_id="request", call_id="call", state=ToolState())
            for name, args in (("read_memory", {"memoryId": item.id}),
                               ("save_memory", {"title": "a", "content": "b", "userId": users[1].id}),
                               ("search_references", {"query": "x", "url": "http://bad"}),
                               ("search_references", {"query": "x", "topK": 6}),
                               ("execute_sql", {"sql": "select 1"})):
                with pytest.raises(ValueError):
                    await invoke(name, args)
            for name, args in (("read_memory", {"memoryId": item.id}),
                               ("save_memory", {"title": "a", "content": "b"}),
                               ("search_memories", {"query": "x"})):
                with pytest.raises(ValueError, match="memory_disabled"):
                    await invoke(name, args, False)

    run(check())


def test_save_memory_idempotent_and_preserves_manual_memory(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())

    async def check():
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            manual = MemoryItem(user_id=user.id, kind="personal", title="偏好", content="手写内容")
            db.add(manual)
            await db.commit()
            args = json.dumps({"title": "偏好", "content": "我喜欢先看提示"})
            results = []
            for _ in range(2):
                results.append(await execute_tool(db, user, "save_memory", args, use_memory=True,
                               request_id="request-one", call_id="call-one", state=ToolState()))
            assert results[0]["memoryId"] == results[1]["memoryId"]
            rows = list((await db.scalars(select(MemoryItem).order_by(MemoryItem.id))).all())
            assert len(rows) == 2
            assert rows[0].content == "手写内容"
            assert rows[1].source_type == "coach_tool" and rows[1].kind == "personal"
            assert rows[1].latest_revision == 1
            return rows[1].id

    memory_id = run(check())
    assert client.delete(f"/api/v1/memories/{memory_id}", headers=auth_headers()).status_code == 204


def test_round_billing_and_artifacts_persist_before_final_content(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    calls = [tool_call("plot_function", {"expression": "x^2"}),
             tool_call("render_mermaid", {"source": "flowchart LR\nA-->B", "title": "步骤"}, "diagram")]
    rounds = fake_completions(monkeypatch, [completion(calls), completion()])
    session = create_session(client)
    raw = stream_chat(client, session["id"], {"content": "画图", "useMemory": False})
    frames = parse_data_frames(raw)
    assert frames[0]["type"] == "coach_meta"
    artifacts = [f["artifact"] for f in frames if isinstance(f, dict) and f.get("type") == "coach_artifact"]
    assert [f["type"] for f in artifacts] == ["plot", "mermaid"]
    assert any(f.get("choices") for f in frames if isinstance(f, dict))
    assert not any(s["function"]["name"] in coach_tools.MEMORY_TOOLS for s in rounds[0]["tools"])
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    meta = detail["messages"][-1]["meta"]
    assert meta["artifacts"] == artifacts
    assert meta["contextCache"] == {"hit": False, "useSearch": True}
    async def logs():
        async with SessionLocal() as db:
            return [(r.request_id, r.status) for r in (await db.scalars(select(AiUsageLog))).all()]
    usage = run(logs())
    assert len(usage) == 3
    assert sum(":tools:" in key for key, _ in usage) == 2
    assert all(status == "success" for _, status in usage)


def test_tool_running_event_streams_before_tool_executes(client, monkeypatch):
    from app.routers.coach import chat
    from app.schemas.coach import CoachChatIn

    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    rounds = fake_completions(monkeypatch, [
        completion([tool_call("plot_function", {"expression": "x^2"})]),
        completion(),
    ])
    session = create_session(client)

    async def check():
        entered = asyncio.Event()
        release = asyncio.Event()
        original = coach_tools.execute_tool

        async def slow_execute(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)

        monkeypatch.setattr(coach_tools, "execute_tool", slow_execute)
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            response = await chat(session["id"], CoachChatIn(content="画图", use_memory=False),
                                  user=user, db=db, idempotency_key=None)
            iterator = response.body_iterator
            frames = []
            while True:
                frame = json.loads((await anext(iterator)).decode()[6:])
                frames.append(frame)
                if frame.get("type") == "coach_tool":
                    break
            assert frames[0]["type"] == "coach_meta"
            assert {"type": "coach_phase", "phase": "analysis"} in frames
            running = frames[-1]["event"]
            assert running["status"] == "running" and running["code"] == "running"
            assert running["name"] == "plot_function" and running["round"] == 1
            assert running["description"] and running["summary"] == "绘制函数：x^2"
            # 握手确认：下游未取走下一帧前，工具不得开始执行。
            await asyncio.sleep(0.05)
            assert not entered.is_set(), "running event must be streamed before the tool runs"
            assert len(rounds) == 1, "gateway must not advance before the tool finishes"

            release.set()
            remaining = b"".join([chunk async for chunk in iterator])
            rest = parse_data_frames(remaining.decode())
            completed = [
                frame["event"] for frame in rest
                if isinstance(frame, dict) and frame.get("type") == "coach_tool"
            ]
            assert len(completed) == 1 and len(rounds) == 2
            terminal = completed[0]
            assert terminal["id"] == running["id"] and terminal["round"] == 1
            assert terminal["status"] == "success" and terminal["code"] == "success"
            assert terminal["name"] == "plot_function" and terminal["description"]
            assert isinstance(terminal["durationMs"], int) and terminal["durationMs"] >= 0
            assert rest[-1] == "[DONE]"
            assert any(frame.get("choices") for frame in rest if isinstance(frame, dict))

        detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
        events = detail["messages"][-1]["meta"]["toolEvents"]
        assert [event["status"] for event in events] == ["success"]
        assert events[0]["code"] == "success" and isinstance(events[0]["durationMs"], int)

    run(check())


def test_unsupported_tools_fallback_does_not_claim_success(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    fake_completions(monkeypatch, [UpstreamError("AI_TOOLS_UNSUPPORTED", 400)])
    session = create_session(client)
    stream_chat(client, session["id"], {"content": "hi", "useMemory": False})
    assert "tools" not in captured[0]
    assert any("不要声称" in m.get("content", "") for m in captured[0]["messages"])
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    assert detail["messages"][-1]["meta"]["toolEvents"][0]["code"] == "AI_TOOLS_UNSUPPORTED"


def test_round_limit_and_error_observability(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    fake_completions(monkeypatch, [completion([tool_call("read_memory", {"memoryId": 999})])] * 3)
    session = create_session(client)
    stream_chat(client, session["id"], {"content": "读记忆", "useMemory": False})
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    events = detail["messages"][-1]["meta"]["toolEvents"]
    assert sum(e["code"] == "memory_disabled" for e in events) == 3
    assert events[-1]["code"] == "tool_round_limit"
    assert "memory_disabled" in captured[0]["messages"][-1]["content"]


def test_artifacts_survive_upstream_stream_interruption(client, monkeypatch):
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([], fail_after=1))
    fake_completions(monkeypatch, [completion([tool_call("plot_function", {"expression": "x"})]), completion()])
    session = create_session(client)
    frames = parse_data_frames(stream_chat(client, session["id"], {"content": "图", "useMemory": False}))
    artifacts = [f for f in frames if isinstance(f, dict) and f.get("type") == "coach_artifact"]
    assert len(artifacts) == 1
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    assistant = detail["messages"][-1]
    assert len(assistant["meta"]["artifacts"]) == 1
    assert assistant["meta"]["errorCode"] == "AI_UPSTREAM_UNAVAILABLE"
    assert assistant["content"] == "先想想"


def test_auto_save_and_idempotency_header_replays_without_duplicate_calls(client, monkeypatch):
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    rounds = fake_completions(monkeypatch, [completion([
        tool_call("save_memory", {"title": "学习偏好", "content": "我喜欢先看提示"}),
        tool_call("plot_function", {"expression": "x"}, "plot"),
        tool_call("plot_function", {"expression": "x"}, "plot_repeat"),
    ]), completion()])
    session = create_session(client)
    headers = {**auth_headers(), "Idempotency-Key": "retry-once"}
    url = f"/api/v1/coach/sessions/{session['id']}/chat"
    body = {"content": "我喜欢先看提示，画x的图像"}
    first = client.post(url, headers=headers, json=body)
    second = client.post(url, headers=headers, json=body)
    assert first.status_code == second.status_code == 200
    assert len(rounds) == 2
    frames = parse_data_frames(second.text)
    assert sum(isinstance(f, dict) and f.get("type") == "coach_artifact" for f in frames) == 1
    assert client.post(url, headers=headers, json={"content": "changed"}).status_code == 422
    async def check():
        async with SessionLocal() as db:
            assert len((await db.scalars(select(MemoryItem))).all()) == 1
            assert len((await db.scalars(select(CoachMessage))).all()) == 2
    run(check())


def test_tool_progress_summary_hides_memory_content_and_formats_pages():
    summary = coach_tools._tool_progress_summary(
        "save_memory", json.dumps({"title": "学习偏好", "content": "我的私密内容"})
    )
    assert "学习偏好" in summary and "私密" not in summary
    pages = coach_tools._tool_progress_summary(
        "read_courseware_pages", json.dumps({"itemId": "courseware:1", "pages": [1, 2, 3]})
    )
    assert "第 1、2、3 页" in pages
    url = coach_tools._tool_progress_summary(
        "read_web_page", json.dumps({"url": "https://user:secret@example.com/a?token=private#frag"})
    )
    assert "example.com/a" in url
    assert "secret" not in url and "token" not in url and "private" not in url
    capped = coach_tools._tool_progress_summary(
        "plot_function", json.dumps({"expression": "x" * 500})
    )
    assert len(capped) <= 240
    assert coach_tools._tool_progress_summary(
        "read_courseware_pages", "{bad json"
    ) == "正在检查工具参数。"


def test_quota_preflight_rejects_before_creating_messages(client, monkeypatch):
    from app.ai import quota

    calls = []

    def stream(payload, meta, invocation=None):
        calls.append(payload)
        raise AssertionError("quota rejection must not reach upstream")

    monkeypatch.setattr(providers, "chat_completion_stream", stream)
    session = create_session(client)

    async def exhausted(*args):
        return (False, 1, 0)

    monkeypatch.setattr(quota, "peek", exhausted)
    response = client.post(f"/api/v1/coach/sessions/{session['id']}/chat", headers=auth_headers(),
                           json={"content": "额度用完", "useMemory": False})
    assert response.status_code == 429
    body = response.json()["error"]
    assert body["code"] == "AI_QUOTA_EXCEEDED"
    assert response.headers["X-AI-Request-Id"] == body["request_id"]
    assert calls == []

    async def check():
        async with SessionLocal() as db:
            assert list((await db.scalars(select(CoachMessage))).all()) == []
            assert list((await db.scalars(select(AiUsageLog))).all()) == []

    run(check())


def test_client_abort_mid_tool_marks_running_event_cancelled(client, monkeypatch):
    from app.routers.coach import chat
    from app.schemas.coach import CoachChatIn

    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    rounds = fake_completions(monkeypatch, [completion([tool_call("plot_function", {"expression": "x"})])])
    session = create_session(client)

    async def check():
        release = asyncio.Event()
        original = coach_tools.execute_tool

        async def blocked_execute(*args, **kwargs):
            await release.wait()
            return await original(*args, **kwargs)

        monkeypatch.setattr(coach_tools, "execute_tool", blocked_execute)
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            response = await chat(session["id"], CoachChatIn(content="画图", use_memory=False),
                                  user=user, db=db, idempotency_key=None)
            iterator = response.body_iterator
            while True:
                frame = json.loads((await anext(iterator)).decode()[6:])
                if frame.get("type") == "coach_tool":
                    break
            assert frame["event"]["status"] == "running"
            await iterator.aclose()
            assert await drain_settles(timeout=5) is True
            message = (await db.scalars(
                select(CoachMessage).where(CoachMessage.role == "assistant")
            )).one()
            await db.refresh(message)
            events = message.meta["toolEvents"]
            assert [event["status"] for event in events] == ["error"]
            assert events[0]["code"] == "tool_cancelled"
            assert message.meta["aborted"] is True
            assert message.content == ""

    run(check())


def test_tool_round_quota_rechecked_before_each_call(client, monkeypatch):
    from app.ai import quota
    peeks = []
    async def peek(*args):
        peeks.append(True)
        return (len(peeks) <= 2, len(peeks), 1)
    monkeypatch.setattr(quota, "peek", peek)
    stream = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(stream))
    captured = fake_completions(monkeypatch, [completion([tool_call("plot_function", {"expression": "x"})])])
    session = create_session(client)
    response = client.post(f"/api/v1/coach/sessions/{session['id']}/chat", headers=auth_headers(),
                           json={"content": "画图", "useMemory": False})
    assert response.status_code == 200
    frames = parse_data_frames(response.text)
    errors = [f["error"] for f in frames if isinstance(f, dict) and f.get("error")]
    assert errors and errors[0]["code"] == "AI_QUOTA_EXCEEDED"
    assert frames[-1] == "[DONE]"
    assert len(peeks) == 3 and len(captured) == 1 and not stream
    detail = client.get(f"/api/v1/coach/sessions/{session['id']}", headers=auth_headers()).json()
    assert len(detail["messages"][-1]["meta"]["artifacts"]) == 1


def test_client_generator_close_keeps_artifacts_aborted_and_settles(client, monkeypatch):
    from app.routers.coach import chat
    from app.schemas.coach import CoachChatIn
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    fake_completions(monkeypatch, [completion([tool_call("plot_function", {"expression": "x"})]), completion()])
    session = create_session(client)
    async def check():
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            response = await chat(session["id"], CoachChatIn(content="图", use_memory=False),
                                  user=user, db=db, idempotency_key=None)
            iterator = response.body_iterator
            assert json.loads((await anext(iterator)).decode()[6:])["type"] == "coach_meta"
            frames = []
            while True:
                frame = json.loads((await anext(iterator)).decode()[6:])
                frames.append(frame)
                if frame.get("type") == "coach_artifact":
                    break
            while not frames[-1].get("choices"):
                frames.append(json.loads((await anext(iterator)).decode()[6:]))
            await iterator.aclose()
            assert await drain_settles(timeout=5) is True
            message = (await db.scalars(select(CoachMessage).where(CoachMessage.role == "assistant"))).one()
            await db.refresh(message)
            assert message.meta["aborted"] is True
            assert len(message.meta["artifacts"]) == 1
            assert len((await db.scalars(select(AiUsageLog))).all()) == 3
    run(check())


def test_read_courseware_pages_requires_attachment_and_ownership(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    client.get("/api/v1/coach/sessions", headers=auth_headers(uid="other", username="other"))
    own = seed_courseware([
        {"number": 1, "title": "第一页", "text": "自己的课件正文"},
        {"number": 2, "title": "第二页", "text": "第二页正文"},
    ])
    other = seed_courseware([
        {"number": 1, "title": "别人的", "text": "别人的课件正文"},
    ], uid="other")

    async def check():
        async with SessionLocal() as db:
            users = list((await db.scalars(select(User).order_by(User.id))).all())
            student = user_context(users[0])
            args = json.dumps({"itemId": own, "pages": [1, 2]})
            with pytest.raises(ValueError, match="courseware_not_attached"):
                await execute_tool(db, student, "read_courseware_pages", args, use_memory=False,
                                   request_id="r", call_id="c", state=ToolState())

            result = await execute_tool(
                db, student, "read_courseware_pages", args, use_memory=False,
                request_id="r", call_id="c",
                state=ToolState(allowed_courseware_ids={own}),
            )
            assert [section["page"] for section in result["pages"]] == [1, 2]
            assert result["pages"][0]["text"] == "自己的课件正文"

            with pytest.raises(ValueError, match="courseware_not_attached"):
                await execute_tool(
                    db, student, "read_courseware_pages",
                    json.dumps({"itemId": other, "pages": [1]}), use_memory=False,
                    request_id="r", call_id="c", state=ToolState(allowed_courseware_ids={own}),
                )

            other_user = user_context(users[1])
            with pytest.raises(HTTPException) as exc:
                await execute_tool(
                    db, other_user, "read_courseware_pages", args, use_memory=False,
                    request_id="r", call_id="c", state=ToolState(allowed_courseware_ids={own}),
                )
            assert exc.value.status_code == 404

            with pytest.raises(ValueError, match="courseware_page_not_found"):
                await execute_tool(
                    db, student, "read_courseware_pages",
                    json.dumps({"itemId": own, "pages": [3]}), use_memory=False,
                    request_id="r", call_id="c", state=ToolState(allowed_courseware_ids={own}),
                )

    run(check())


def test_read_courseware_pages_enforces_page_and_char_budget(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    long_text = "课件段落" * 3000
    token = seed_courseware([
        {"number": number, "title": f"第{number}页", "text": long_text}
        for number in range(1, 4)
    ])

    async def check():
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            state = ToolState(allowed_courseware_ids={token})
            result = await execute_tool(
                db, user, "read_courseware_pages",
                json.dumps({"itemId": token, "pages": [1, 2, 3]}), use_memory=False,
                request_id="r", call_id="c", state=state,
            )
            assert len(result["pages"]) == 3
            assert result["truncated"] is True
            assert all("其余内容未发送" in section["text"] for section in result["pages"])
            assert sum(len(section["text"]) for section in result["pages"]) <= 12000
            assert state.courseware_text_chars <= 12000

            state.courseware_text_chars = coach_tools.MAX_COURSEWARE_TOTAL_CHARS
            with pytest.raises(ValueError, match="courseware_text_budget_exhausted"):
                await execute_tool(
                    db, user, "read_courseware_pages",
                    json.dumps({"itemId": token, "pages": [1]}), use_memory=False,
                    request_id="r", call_id="c2", state=state,
                )

            with pytest.raises(ValueError):
                await execute_tool(
                    db, user, "read_courseware_pages",
                    json.dumps({"itemId": token, "pages": list(range(1, 12))}),
                    use_memory=False, request_id="r", call_id="c3", state=state,
                )

    run(check())


def test_courseware_read_tool_schema_is_available():
    schemas = {entry["function"]["name"]: entry for entry in tool_schemas(True, True)}
    schema = schemas["read_courseware_pages"]["function"]["parameters"]
    assert schema["required"] == ["itemId", "pages"]
    assert schema["properties"]["pages"]["maxItems"] == coach_tools.MAX_COURSEWARE_TOOL_PAGES


def test_read_courseware_pages_tiny_remaining_budget_and_corrupt_page_count(client):
    client.get("/api/v1/coach/sessions", headers=auth_headers())
    token = seed_courseware([
        {"number": 1, "title": "第一页", "text": "甲" * 100},
        {"number": 2, "title": "第二页", "text": "乙" * 100},
    ])

    async def check():
        async with SessionLocal() as db:
            user = user_context((await db.scalars(select(User))).one())
            state = ToolState(
                allowed_courseware_ids={token},
                courseware_text_chars=coach_tools.MAX_COURSEWARE_TOTAL_CHARS - 1,
            )
            result = await execute_tool(
                db, user, "read_courseware_pages",
                json.dumps({"itemId": token, "pages": [1, 2]}), use_memory=False,
                request_id="r", call_id="tiny", state=state,
            )
            total = sum(len(section["text"]) for section in result["pages"])
            assert total <= 1
            assert state.courseware_text_chars <= coach_tools.MAX_COURSEWARE_TOTAL_CHARS

            row = await db.scalar(
                select(Courseware).where(Courseware.resource_id == int(token.split(":")[1]))
            )
            row.page_count = 5
            await db.commit()
            with pytest.raises(ValueError, match="courseware_page_not_found"):
                await execute_tool(
                    db, user, "read_courseware_pages",
                    json.dumps({"itemId": token, "pages": [3]}), use_memory=False,
                    request_id="r", call_id="corrupt",
                    state=ToolState(allowed_courseware_ids={token}),
                )

    run(check())


def test_read_only_coach_tools_registered_with_strict_schemas():
    schemas = {entry["function"]["name"]: entry for entry in tool_schemas(True, True)}
    expected = {
        "get_learning_profile", "list_mistakes", "read_mistake", "calculate_math",
        "ocr_attached_asset", "search_math_bank", "read_math_bank_question",
        "search_my_library", "read_reference_context",
    }
    assert expected <= set(schemas)
    for name in expected:
        parameters = schemas[name]["function"]["parameters"]
        assert parameters["additionalProperties"] is False
        assert parameters["type"] == "object"
    assert schemas["list_mistakes"]["function"]["parameters"]["properties"]["limit"]["maximum"] == 20
    assert schemas["search_my_library"]["function"]["parameters"]["properties"]["limit"]["maximum"] == 20
    assert schemas["read_reference_context"]["function"]["parameters"]["properties"]["radius"]["maximum"] == 2
    assert not (expected & coach_tools.MEMORY_TOOLS)
    assert valid_tool_payload({"tools": tool_schemas(False), "tool_choice": "auto"})


def test_tool_timeouts_align_fetch_and_ocr_without_lengthening_all():
    assert coach_tools.tool_timeout("plot_function") == coach_tools.TOOL_EXECUTION_TIMEOUT_S
    assert coach_tools.tool_timeout("fetch_web_resource") >= 30
    assert coach_tools.tool_timeout("ocr_attached_asset") >= 30
    assert coach_tools.MAX_TOOL_ROUNDS == 3 and coach_tools.MAX_CALLS_PER_ROUND == 6
