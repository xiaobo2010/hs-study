"""writing material wenshu card link

Revision ID: b2d6f0a8c4e1
Revises: f3a9c1d7e5b2
Create Date: 2026-12-02 11:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2d6f0a8c4e1"
down_revision: Union[str, None] = "f3a9c1d7e5b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "writing_materials",
        sa.Column("wenshu_card_id", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "uq_writing_materials_user_wenshu_card",
        "writing_materials",
        ["user_id", "wenshu_card_id"],
        unique=True,
    )
    op.add_column(
        "writing_materials",
        sa.Column("uncollected_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("writing_materials", "uncollected_at")
    op.drop_index(
        "uq_writing_materials_user_wenshu_card",
        table_name="writing_materials",
    )
    op.drop_column("writing_materials", "wenshu_card_id")
