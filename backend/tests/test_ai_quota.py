import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app.ai import quota
from app.ai.config import ai_settings
from app.core.deps import plan_from_groups
from tests._ai_db import add_user, make_session, prepare, run

BACKEND = Path(__file__).resolve().parents[1]


def test_plan_from_groups_mapping():
    assert plan_from_groups(["admins", "study-users"], "owner") == "owner"
    assert plan_from_groups(["study-users", "study-premium"], "student") == "premium"
    assert plan_from_groups(["study-users"], "student") == "free"
    assert plan_from_groups([], "student") == "free"
    assert plan_from_groups(["study-premium", "study-ultra"], "student") == "ultra"
    assert plan_from_groups(["study-ultra", "study-premium"], "student") == "ultra"


def test_plan_budget_defaults():
    settings = ai_settings()
    assert settings.plan_map == {
        "admins": "owner",
        "study-premium": "premium",
        "study-ultra": "ultra",
    }
    assert settings.monthly_af_free == 500
    assert settings.monthly_af_premium == 3000
    assert settings.monthly_af_ultra == 6000
    assert settings.monthly_af_owner == 0
    assert settings.daily_af_free == 50
    assert settings.daily_af_premium == 200
    assert settings.daily_af_ultra == 400
    assert settings.daily_af_owner == 0
    assert settings.af_ocr_fixed == 2


def test_plan_rank_order():
    assert quota.PLAN_RANK == {"free": 0, "premium": 1, "ultra": 2, "owner": 3}


def test_three_plan_monthly_limits():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            settings = ai_settings()
            for plan, expected in (
                ("free", settings.monthly_af_free),
                ("premium", settings.monthly_af_premium),
                ("ultra", settings.monthly_af_ultra),
                ("owner", settings.monthly_af_owner),
            ):
                user = await add_user(db, plan=plan)
                snap = await quota.snapshot(db, user.id, plan)
                assert snap["fuel"]["limit"] == expected
                assert snap["fuel"]["plan"] == plan
                assert snap["fuel"]["source"] == "plan_default"
                assert quota.default_limit_for(plan) == expected
        await engine.dispose()

    run(scenario())


def test_snapshot_source_states():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, plan = user.id, user.plan
            settings = ai_settings()

            snap = await quota.snapshot(db, user_id, plan)
            assert snap["fuel"]["source"] == "plan_default"
            assert snap["fuel"]["limit"] == settings.monthly_af_free

            row = await quota._ensure_row(
                db, user_id, quota.period_now(), quota.KIND, quota.default_limit_for(plan)
            )
            assert row.limit_count == settings.monthly_af_free
            snap_after = await quota.snapshot(db, user_id, plan)
            assert snap_after["fuel"]["source"] == "explicit"

            await quota.set_user_limit(db, user_id, 777, plan)
            snap_override = await quota.snapshot(db, user_id, plan)
            assert snap_override["fuel"]["source"] == "override"
            assert snap_override["fuel"]["limit"] == 777
        await engine.dispose()

    run(scenario())


def test_consume_until_limit_then_denied():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, plan = user.id, user.plan
            await quota.set_user_limit(db, user_id, 10, plan)

            allowed, used, limit = await quota.consume(db, user_id, plan, 6)
            assert (allowed, used, limit) == (True, 6, 10)

            allowed, used, limit = await quota.consume(db, user_id, plan, 4)
            assert (allowed, used, limit) == (True, 10, 10)

            allowed, used, limit = await quota.consume(db, user_id, plan, 1)
            assert not allowed
            assert used == 10 and limit == 10

            ok, _, _ = await quota.peek(db, user_id, plan)
            assert not ok
        await engine.dispose()

    run(scenario())


def test_daily_budget_blocks_even_with_monthly_room():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, plan = user.id, user.plan

            allowed, used, limit = await quota.consume(db, user_id, plan, 5)
            assert (allowed, used, limit) == (True, 5, ai_settings().monthly_af_free)

            allowed, used, limit = await quota.consume(db, user_id, plan, 1)
            assert not allowed
            assert used == 5
            assert limit == ai_settings().monthly_af_free

            ok, _, _ = await quota.peek(db, user_id, plan)
            assert not ok

            snap = await quota.snapshot(db, user_id, plan)
            assert snap["fuel"]["used"] == 5
            assert snap["fuel"]["daily"]["used"] == 5
            assert snap["fuel"]["daily"]["limit"] == 5
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ai_settings(), "daily_af_free", 5)
        mp.setattr(ai_settings(), "monthly_af_free", 500)
        run(scenario())


def test_daily_zero_is_finite_denial_for_paid_plans():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, plan = user.id, user.plan
            assert quota.daily_limit_for(plan) == 0
            assert await quota.peek(db, user_id, plan) == (False, 0, ai_settings().monthly_af_free)
            assert await quota.consume(db, user_id, plan, 1) == (
                False,
                0,
                ai_settings().monthly_af_free,
            )
            snap = await quota.snapshot(db, user_id, plan)
            assert snap["fuel"]["daily"] == {
                "period": quota.day_period_now(),
                "used": 0,
                "limit": 0,
            }
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ai_settings(), "daily_af_free", 0)
        run(scenario())


def test_owner_daily_cap_disabled():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db, role="owner", plan="owner")
            user_id, plan = user.id, user.plan
            allowed, used, limit = await quota.consume(db, user_id, plan, 300)
            assert allowed
            assert (used, limit) == (300, ai_settings().monthly_af_owner)
            snap = await quota.snapshot(db, user_id, plan)
            assert "daily" not in snap["fuel"]
        await engine.dispose()

    run(scenario())


def test_set_limit_preserves_used_and_reset_keeps_limit():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, plan = user.id, user.plan
            await quota.set_user_limit(db, user_id, 5000, plan)
            await quota.consume(db, user_id, plan, 40)

            entry = await quota.set_user_limit(db, user_id, 5000, plan)
            assert entry["used"] == 40
            assert entry["limit"] == 5000
            assert entry["kind"] == "af"

            entry = await quota.reset_used(db, user_id, plan)
            assert entry["used"] == 0
            assert entry["limit"] == 5000
        await engine.dispose()

    run(scenario())


def test_bad_limit_rejected():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id = user.id
            for bad in (-1, True, "100", 1.5):
                with pytest.raises(quota.QuotaError):
                    await quota.set_user_limit(db, user_id, bad)
        await engine.dispose()

    run(scenario())


def test_alembic_migration_renames_credits_kind(tmp_path):
    db_path = tmp_path / "af_mig.db"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_path}",
        "HS_TEST_DB": str(db_path),
    }

    def alembic(revision: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", revision],
            cwd=BACKEND,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr

    alembic("d51a6f9b30e7")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO users (authentik_uid, role, created_at) "
            "VALUES ('mig-uid', 'student', CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "INSERT INTO ai_quota (user_id, period, kind, used, limit_count) "
            "VALUES (1, '202611', 'credits', 3, 100)"
        )
        conn.commit()
    finally:
        conn.close()

    alembic("head")
    conn = sqlite3.connect(db_path)
    try:
        kinds = [row[0] for row in conn.execute("SELECT kind FROM ai_quota")]
        plan = conn.execute("SELECT plan FROM users WHERE authentik_uid='mig-uid'").fetchone()[0]
    finally:
        conn.close()
    assert kinds == ["af"]
    assert plan == "free"
