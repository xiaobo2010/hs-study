from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JsonType, TimestampMixin


class LibraryResource(TimestampMixin, Base):
    __tablename__ = "library_resources"
    __table_args__ = (
        Index("ix_library_resources_user_kind_updated", "user_id", "kind", "updated_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="ready", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_type: Mapped[str | None] = mapped_column(String(32))
    payload: Mapped[dict | None] = mapped_column(JsonType)


class Courseware(Base):
    __tablename__ = "coursewares"
    __table_args__ = (
        UniqueConstraint("resource_id", name="uq_coursewares_resource_id"),
        Index("ix_coursewares_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("library_resources.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(255))
    original_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    original_bytes: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    status: Mapped[str] = mapped_column(String(16), default="ready", nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    converted_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages: Mapped[list | None] = mapped_column(JsonType, deferred=True)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
