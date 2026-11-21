"""job priority column

Revision ID: f2c8d5b70a14
Revises: e4b7c2a91d38
Create Date: 2026-11-20 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f2c8d5b70a14'
down_revision: Union[str, None] = 'e4b7c2a91d38'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'jobs',
        sa.Column('priority', sa.Integer(), server_default='0', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('jobs', 'priority')
