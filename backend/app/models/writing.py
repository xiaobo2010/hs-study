from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, json_column


class WritingMaterial(Base):
    __tablename__ = "writing_materials"
    __table_args__ = (
        Index(
            "uq_writing_materials_user_wenshu_card",
            "user_id",
            "wenshu_card_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 公开素材卡（wenshu card id）来源键：收藏同一张卡时据此复用同一条个人素材，
    # 避免重复入库；旧数据为 NULL，仍按普通个人素材处理。
    wenshu_card_id: Mapped[str | None] = mapped_column(String(128))
    uncollected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    themes: Mapped[list | None] = json_column(default=list)
    angles: Mapped[list | None] = json_column(default=list)
    origin: Mapped[str] = mapped_column(String(16), default="self", nullable=False)
    source: Mapped[str | None] = mapped_column(Text)
    verification: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    linked_work_ids: Mapped[list | None] = json_column(default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WritingWork(Base):
    __tablename__ = "writing_works"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(32), nullable=False)
    work_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WritingVersion(Base):
    __tablename__ = "writing_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("writing_works.id", ondelete="CASCADE"), index=True, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    framework: Mapped[dict | None] = json_column()
    text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WritingFeedback(Base):
    __tablename__ = "writing_feedbacks"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("writing_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rubric_id: Mapped[int | None] = mapped_column(ForeignKey("rubrics.id", ondelete="SET NULL"))
    score: Mapped[dict | None] = json_column()
    dimensions: Mapped[list | None] = json_column(default=list)
    paragraph_notes: Mapped[list | None] = json_column(default=list)
    overall: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
