from alembic import op
import sqlalchemy as sa

revision = "f7a1c9d2e6b4"
down_revision = "e6f4a9c2d1b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("nickname", sa.String(40), nullable=True))
    op.add_column("user_profiles", sa.Column("avatar_url", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "avatar_url")
    op.drop_column("user_profiles", "nickname")
