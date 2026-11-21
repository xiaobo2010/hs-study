import asyncio
import itertools

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models import ai as _ai_models
from app.models import user as _user_models
from app.models.user import User

_counter = itertools.count()


def run(coro):
    return asyncio.run(coro)


def make_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def prepare(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def add_user(db, role="student", plan="free"):
    user = User(
        authentik_uid=f"uid-{role}-{next(_counter)}", username="tester", role=role, plan=plan
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user
