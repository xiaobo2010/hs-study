import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlalchemy import pool

from app.core.config import settings
from app.db.base import Base
from app.models import Attempt, ContentItem, Job, KnowledgePoint, Mastery, Misconception
from app.models import RedeemCode, Redemption, ReviewTask, Rubric, User, UserPlanGrant
from app.models import UserProfile, VocabState, Word, WritingMaterial
from app.models import WritingFeedback, WritingVersion, WritingWork
from app.models.ai import AiApiKey, AiQuota, AiUsageLog
from app.models.asset import Asset
from app.models.asset_blob import AssetBlob
from app.models.coach import CoachMessage, CoachSession
from app.models.memory import MemoryChunk, MemoryItem
from app.models.note import MathNote
from app.models.library import Courseware, LibraryResource
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.models.wenshu import WenshuProfile

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
