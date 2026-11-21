"""coach sessions and messages tables

Revision ID: c7d2e8a4f9b1
Revises: d8c2a4f6e1b3
Create Date: 2026-11-21 12:00:00.000000

双方言通用 DDL（SQLite / PostgreSQL），无 PG 专属类型。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import JsonType


revision: str = "c7d2e8a4f9b1"
down_revision: Union[str, None] = "d8c2a4f6e1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "coach_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False, server_default="新的对话"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_coach_sessions_user_updated", "coach_sessions", ["user_id", "updated_at"])

    op.create_table(
        "coach_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("meta", JsonType, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["session_id"], ["coach_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_coach_messages_session_id_id", "coach_messages", ["session_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_coach_messages_session_id_id", table_name="coach_messages")
    op.drop_table("coach_messages")
    op.drop_index("ix_coach_sessions_user_updated", table_name="coach_sessions")
    op.drop_table("coach_sessions")
