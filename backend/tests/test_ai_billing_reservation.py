import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.ai import billing, quota
from app.ai.config import ai_settings
from app.ai.gateway import Principal
from app.ai.providers import UpstreamError
from app.ai.provider_crypto import encrypt_key
from app.models.ai import AiModel, AiProvider, AiRatingTarget, AiUsageLog
from tests._ai_db import add_user, make_session, prepare, run


def _payload(content="hello", **extra):
    return {
        "model": "test-model",
        "messages": [{"role": "user", "content": content}],
        **extra,
    }


def test_prepare_freezes_rate_and_settle_releases_once():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            await quota.set_user_limit(db, user.id, 100, "free")
            principal = Principal(user_id=user.id, role=user.role, plan="free")
            invocation = await billing.prepare(
                db, principal, "req-1", payload=_payload()
            )
            snap = await quota.snapshot(db, user.id, "free")
            assert snap["fuel"]["reserved"] == invocation.amount
            assert snap["fuel"]["used"] == 0
            assert invocation.rate == 1.0

            billed = await billing.settle(
                db,
                principal,
                "req-1",
                model=invocation.model,
                status="success",
                invocation=invocation,
                tokens={"prompt_tokens": 100, "completion_tokens": 50},
                prompt_chars=5,
                completion_chars=10,
                has_output=True,
            )
            assert billed == 1
            again = await billing.settle(
                db,
                principal,
                "req-1",
                model=invocation.model,
                status="success",
                invocation=invocation,
            )
            assert again == billed
            snap = await quota.snapshot(db, user.id, "free")
            assert snap["fuel"]["used"] == 1
            assert snap["fuel"]["reserved"] == 0
            logs = list((await db.scalars(select(AiUsageLog))).all())
            assert len(logs) == 1
            assert logs[0].billed_units == 1
            assert logs[0].charged_units == 1
            assert logs[0].token_source == "provider_derived"
        await engine.dispose()

    run(scenario())


def test_settle_never_consumes_other_active_reservations():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id = user.id
            await quota.set_user_limit(db, user_id, 10, "free")
            first = await quota.reserve(
                db, user_id, "free", 8, request_id="r1", endpoint="chat",
                rate=1.0, model="test-model",
            )
            second = await quota.reserve(
                db, user_id, "free", 2, request_id="r2", endpoint="chat",
                rate=1.0, model="test-model",
            )
            with pytest.raises(quota.QuotaError):
                await quota.reserve(
                    db, user_id, "free", 1, request_id="r3", endpoint="chat",
                    rate=1.0, model="test-model",
                )
            outcome = await quota.settle_reservation(db, first, 12)
            await db.commit()
            assert outcome.billed_units == 12
            assert outcome.charged_units == 8
            assert outcome.overage_units == 4
            row = await quota._get_row(db, user_id, quota.period_now())
            assert row.used == 8
            assert row.reserved == 2
            final = await quota.settle_reservation(db, second, 2)
            await db.commit()
            row = await quota._get_row(db, user_id, quota.period_now())
            assert final.charged_units == 2
            assert row.used == 10
            assert row.reserved == 0
        await engine.dispose()

    run(scenario())


def test_monthly_and_daily_charge_are_equal_when_daily_is_tighter(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            await quota.set_user_limit(db, user.id, 10, "free")
            reservation = await quota.reserve(
                db, user.id, "free", 3, request_id="r1", endpoint="chat",
                rate=1.0, model="test-model",
            )
            outcome = await quota.settle_reservation(db, reservation, 9)
            await db.commit()
            assert outcome.charged_units == 3
            monthly = await quota._get_row(db, user.id, quota.period_now())
            daily = await quota._get_row(db, user.id, quota.day_period_now(), quota.DAILY_KIND)
            assert monthly.used == 3
            assert daily.used == 3
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ai_settings(), "daily_af_free", 3)
        run(scenario())


def test_prepare_creates_shared_rating_target_for_aliases(monkeypatch):
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            provider = AiProvider(
                name="p1",
                base_url="https://upstream.test/v1",
                key_encrypted=encrypt_key("sk-p1"),
                key_hint="hint",
                enabled=True,
            )
            db.add(provider)
            await db.commit()
            db.add(AiModel(name="alias-a", provider_id=provider.id, upstream_name="upstream-x", enabled=True, rate=2))
            db.add(AiModel(name="alias-b", provider_id=provider.id, upstream_name="upstream-x", enabled=True, rate=2))
            await db.commit()
            user = await add_user(db)
            await quota.set_user_limit(db, user.id, 1000, "free")
            principal = Principal(user_id=user.id, role=user.role, plan="free")
            first = await billing.prepare(
                db, principal, "req-a", payload={**_payload(), "model": "alias-a"}
            )
            second = await billing.prepare(
                db, principal, "req-b", payload={**_payload(), "model": "alias-b"}
            )
            assert first.rate == 2.0
            assert first.route.rating_target_id is not None
            assert first.route.rating_target_id == second.route.rating_target_id
            targets = list((await db.scalars(select(AiRatingTarget))).all())
            assert len(targets) == 1
            assert targets[0].upstream_name == "upstream-x"
        await engine.dispose()

    run(scenario())


def test_assistant_tool_call_with_empty_content_is_valid_but_multi_choices_rejected():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            await quota.set_user_limit(db, user.id, 1000, "free")
            principal = Principal(user_id=user.id, role=user.role, plan="free")
            from app.services.coach_tools import tool_schemas

            schema = tool_schemas(True, True)[0]
            name = schema["function"]["name"]
            payload = {
                "model": "test-model",
                "messages": [
                    {"role": "user", "content": "hi"},
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {"name": name, "arguments": "{}"},
                            }
                        ],
                    },
                ],
                "tools": [schema],
            }
            invocation = await billing.prepare(
                db, principal, "req-tool", payload=payload, allow_tools=True
            )
            assert invocation.payload["max_tokens"] > 0
            with pytest.raises(UpstreamError):
                await billing.prepare(
                    db, principal, "req-tool-2", payload=payload, allow_tools=False
                )
            with pytest.raises(Exception):
                await billing.prepare(
                    db,
                    principal,
                    "req-n",
                    payload={**_payload(), "n": 2},
                )
        await engine.dispose()

    run(scenario())


def test_malformed_role_is_a_bad_request_not_type_error():
    from app.ai import providers

    route = providers.ModelRoute(candidates=(), upstream_model="m", model_name="m")
    with pytest.raises(providers.UpstreamError):
        providers.validate_chat_payload(
            {"messages": [{"role": ["user"], "content": "hi"}]}, route
        )
