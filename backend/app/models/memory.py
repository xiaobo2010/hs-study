from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.db.base import Base, JsonType, TimestampMixin

EMBEDDING_DIM = 1024

MEMORY_KINDS = frozenset({"personal", "writing_material", "math_note"})
MEMORY_STATUSES = frozenset({"pending", "active", "failed"})
MEMORY_SUBJECTS = frozenset({"chinese", "math", "english"})
ALLOWED_METADATA_KEYS = frozenset(
    {"topic", "themes", "angles", "knowledge_codes", "source", "verification", "note"}
)


class VectorType(UserDefinedType):
    """pgvector VECTOR 列类型，DDL 直写，不依赖 pgvector Python 包。

    asyncpg 直写 VECTOR 参数可能需注册 text codec，留待 M2 写入链路实测。
    """

    cache_ok = True

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        super().__init__()
        self.dim = dim

    def get_col_spec(self) -> str:
        return f"VECTOR({self.dim})"

    def bind_processor(self, dialect):
        if dialect.name != "postgresql":
            return None

        def process(value):
            if value is None:
                return None
            if not isinstance(value, (list, tuple)):
                raise TypeError("embedding must be a list of floats")
            return "[" + ",".join(repr(float(v)) for v in value) + "]"

        return process

    def result_processor(self, dialect, coltype):
        if dialect.name != "postgresql":
            return None

        def process(value):
            if value is None:
                return None
            if isinstance(value, (list, tuple)):
                return [float(v) for v in value]
            return [float(part) for part in str(value).strip("[]").split(",") if part.strip()]

        return process


EmbeddingType = JSON().with_variant(VectorType(EMBEDDING_DIM), "postgresql")


def sanitize_metadata(data: dict | None) -> dict | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("metadata must be a dict")
    unknown = set(data) - ALLOWED_METADATA_KEYS
    if unknown:
        raise ValueError(f"metadata keys not allowed: {sorted(unknown)}")
    return dict(data)


class MemoryItem(TimestampMixin, Base):
    __tablename__ = "memory_items"
    __table_args__ = (
        UniqueConstraint("user_id", "source_type", "source_id", name="uq_memory_items_user_source"),
        Index("ix_memory_items_user_kind_subject", "user_id", "kind", "subject"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), default="personal", nullable=False)
    subject: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict | None] = mapped_column("metadata", JsonType)
    source_type: Mapped[str | None] = mapped_column(String(64))
    source_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    latest_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    active_revision: Mapped[int | None] = mapped_column(Integer)
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MemoryChunk(Base):
    __tablename__ = "memory_chunks"
    __table_args__ = (
        UniqueConstraint("memory_id", "revision", "chunk_index", name="uq_memory_chunks_rev_index"),
        Index("ix_memory_chunks_user_revision", "user_id", "revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    memory_id: Mapped[int] = mapped_column(
        ForeignKey("memory_items.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list | None] = mapped_column(EmbeddingType)
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
