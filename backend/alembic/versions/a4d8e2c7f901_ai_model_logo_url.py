"""ai model logo data url

Revision ID: a4d8e2c7f901
Revises: c9d1e5a7b3f2
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a4d8e2c7f901"
down_revision: Union[str, None] = "c9d1e5a7b3f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_models") as batch_op:
        batch_op.add_column(sa.Column("logo_url", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ai_models") as batch_op:
        batch_op.drop_column("logo_url")
