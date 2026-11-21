"""user plan and af quota kind

Revision ID: b3d7c1e54a92
Revises: d51a6f9b30e7
Create Date: 2026-11-20 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b3d7c1e54a92'
down_revision: Union[str, None] = 'd51a6f9b30e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('plan', sa.String(length=32), server_default='free', nullable=False))
    with op.batch_alter_table('ai_quota') as batch:
        batch.alter_column('period', existing_type=sa.String(length=6), type_=sa.String(length=8))
    op.execute("UPDATE ai_quota SET kind='af' WHERE kind='credits'")
    op.execute("UPDATE ai_quota SET limit_count=500 WHERE kind='af' AND limit_count=200000")
    op.execute("UPDATE ai_quota SET limit_count=20000 WHERE kind='af' AND limit_count=1000000")


def downgrade() -> None:
    with op.batch_alter_table('ai_quota') as batch:
        batch.alter_column('period', existing_type=sa.String(length=8), type_=sa.String(length=6))
    op.execute("UPDATE ai_quota SET kind='credits' WHERE kind='af'")
    op.drop_column('users', 'plan')
