import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PG_TEST_URL"), reason="PG_TEST_URL not set")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PG_TEST_URL = os.environ.get("PG_TEST_URL", "")


def _script_head() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None
    return head


@pytest.fixture(scope="module")
def pg_engine():
    from sqlalchemy import pool
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(PG_TEST_URL, poolclass=pool.NullPool)
    yield engine

    async def cleanup() -> None:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
            await conn.exec_driver_sql("CREATE SCHEMA public")
        await engine.dispose()

    asyncio.run(cleanup())


def test_alembic_upgrade_head_from_empty_db(pg_engine):
    env = {**os.environ, "DATABASE_URL": PG_TEST_URL}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"alembic failed:\n{result.stdout}\n{result.stderr}"

    async def read_version() -> str | None:
        from sqlalchemy import text

        async with pg_engine.connect() as conn:
            return await conn.scalar(text("SELECT version_num FROM alembic_version"))

    assert asyncio.run(read_version()) == _script_head()


def test_core_smoke_users_profile_today_isolation(pg_engine):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.db.engine import get_db
    from app.main import app
    from app.models import Attempt, ReviewTask
    from app.routers.today import clear_today_cache

    session_factory = async_sessionmaker(pg_engine, expire_on_commit=False)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            headers_a = {
                "X-Authentik-Uid": "pg-uid-a",
                "X-Authentik-Username": "pg-a",
                "X-Authentik-Email": "pg-a@example.com",
                "X-Authentik-Name": "PgA",
                "X-Authentik-Groups": "study-users",
            }
            headers_b = {
                "X-Authentik-Uid": "pg-uid-b",
                "X-Authentik-Username": "pg-b",
                "X-Authentik-Email": "pg-b@example.com",
                "X-Authentik-Name": "PgB",
                "X-Authentik-Groups": "study-users",
            }

            session_a = client.get("/api/v1/auth/session", headers=headers_a)
            assert session_a.status_code == 200
            user_a = session_a.json()["user"]
            session_b = client.get("/api/v1/auth/session", headers=headers_b)
            assert session_b.status_code == 200
            user_b = session_b.json()["user"]
            assert user_a["id"] != user_b["id"]

            updated = client.put(
                "/api/v1/profile", headers=headers_a, json={"grade": "高三", "province": "浙江"}
            )
            assert updated.status_code == 200
            assert updated.json()["grade"] == "高三"

            profile_a = client.get("/api/v1/profile", headers=headers_a)
            assert profile_a.status_code == 200
            assert profile_a.json()["grade"] == "高三"
            profile_b = client.get("/api/v1/profile", headers=headers_b)
            assert profile_b.status_code == 200
            assert profile_b.json()["grade"] is None

            async def seed_isolation_rows() -> None:
                async with session_factory() as db:
                    db.add(Attempt(user_id=user_a["id"], raw_answer={"text": "a"}, correct=True))
                    db.add(
                        ReviewTask(
                            user_id=user_a["id"], subject="math", status="pending", origin="pg_it"
                        )
                    )
                    await db.commit()

            asyncio.run(seed_isolation_rows())
            clear_today_cache(user_a["id"])
            clear_today_cache(user_b["id"])

            today_a = client.get("/api/v1/today/tasks", headers=headers_a).json()
            today_b = client.get("/api/v1/today/tasks", headers=headers_b).json()
            assert today_a["streak"] == 1
            assert [t["subject"] for t in today_a["tasks"]] == ["math"]
            assert today_b["streak"] == 0
            assert today_b["tasks"] == []

            async def check_row_isolation() -> tuple[int, int]:
                from sqlalchemy import func, select

                async with session_factory() as db:
                    attempts_a = await db.scalar(
                        select(func.count()).select_from(Attempt).where(Attempt.user_id == user_a["id"])
                    )
                    attempts_b = await db.scalar(
                        select(func.count()).select_from(Attempt).where(Attempt.user_id == user_b["id"])
                    )
                    return int(attempts_a or 0), int(attempts_b or 0)

            assert asyncio.run(check_row_isolation()) == (1, 0)
    finally:
        app.dependency_overrides.pop(get_db, None)
        clear_today_cache()


def test_memory_chunks_use_pgvector_vector_1024(pg_engine):
    async def check():
        from sqlalchemy import text

        async with pg_engine.connect() as conn:
            extname = await conn.scalar(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            )
            coltype = await conn.scalar(
                text(
                    "SELECT format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
                    "JOIN pg_class c ON c.oid = a.attrelid "
                    "WHERE c.relname = 'memory_chunks' AND a.attname = 'embedding' AND a.attnum > 0"
                )
            )
            return extname, coltype

    extname, coltype = asyncio.run(check())
    assert extname == "vector", "pgvector extension must be created by the migration"
    assert coltype == "vector(1024)", f"unexpected embedding column type: {coltype!r}"
