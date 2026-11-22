from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models.memory import VectorType

revision = "d9f3a7b2c6e1"
down_revision = "a8c2e6f4b1d9"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reference_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_key", sa.String(64), nullable=False, unique=True),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("metadata", sa.JSON().with_variant(JSONB(), "postgresql")),
        sa.Column("embedding_model", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reference_subject_status", "reference_documents", ["subject", "status"])
    op.create_index("ix_reference_documents_batch_id", "reference_documents", ["batch_id"])
    op.create_table(
        "reference_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("embedding", sa.JSON().with_variant(VectorType(1024), "postgresql")),
        sa.Column("embedding_model", sa.String(128)),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_reference_chunk_index"),
    )
    op.create_index("ix_reference_chunks_document_id", "reference_chunks", ["document_id"])


def downgrade():
    op.drop_table("reference_chunks")
    op.drop_table("reference_documents")
