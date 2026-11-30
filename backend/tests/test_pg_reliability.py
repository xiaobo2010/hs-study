import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.ai import keys, quota, ratings
from app.ai.config import ai_settings
from app.ai.provider_crypto import encrypt_key
from app.core.config import settings
from app.models import Job, User
from app.models.ai import AiModel, AiModelRating, AiProvider, AiQuota, AiRatingTarget, AiUsageLog
from app.services.job_admission import admit_job

pytestmark = pytest.mark.skipif(not os.environ.get("PG_TEST_URL"), reason="PG_TEST_URL not set")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pg_sessions():
    url = os.environ["PG_TEST_URL"]
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT, env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    engine = create_async_engine(url, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    asyncio.run(engine.dispose())


async def new_user(sessions):
    async with sessions() as db:
        user = User(authentik_uid=f"pg-reliability-{uuid.uuid4().hex}", role="student", plan="free")
        db.add(user)
        await db.commit()
        return user.id


def test_pg_parallel_reservations_preserve_budget_and_finalize_once(pg_sessions):
    async def scenario():
        user_id = await new_user(pg_sessions)
        async with pg_sessions() as db:
            await quota.set_user_limit(db, user_id, 10)

        async def reserve():
            async with pg_sessions() as db:
                try:
                    return await quota.reserve(
                        db, user_id, "free", 6, request_id=uuid.uuid4().hex,
                        endpoint="pg-test", rate=1, model="test-model",
                    )
                except quota.QuotaError as exc:
                    assert exc.code == "AI_QUOTA_EXCEEDED"
                    return None

        results = await asyncio.gather(reserve(), reserve())
        assert sum(value is not None for value in results) == 1
        reservation_id = next(value for value in results if value)
        async with pg_sessions() as db:
            snapshot = await quota.snapshot(db, user_id, "free")
            assert snapshot["fuel"]["used"] == 0
            assert snapshot["fuel"]["reserved"] == 6

        async def settle():
            async with pg_sessions() as db:
                outcome = await quota.settle_reservation(db, reservation_id, 3)
                await db.commit()
                return outcome

        outcomes = await asyncio.gather(settle(), settle())
        assert sum(not outcome.already_settled for outcome in outcomes) == 1
        async with pg_sessions() as db:
            row = (await db.scalars(select(AiQuota).where(
                AiQuota.user_id == user_id, AiQuota.kind == quota.KIND,
            ))).one()
            assert (row.used, row.reserved) == (3, 0)
    asyncio.run(scenario())


def test_pg_queue_admission_is_atomic_across_connections(pg_sessions, monkeypatch):
    monkeypatch.setattr(settings, "job_max_active_per_user", 1)

    async def scenario():
        user_id = await new_user(pg_sessions)

        async def enqueue():
            async with pg_sessions() as db:
                try:
                    row = await admit_job(db, SimpleNamespace(id=user_id, plan="free"), "pg-test")
                    await db.commit()
                    return row.id
                except HTTPException as exc:
                    assert (exc.status_code, exc.detail) == (429, "job_queue_full")
                    return None

        results = await asyncio.gather(enqueue(), enqueue())
        assert sum(value is not None for value in results) == 1
        async with pg_sessions() as db:
            assert await db.scalar(select(func.count()).select_from(Job).where(Job.user_id == user_id)) == 1
    asyncio.run(scenario())


def test_pg_rating_unique_vote_and_fk_history(pg_sessions, monkeypatch):
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode())

    async def scenario():
        user_id = await new_user(pg_sessions)
        tag = uuid.uuid4().hex
        async with pg_sessions() as db:
            provider = AiProvider(
                name=f"provider-{tag}", base_url="https://pg-test.example/v1",
                key_encrypted=encrypt_key("synthetic-pg-test"), key_hint="synthetic",
            )
            db.add(provider)
            await db.flush()
            db.add(AiModel(name=f"model-{tag}", provider_id=provider.id, upstream_name="upstream"))
            target = await ratings.ensure_target(db, provider.id, "upstream", provider.name)
            target_id = target.id
            db.add(AiUsageLog(
                user_id=user_id, model=f"model-{tag}", status="success", request_id=tag,
                rating_target_id=target_id, has_output=True,
            ))
            await db.commit()

        async def vote(value):
            async with pg_sessions() as db:
                await ratings.put_rating(db, user_id, target_id, value)

        await asyncio.gather(vote("like"), vote("dislike"))
        async with pg_sessions() as db:
            assert await db.scalar(select(func.count()).select_from(AiModelRating).where(
                AiModelRating.user_id == user_id, AiModelRating.target_id == target_id,
            )) == 1
            stats = (await ratings.summaries(db, user_id, [target_id]))[target_id]
            assert stats["sample"] == 1
            assert stats["canRate"] is True
            await ratings.delete_rating(db, user_id, target_id)
            from sqlalchemy.exc import DBAPIError

            with pytest.raises(DBAPIError):
                await db.execute(update(AiRatingTarget).where(
                    AiRatingTarget.id == target_id
                ).values(upstream_name="not-allowed"))
            await db.rollback()
    asyncio.run(scenario())


