"""asset blobs table with backfill

Revision ID: b7e4c1a90d52
Revises: f2c8d5b70a14
Create Date: 2026-11-20 22:30:00.000000

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import LONGBLOB

from app.core.config import settings


revision: str = 'b7e4c1a90d52'
down_revision: Union[str, None] = 'f2c8d5b70a14'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _backfill_blobs() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text('SELECT id, filename FROM assets')).fetchall()
    root = Path(settings.storage_dir).expanduser()
    for asset_id, filename in rows:
        if not filename or Path(filename).name != filename:
            continue
        try:
            content = (root / filename).read_bytes()
        except OSError:
            continue
        bind.execute(
            sa.text('DELETE FROM asset_blobs WHERE asset_id = :asset_id'),
            {'asset_id': asset_id},
        )
        bind.execute(
            sa.text(
                'INSERT INTO asset_blobs (asset_id, content) '
                'VALUES (:asset_id, :content)'
            ),
            {'asset_id': asset_id, 'content': content},
        )


def upgrade() -> None:
    op.create_table(
        'asset_blobs',
        sa.Column('asset_id', sa.Integer(), nullable=False),
        sa.Column(
            'content',
            sa.LargeBinary().with_variant(LONGBLOB, 'mysql'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('asset_id'),
    )
    _backfill_blobs()


def downgrade() -> None:
    op.drop_table('asset_blobs')
