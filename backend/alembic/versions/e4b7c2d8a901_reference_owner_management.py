from alembic import op
import sqlalchemy as sa


revision = "e4b7c2d8a901"
down_revision = "d9f3a7b2c6e1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("reference_documents") as batch:
        batch.add_column(sa.Column("review_status", sa.String(16), server_default="pending", nullable=False))
        batch.add_column(sa.Column("review_note", sa.Text()))
        batch.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("reviewed_by", sa.Integer()))
        batch.add_column(sa.Column("version", sa.Integer(), server_default="1", nullable=False))
        batch.create_foreign_key("fk_reference_reviewed_by", "users", ["reviewed_by"], ["id"], ondelete="SET NULL")
    documents = sa.table(
        "reference_documents", sa.column("id", sa.Integer()), sa.column("metadata", sa.JSON()),
        sa.column("review_status", sa.String()), sa.column("review_note", sa.Text()), sa.column("status", sa.String()),
    )
    connection = op.get_bind()
    for row in connection.execute(sa.select(documents.c.id, documents.c.metadata)).mappings():
        meta = row["metadata"] or {}
        if not isinstance(meta, dict):
            continue
        legacy = meta.get("review_status", "pending")
        review = {"reviewed": "retained", "retain": "retained", "remove": "removed"}.get(legacy, legacy)
        if review not in {"pending", "retained", "removed"}:
            review = "pending"
        note = meta.get("review_note")
        connection.execute(documents.update().where(documents.c.id == row["id"]).values(
            review_status=review, review_note=note if isinstance(note, str) else None,
        ))
        if review == "removed":
            connection.execute(documents.update().where(documents.c.id == row["id"]).values(status="quarantined"))
    op.create_table(
        "reference_files",
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("reference_documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(64), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("reference_files")
    with op.batch_alter_table("reference_documents") as batch:
        batch.drop_constraint("fk_reference_reviewed_by", type_="foreignkey")
        for name in ("version", "reviewed_by", "reviewed_at", "review_note", "review_status"):
            batch.drop_column(name)