def test_pg_delete_key_preserves_usage_with_foreign_keys(pg_sessions):
    async def scenario():
        user_id = await new_user(pg_sessions)
        async with pg_sessions() as db:
            created = await keys.create(db, user_id, "pg-history")
            log = AiUsageLog(
                user_id=user_id, api_key_id=created["id"], request_id=uuid.uuid4().hex,
                model="synthetic", status="success", units=3,
            )
            db.add(log)
            await db.commit()
            log_id = log.id
            await keys.delete_key(db, created["id"], user_id, False)
            await db.refresh(log)
            assert log.id == log_id and log.api_key_id is None and log.units == 3
    asyncio.run(scenario())


def test_pg_library_metadata_pagination_and_activity_dates(pg_sessions):
    from datetime import datetime, timezone

    from app.core.deps import CurrentUser
    from app.models import VocabState, Word
    from app.models.library import LibraryResource
    from app.routers import library
    from app.services import activity_query

    async def scenario():
        user_id = await new_user(pg_sessions)
        now = datetime.now(timezone.utc)
        values = [now.isoformat(), "not-a-date", "2026-02-30T10:00:00Z", "now", 123]
        async with pg_sessions() as db:
            for index, value in enumerate(values):
                word = Word(headword=f"pg-{uuid.uuid4().hex}")
                db.add(word)
                await db.flush()
                db.add(VocabState(user_id=user_id, word_id=word.id, fsrs_state={"last_attempt_at": value}))
            for kind in ("courseware", "calculation", "writing_practice"):
                db.add(LibraryResource(
                    user_id=user_id, kind=kind, title=f"{kind} boundary", summary="boundary summary",
                    status="ready", size_bytes=12, payload={"kind": "outline"},
                ))
            await db.commit()
            _, _, total = await activity_query.load_word_activity(db, user_id, now.date())
            assert total == 1
            principal = CurrentUser(id=user_id, authentik_uid="pg-reliability", username=None,
                                    email=None, name=None, role="student", plan="free")
            first = await library.list_library(kind=None, q=None, cursor=None, limit=2, user=principal, db=db)
            assert len(first.items) == 2 and first.next_cursor is not None
            second = await library.list_library(kind=None, q=None, cursor=first.next_cursor, limit=2, user=principal, db=db)
            ids = [item.id for item in [*first.items, *second.items]]
            assert len(ids) == len(set(ids)) == 3
            assert {item.kind for item in [*first.items, *second.items]} == {
                "courseware", "calculation", "writing_practice",
            }
            only = await library.list_library(kind="calculation", q=None, cursor=None, limit=10, user=principal, db=db)
            assert len(only.items) == 1 and only.items[0].kind == "calculation"
    asyncio.run(scenario())


def test_pg_new_schema_can_be_used_by_restricted_application_role(pg_sessions):
    from sqlalchemy import text

    async def scenario():
        tag = uuid.uuid4().hex[:12]
        role = f"hs_test_app_{tag}"
        async with pg_sessions() as db:
            await db.execute(text(f'CREATE ROLE "{role}" NOLOGIN'))
            try:
                await db.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))
                await db.execute(text(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
                await db.execute(text(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"'))
                await db.execute(text(f'SET LOCAL ROLE "{role}"'))
                user = User(authentik_uid=f"role-{tag}", role="student", plan="free")
                db.add(user)
                await db.flush()
                assert await db.scalar(text("SELECT COUNT(*) FROM ai_rating_targets")) is not None
                assert await db.scalar(text("SELECT COUNT(*) FROM ai_quota_reservations")) is not None
                provider = AiProvider(
                    name=f"role-provider-{tag}", base_url="https://role-test.example/v1",
                    key_encrypted="synthetic", key_hint="synthetic",
                )
                db.add(provider)
                await db.flush()
                target = await ratings.ensure_target(db, provider.id, "role-upstream", provider.name)
                db.add(AiModelRating(user_id=user.id, target_id=target.id, value=1))
                await db.flush()
                assert await db.scalar(select(AiModelRating.value).where(
                    AiModelRating.user_id == user.id, AiModelRating.target_id == target.id,
                )) == 1
                await db.execute(update(AiRatingTarget).where(
                    AiRatingTarget.id == target.id
                ).values(provider_name_snapshot="role-name-updated"))
                await db.execute(text("RESET ROLE"))
                await db.rollback()
            except BaseException:
                await db.rollback()
                raise
    asyncio.run(scenario())
