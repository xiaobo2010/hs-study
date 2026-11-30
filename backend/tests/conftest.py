import asyncio
import os
from pathlib import Path

import pytest

DB_PATH = Path(os.environ.get("HS_TEST_DB", "/tmp/opencode/hs_study_test.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_PATH}"
os.environ["REDIS_URL"] = ""
os.environ["TRUSTED_HEADER"] = "true"
os.environ["COOKIE_SECURE"] = "false"
os.environ["APP_PORT"] = "8310"
os.environ.setdefault("AI_MODELS", "test-model")
os.environ.setdefault("AI_UPSTREAM_BASE_URL", "https://upstream.test/v1")
os.environ.setdefault("AI_UPSTREAM_API_KEY", "synthetic-test-key")
if "AI_DEFAULT_MODEL" not in os.environ:
    os.environ["AI_DEFAULT_MODEL"] = os.environ["AI_MODELS"].split(",")[0].strip()

from fastapi.testclient import TestClient

from app.core.session import get_session_store
from app.db.base import Base
from app.db.engine import engine
from app.main import app


def reset_database() -> None:
    async def run() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(run())


def auth_headers(
    uid: str = "uid-student",
    username: str = "student",
    groups: str = "study-users",
    email: str = "student@example.com",
    name: str = "Student",
) -> dict[str, str]:
    return {
        "X-Authentik-Uid": uid,
        "X-Authentik-Username": username,
        "X-Authentik-Email": email,
        "X-Authentik-Name": name,
        "X-Authentik-Groups": groups,
    }


@pytest.fixture(autouse=True)
def clean_state():
    reset_database()
    store = get_session_store()
    if hasattr(store, "clear"):
        store.clear()
    from app.core import idempotency

    idempotency.reset_store()
    from app.ai import billing

    billing.reset_rate_store()
    from app.services import coach_context_cache

    coach_context_cache._cache = None
    from app.routers import coach

    coach._attempts.clear()
    coach._locks.clear()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client
