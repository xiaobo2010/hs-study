"""writing_materials table

Revision ID: d51a6f9b30e7
Revises: c3f8d1a72b94
Create Date: 2026-11-20 16:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd51a6f9b30e7'
down_revision: Union[str, None] = 'c3f8d1a72b94'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('writing_materials',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('themes', sa.JSON(), nullable=True),
    sa.Column('angles', sa.JSON(), nullable=True),
    sa.Column('origin', sa.String(length=16), nullable=False),
    sa.Column('source', sa.Text(), nullable=True),
    sa.Column('verification', sa.String(length=32), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('linked_work_ids', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_writing_materials_user_id'), 'writing_materials', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_writing_materials_user_id'), table_name='writing_materials')
    op.drop_table('writing_materials')
