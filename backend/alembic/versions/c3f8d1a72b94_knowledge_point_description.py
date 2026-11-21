"""knowledge_points.description column

Revision ID: c3f8d1a72b94
Revises: af34b64325df
Create Date: 2026-11-20 14:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3f8d1a72b94'
down_revision: Union[str, None] = 'af34b64325df'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('knowledge_points', sa.Column('description', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('knowledge_points', 'description')
