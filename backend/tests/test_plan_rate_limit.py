import json

import pytest

from app.ai import billing, gateway, providers
from app.ai.config import ai_settings
from tests._ai_db import add_user, make_session, prepare, run


@pytest.fixture(autouse=True)
def _reset_rate_state():
    billing.reset_rate_store()
    yield
    billing.reset_rate_store()


async def _burst(key, calls, **kwargs):
    return [await billing.rate_limited(key, **kwargs) for _ in range(calls)]


def _body(total=100):
    return {
        "choices": [{"message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 60, "completion_tokens": 40, "total_tokens": total},
    }


def _payload():
    return {"messages": [{"role": "user", "content": "你好"}]}


async def _answer_chat(db, principal, request_prefix, calls):
    outcomes = []
    for index in range(calls):
        response = await gateway.handle_chat(
            db, principal, _payload(), f"{request_prefix}-{index}"
        )
        outcomes.append(response.status_code)
    return outcomes


def test_rate_multiplier_for_plan():
    settings = ai_settings()
    assert settings.rate_multiplier_for("free") == 1
    assert settings.rate_multiplier_for("premium") == 3
    assert settings.rate_multiplier_for("ultra") == 5
    assert settings.rate_multiplier_for("owner") == 0
    assert settings.rate_multiplier_for("unknown") == settings.rate_multiplier_free
    assert settings.rate_multiplier_for(None) == settings.rate_multiplier_free


def test_rate_limited_multiplier_scales_cap(monkeypatch):
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)

    assert run(_burst("free", 3, multiplier=1)) == [True, True, False]
    assert run(_burst("premium", 7, multiplier=3)) == [
        True,
        True,
        True,
        True,
        True,
        True,
        False,
    ]
    assert all(run(_burst("owner", 50, multiplier=0)))


def test_rate_limited_default_multiplier_keeps_existing_callers(monkeypatch):
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)

    assert run(_burst("ocr:1", 4, limit=3)) == [True, True, True, False]
    assert run(_burst("chat:1", 3)) == [True, True, False]


def test_chat_free_plan_hits_cap(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, plan="free")
            principal = gateway.Principal(user_id=user.id, role=user.role, plan="free")

            async def fake_completion(payload, invocation=None):
                return _body()

            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)
            codes = await _answer_chat(db, principal, "free", 3)
            assert codes == [200, 200, 429]

            blocked = await gateway.handle_chat(db, principal, _payload(), "free-x")
            assert json.loads(blocked.body)["error"]["code"] == "AI_RATE_LIMITED"
        await engine.dispose()

    run(scenario())


def test_chat_premium_plan_gets_triple_cap(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, plan="premium")
            principal = gateway.Principal(user_id=user.id, role=user.role, plan="premium")

            async def fake_completion(payload, invocation=None):
                return _body()

            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)
            codes = await _answer_chat(db, principal, "premium", 7)
            assert codes == [200] * 6 + [429]
        await engine.dispose()

    run(scenario())


def test_chat_owner_plan_is_unlimited(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, role="owner", plan="owner")
            principal = gateway.Principal(user_id=user.id, role=user.role, plan="owner")

            async def fake_completion(payload, invocation=None):
                return _body()

            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)
            codes = await _answer_chat(db, principal, "owner", 10)
            assert codes == [200] * 10
        await engine.dispose()

    run(scenario())


def test_ocr_rate_limit_unaffected_by_plan(monkeypatch):
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)
    monkeypatch.setattr(ai_settings(), "ocr_rate_limit_per_minute", 4)

    assert run(_burst("ocr:2", 5, limit=ai_settings().ocr_rate_limit_per_minute)) == [
        True,
        True,
        True,
        True,
        False,
    ]
