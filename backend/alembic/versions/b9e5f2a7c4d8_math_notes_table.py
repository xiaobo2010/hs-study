"""math notes table

Revision ID: b9e5f2a7c4d8
Revises: c7d2e8a4f9b1
Create Date: 2026-11-21 14:00:00.000000

双方言通用 DDL（SQLite / PostgreSQL），无 PG 专属类型。
knowledge_code 仅存字符串，不做对 knowledge_points 的外键（公共字典表，跨用户共享）。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b9e5f2a7c4d8"
down_revision: Union[str, None] = "c7d2e8a4f9b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "math_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("knowledge_code", sa.String(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_math_notes_user_id"), "math_notes", ["user_id"])
    op.create_index("ix_math_notes_user_knowledge", "math_notes", ["user_id", "knowledge_code"])


def downgrade() -> None:
    op.drop_index("ix_math_notes_user_knowledge", table_name="math_notes")
    op.drop_index(op.f("ix_math_notes_user_id"), table_name="math_notes")
    op.drop_table("math_notes")
