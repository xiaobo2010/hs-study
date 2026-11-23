"""ai model upstream binding and capability metadata

Revision ID: f1a2b3c4d502
Revises: f1a2b3c4d501
Create Date: 2026-11-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d502"
down_revision: Union[str, None] = "f1a2b3c4d501"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_models") as batch_op:
        batch_op.add_column(sa.Column("provider_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("upstream_name", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("context_window", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("max_output_tokens", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("capabilities", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("reasoning_efforts", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("default_reasoning_effort", sa.String(length=32), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_ai_models_provider_id_ai_providers",
            "ai_providers",
            ["provider_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_ai_models_provider_id", ["provider_id"])


def downgrade() -> None:
    with op.batch_alter_table("ai_models") as batch_op:
        batch_op.drop_index("ix_ai_models_provider_id")
        batch_op.drop_constraint("fk_ai_models_provider_id_ai_providers", type_="foreignkey")
        batch_op.drop_column("default_reasoning_effort")
        batch_op.drop_column("reasoning_efforts")
        batch_op.drop_column("capabilities")
        batch_op.drop_column("max_output_tokens")
        batch_op.drop_column("context_window")
        batch_op.drop_column("upstream_name")
        batch_op.drop_column("provider_id")
