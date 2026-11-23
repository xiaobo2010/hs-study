import json

import httpx
import pytest
from cryptography.fernet import Fernet

from app.ai import providers
from app.ai.config import ai_settings
from app.ai.provider_crypto import encrypt_key
from app.models.ai import AiModel, AiProvider
from tests._ai_db import make_session, prepare, run


def _chat_payload(model: str = "platform-model", **extra):
    return {"model": model, "messages": [{"role": "user", "content": "hi"}], **extra}


def _factory(handler, calls: list[dict]):
    def make(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        def record(request: httpx.Request) -> httpx.Response:
            calls.append(
                {
                    "base_url": candidate.base_url,
                    "api_key": candidate.api_key,
                    "body": json.loads(request.content),
                }
            )
            return handler(request)
        return httpx.AsyncClient(base_url=candidate.base_url, transport=httpx.MockTransport(record))

    return make


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
    )


def _configure_master_key(monkeypatch):
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")


async def _add_provider(db, name: str, base_url: str):
    row = AiProvider(
        name=name,
        base_url=base_url,
        key_encrypted=encrypt_key(f"sk-{name}"),
        key_hint="hint",
        enabled=True,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def _bind_model(provider_id: int, name: str = "platform-model", **extra) -> AiModel:
    return AiModel(
        name=name,
        provider_id=provider_id,
        upstream_name=extra.pop("upstream_name", "vendor-model"),
        rate=1,
        enabled=True,
        **extra,
    )


def test_bound_model_routes_only_to_its_provider(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            first = await _add_provider(db, "first", "https://first.example/v1")
            second = await _add_provider(db, "second", "https://second.example/v1")
            db.add(_bind_model(second.id, upstream_name="vendor-real-name"))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            body = await providers.chat_completion(_chat_payload())
            assert body["choices"][0]["message"]["content"] == "ok"
            assert len(calls) == 1
            assert calls[0]["base_url"] == "https://second.example/v1"
            assert calls[0]["api_key"] == "sk-second"
            assert calls[0]["body"]["model"] == "vendor-real-name"
            assert all(call["base_url"] != first.base_url for call in calls)
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_bound_provider_failure_does_not_fail_over(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            first = await _add_provider(db, "first", "https://first.example/v1")
            second = await _add_provider(db, "second", "https://second.example/v1")
            db.add(_bind_model(second.id))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(
                providers,
                "_client",
                _factory(lambda request: httpx.Response(503, text="down"), calls),
            )
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload())
            assert excinfo.value.code == "AI_UPSTREAM_UNAVAILABLE"
            assert len(calls) == 1
            assert calls[0]["base_url"] == second.base_url
            assert all(call["base_url"] != first.base_url for call in calls)
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_unbound_model_with_multiple_providers_is_rejected(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            await _add_provider(db, "first", "https://first.example/v1")
            await _add_provider(db, "second", "https://second.example/v1")
            db.add(AiModel(name="legacy-model", rate=1, enabled=True))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload("legacy-model"))
            assert excinfo.value.code == "AI_MODEL_NOT_BOUND"
            assert calls == []
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_single_provider_legacy_model_still_routes(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(AiModel(name="legacy-model", rate=1, enabled=True))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            await providers.chat_completion(_chat_payload("legacy-model"))
            assert len(calls) == 1
            assert calls[0]["base_url"] == only.base_url
            assert calls[0]["body"]["model"] == "legacy-model"
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_pending_unbound_model_never_uses_single_provider_or_env_fallback(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            first = await _add_provider(db, "first", "https://first.example/v1")
            second = await _add_provider(db, "second", "https://second.example/v1")
            model = _bind_model(second.id, upstream_name="pending-vendor-model")
            db.add(model)
            await db.commit()

            model.provider_id = None
            await db.delete(second)
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload())
            assert excinfo.value.code == "AI_MODEL_NOT_BOUND"
            assert calls == []

            await db.delete(first)
            await db.commit()
            mp.setattr(ai_settings(), "upstream_api_key", "sk-env-fallback")
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload())
            assert excinfo.value.code == "AI_MODEL_NOT_BOUND"
            assert calls == []
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_reasoning_effort_default_and_override_are_sent_upstream(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(
                _bind_model(
                    only.id,
                    capabilities=["text", "reasoning"],
                    reasoning_efforts=["low", "high"],
                    default_reasoning_effort="low",
                )
            )
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))

            await providers.chat_completion(_chat_payload())
            assert calls[-1]["body"]["reasoning_effort"] == "low"

            await providers.chat_completion(_chat_payload(reasoning_effort="high"))
            assert calls[-1]["body"]["reasoning_effort"] == "high"

            await providers.chat_completion(_chat_payload(reasoningEffort="high"))
            assert calls[-1]["body"]["reasoning_effort"] == "high"
            assert "reasoningEffort" not in calls[-1]["body"]

            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload(reasoning_effort="max"))
            assert excinfo.value.code == "AI_REASONING_UNSUPPORTED"
            assert len(calls) == 3
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_reasoning_on_model_without_capability_is_rejected(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(_bind_model(only.id, capabilities=["text"]))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload(reasoning_effort="low"))
            assert excinfo.value.code == "AI_REASONING_UNSUPPORTED"
            assert calls == []

            await providers.chat_completion(_chat_payload())
            assert "reasoning_effort" not in calls[-1]["body"]
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_explicit_effort_without_confirmed_list_is_rejected(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(_bind_model(only.id, capabilities=["text", "reasoning"], reasoning_efforts=[]))
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload(reasoning_effort="low"))
            assert excinfo.value.code == "AI_REASONING_UNSUPPORTED"
            assert calls == []

            await providers.chat_completion(_chat_payload())
            assert len(calls) == 1
            assert "reasoning_effort" not in calls[-1]["body"]
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_existing_default_effort_without_declared_list_is_preserved(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(
                _bind_model(
                    only.id,
                    capabilities=["text", "reasoning"],
                    reasoning_efforts=[],
                    default_reasoning_effort="medium",
                )
            )
            await db.commit()

            calls: list[dict] = []
            mp.setattr(providers, "_client", _factory(_ok, calls))
            await providers.chat_completion(_chat_payload())
            assert calls[-1]["body"]["reasoning_effort"] == "medium"

            with pytest.raises(providers.UpstreamError) as excinfo:
                await providers.chat_completion(_chat_payload(reasoning_effort="max"))
            assert excinfo.value.code == "AI_REASONING_UNSUPPORTED"
            assert len(calls) == 1
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_stream_uses_bound_upstream_name_and_reasoning(monkeypatch):
    _configure_master_key(monkeypatch)

    async def scenario(mp):
        engine, Session = make_session()
        await prepare(engine)
        mp.setattr(providers, "SessionLocal", Session)
        async with Session() as db:
            only = await _add_provider(db, "only", "https://only.example/v1")
            db.add(
                _bind_model(
                    only.id,
                    upstream_name="stream-vendor",
                    capabilities=["reasoning"],
                    reasoning_efforts=["medium"],
                    default_reasoning_effort="medium",
                )
            )
            await db.commit()

            calls: list[dict] = []

            def stream_handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(
                    200,
                    content=b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n',
                    headers={"content-type": "text/event-stream"},
                )

            mp.setattr(providers, "_client", _factory(stream_handler, calls))
            meta: dict = {}
            chunks = [chunk async for chunk in providers.chat_completion_stream(_chat_payload(), meta)]
            assert b"ok" in b"".join(chunks)
            assert len(calls) == 1
            assert calls[0]["body"]["model"] == "stream-vendor"
            assert calls[0]["body"]["reasoning_effort"] == "medium"
            assert calls[0]["body"]["stream"] is True
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))
