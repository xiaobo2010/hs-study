from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core import storage_quota
from app.db.engine import SessionLocal
from app.models.coach import CoachMessage, CoachSession
from app.models.library import LibraryResource
from app.models.memory import MemoryItem
from app.models.note import MathNote
from app.models.user import User
from tests import _resource_app  # noqa: F401
from tests.conftest import auth_headers


def _run(coro):
    return asyncio.run(coro)


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(sa.select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return _run(run())


def test_storage_usage_includes_library_and_personal_texts(client):
    assert client.get("/api/v1/me/library", headers=auth_headers()).status_code == 200
    user_id = _user_id()

    async def seed() -> None:
        async with SessionLocal() as db:
            db.add(
                LibraryResource(
                    user_id=user_id,
                    kind="calculation",
                    title="计算",
                    summary="1+1",
                    status="ready",
                    size_bytes=123,
                    source_type="manual",
                    payload={"expression": "1+1", "result": 2, "angleMode": "deg"},
                )
            )
            db.add(MathNote(user_id=user_id, knowledge_code="K1", title="笔记", content="笔记"))
            db.add(MemoryItem(user_id=user_id, kind="personal", title="记忆", content="记忆"))
            session = CoachSession(user_id=user_id, title="会话")
            db.add(session)
            await db.flush()
            db.add(CoachMessage(session_id=session.id, user_id=user_id, role="user", content="对话"))
            await db.commit()

    _run(seed())

    async def usage():
        async with SessionLocal() as db:
            return await storage_quota.storage_usage(db, user_id)

    value = _run(usage())
    assert value["library"] == {"count": 1, "bytes": 123}
    assert value["texts"]["bytes"] == len("笔记记忆对话".encode())
    assert storage_quota.total_bytes(value) == 123 + len("笔记记忆对话".encode())


def test_library_migration_sqlite_upgrade_and_downgrade(tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'library.db'}")
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "f1a2b3c4d501_library_and_courseware.py"
    )
    spec = importlib.util.spec_from_file_location("library_migration_test", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "f1a2b3c4d501"
    assert migration.down_revision == "e4b7c2d8a901"
    with engine.begin() as connection:
        metadata.create_all(connection)
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        inspector = sa.inspect(connection)
        assert {"library_resources", "coursewares"}.issubset(inspector.get_table_names())
        resource_columns = {
            column["name"] for column in inspector.get_columns("library_resources")
        }
        assert {
            "id",
            "user_id",
            "kind",
            "title",
            "summary",
            "status",
            "size_bytes",
            "source_type",
            "payload",
            "created_at",
            "updated_at",
        } <= resource_columns
        courseware_columns = {
            column["name"] for column in inspector.get_columns("coursewares")
        }
        assert {
            "id",
            "resource_id",
            "user_id",
            "source_type",
            "original_name",
            "original_size",
            "original_bytes",
            "status",
            "page_count",
            "converted_bytes",
            "pages",
            "error_code",
            "created_at",
            "updated_at",
        } <= courseware_columns
        assert {
            index["name"] for index in inspector.get_indexes("library_resources")
        } >= {"ix_library_resources_user_id", "ix_library_resources_user_kind_updated"}
        migration.downgrade()
        assert not {"library_resources", "coursewares"} & set(
            sa.inspect(connection).get_table_names()
        )
    engine.dispose()
