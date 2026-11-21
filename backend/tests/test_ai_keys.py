from datetime import datetime, timedelta, timezone

import pytest

from app.ai import keys
from tests._ai_db import add_user, make_session, prepare, run


def test_key_create_auth_revoke_cycle():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            created = await keys.create(db, user_id, "本地脚本")
            assert created["token"].startswith(keys.TOKEN_PREFIX)
            assert created["key_hint"] == created["token"][:8] + created["token"][-4:]
            assert "token_hash" not in created

            identity = await keys.authenticate(db, created["token"])
            assert identity.user_id == user_id
            assert identity.role == "student"

            await keys.delete_key(db, created["id"], user_id, False)
            with pytest.raises(keys.ApiKeyError) as excinfo:
                await keys.authenticate(db, created["token"])
            assert excinfo.value.status_code == 401
            assert excinfo.value.code == "AI_API_KEY_INVALID"
        await engine.dispose()

    run(scenario())


def test_key_invalid_inputs_share_one_error():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            for bad in (None, "", "shj_", "not-a-key", "shj_" + "x" * 10):
                with pytest.raises(keys.ApiKeyError) as excinfo:
                    await keys.authenticate(db, bad)
                assert excinfo.value.code == "AI_API_KEY_INVALID"
        await engine.dispose()

    run(scenario())


def test_key_expiry_and_disable():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            created = await keys.create(db, user_id, "k1")
            await keys.update_key(db, created["id"], user_id, False, {"enabled": False})
            with pytest.raises(keys.ApiKeyError):
                await keys.authenticate(db, created["token"])

            future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            await keys.update_key(db, created["id"], user_id, False, {"enabled": True, "expires_at": future})
            identity = await keys.authenticate(db, created["token"])
            assert identity.user_id == user_id

            with pytest.raises(keys.ApiKeyError) as excinfo:
                await keys.create(db, user_id, "k2", "2000-01-01T00:00:00+00:00")
            assert excinfo.value.code == "AI_API_KEY_BAD_EXPIRY"
        await engine.dispose()

    run(scenario())


def test_key_duplicate_name_and_ownership():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            other = await add_user(db)
            other_id, other_role = other.id, other.role
            created = await keys.create(db, user_id, "dup")
            with pytest.raises(keys.ApiKeyError) as excinfo:
                await keys.create(db, user_id, "dup")
            assert excinfo.value.code == "AI_API_KEY_DUPLICATE"

            with pytest.raises(keys.ApiKeyError) as excinfo:
                await keys.delete_key(db, created["id"], other_id, False)
            assert excinfo.value.status_code == 403

            await keys.delete_key(db, created["id"], other_id, True)
            remaining = await keys.list_for(db, user_id)
            assert remaining == []
        await engine.dispose()

    run(scenario())


def test_key_max_count():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            for index in range(keys.MAX_KEYS_PER_USER):
                await keys.create(db, user_id, f"k{index}")
            with pytest.raises(keys.ApiKeyError) as excinfo:
                await keys.create(db, user_id, "overflow")
            assert excinfo.value.code == "AI_API_KEY_LIMIT"
        await engine.dispose()

    run(scenario())
