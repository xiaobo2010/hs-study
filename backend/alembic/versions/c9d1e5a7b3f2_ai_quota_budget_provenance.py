from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9d1e5a7b3f2'
down_revision: Union[str, None] = 'c4a7e1d9b260'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ai_quota', sa.Column('budget_source', sa.String(length=16), nullable=True))
    op.add_column('ai_quota', sa.Column('budget_plan', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('ai_quota', 'budget_plan')
    op.drop_column('ai_quota', 'budget_source')
