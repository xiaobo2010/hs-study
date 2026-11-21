from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "a8c2e6f4b1d9"
down_revision = "f7a1c9d2e6b4"
branch_labels = None
depends_on = None

_AUDIT_INDEXES = {
    "ix_admin_audit_actor_id": ["actor_user_id", "id"],
    "ix_admin_audit_action_id": ["action", "id"],
    "ix_admin_audit_target_id": ["target_type", "target_id", "id"],
    "ix_admin_audit_target_lookup": ["target_id", "id"],
    "ix_admin_audit_created_at": ["created_at"],
}


def upgrade() -> None:
    json_type = sa.JSON().with_variant(JSONB(), "postgresql")
    op.create_table(
        "admin_audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_username", sa.String(150)),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("before", json_type),
        sa.Column("after", json_type),
        sa.Column("request_id", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for name, columns in _AUDIT_INDEXES.items():
        op.create_index(name, "admin_audit_logs", columns)
    with op.batch_alter_table("content_items") as batch:
        batch.add_column(sa.Column("source_key", sa.String(255)))
        batch.add_column(sa.Column("version", sa.Integer(), server_default="1", nullable=False))
        batch.add_column(sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("uq_content_items_source_key", "content_items", ["subject", "kind", "source_key"], unique=True)
    op.create_index("ix_content_items_verification_id", "content_items", ["verification_status", "id"])


def downgrade() -> None:
    op.drop_index("ix_content_items_verification_id", table_name="content_items")
    op.drop_index("uq_content_items_source_key", table_name="content_items")
    with op.batch_alter_table("content_items") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("created_at")
        batch.drop_column("version")
        batch.drop_column("source_key")
    op.drop_table("admin_audit_logs")
