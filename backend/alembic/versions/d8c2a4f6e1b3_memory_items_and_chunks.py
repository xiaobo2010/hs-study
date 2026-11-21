"""memory items and chunks tables

Revision ID: d8c2a4f6e1b3
Revises: b7e4c1a90d52
Create Date: 2026-11-21 10:00:00.000000

PostgreSQL 渲染 embedding 为 VECTOR(1024)（依赖 pgvector 扩展）；
SQLite/其他方言降级为 JSON 文本存 list[float]，保证现有测试全绿。
生产执行者需对该库具备 CREATE EXTENSION 权限（M0 验收项），执行前先确认权限与备份。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import JsonType
from app.models.memory import EMBEDDING_DIM, VectorType


revision: str = "d8c2a4f6e1b3"
down_revision: Union[str, None] = "b7e4c1a90d52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _embedding_column() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(VectorType(EMBEDDING_DIM), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "memory_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False, server_default="personal"),
        sa.Column("subject", sa.String(32), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", JsonType, nullable=True),
        sa.Column("source_type", sa.String(64), nullable=True),
        sa.Column("source_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("latest_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("active_revision", sa.Integer(), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.Column("last_error_code", sa.String(64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source_type", "source_id", name="uq_memory_items_user_source"),
    )
    op.create_index(op.f("ix_memory_items_user_id"), "memory_items", ["user_id"])
    op.create_index(
        "ix_memory_items_user_kind_subject", "memory_items", ["user_id", "kind", "subject"]
    )

    op.create_table(
        "memory_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("memory_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("embedding", _embedding_column(), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["memory_id"], ["memory_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("memory_id", "revision", "chunk_index", name="uq_memory_chunks_rev_index"),
    )
    op.create_index(op.f("ix_memory_chunks_memory_id"), "memory_chunks", ["memory_id"])
    op.create_index("ix_memory_chunks_user_revision", "memory_chunks", ["user_id", "revision"])


def downgrade() -> None:
    op.drop_table("memory_chunks")
    op.drop_table("memory_items")
