from alembic import op
import sqlalchemy as sa


revision = "f1a2b3c4d501"
down_revision = "e4b7c2d8a901"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "library_resources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("status", sa.String(16), server_default="ready", nullable=False),
        sa.Column("size_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source_type", sa.String(32)),
        sa.Column("payload", sa.JSON()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_library_resources_user_id", "library_resources", ["user_id"])
    op.create_index(
        "ix_library_resources_user_kind_updated",
        "library_resources",
        ["user_id", "kind", "updated_at"],
    )
    op.create_table(
        "coursewares",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "resource_id",
            sa.Integer(),
            sa.ForeignKey("library_resources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("original_name", sa.String(255)),
        sa.Column("original_size", sa.Integer(), server_default="0", nullable=False),
        sa.Column("original_bytes", sa.LargeBinary()),
        sa.Column("status", sa.String(16), server_default="ready", nullable=False),
        sa.Column("page_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("converted_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pages", sa.JSON()),
        sa.Column("error_code", sa.String(64)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("resource_id", name="uq_coursewares_resource_id"),
    )
    op.create_index("ix_coursewares_user_id", "coursewares", ["user_id"])


def downgrade():
    op.drop_index("ix_coursewares_user_id", table_name="coursewares")
    op.drop_table("coursewares")
    op.drop_index(
        "ix_library_resources_user_kind_updated", table_name="library_resources"
    )
    op.drop_index("ix_library_resources_user_id", table_name="library_resources")
    op.drop_table("library_resources")
