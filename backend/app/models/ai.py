from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AiApiKey(Base):
    __tablename__ = "ai_api_keys"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_ai_api_keys_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AiQuota(Base):
    __tablename__ = "ai_quota"
    __table_args__ = (UniqueConstraint("user_id", "period", "kind", name="uq_ai_quota_user_period_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    period: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="af", nullable=False)
    used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    limit_count: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_source: Mapped[str | None] = mapped_column(String(16))
    budget_plan: Mapped[str | None] = mapped_column(String(16))


class AiQuotaReservation(Base):
    __tablename__ = "ai_quota_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    endpoint: Mapped[str] = mapped_column(String(64), nullable=False)
    plan: Mapped[str | None] = mapped_column(String(16))
    period: Mapped[str] = mapped_column(String(8), nullable=False)
    day_period: Mapped[str | None] = mapped_column(String(8))
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    rate: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_models.id", ondelete="SET NULL"), index=True
    )
    provider_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_providers.id", ondelete="SET NULL"), index=True
    )
    provider_name_snapshot: Mapped[str | None] = mapped_column(String(64))
    upstream_name_snapshot: Mapped[str | None] = mapped_column(String(128))
    rating_target_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_rating_targets.id", ondelete="RESTRICT"), index=True
    )
    billed_units: Mapped[int | None] = mapped_column(Integer)
    charged_units: Mapped[int | None] = mapped_column(Integer)
    overage_units: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True, nullable=False
    )


class AiRatingTarget(Base):
    __tablename__ = "ai_rating_targets"
    __table_args__ = (
        UniqueConstraint(
            "provider_id", "upstream_name", name="uq_ai_rating_targets_provider_upstream"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("ai_providers.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    upstream_name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_name_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AiModelRating(Base):
    __tablename__ = "ai_model_ratings"
    __table_args__ = (
        CheckConstraint("value IN (-1, 1)", name="ck_ai_model_ratings_value"),
        UniqueConstraint("user_id", "target_id", name="uq_ai_model_ratings_user_target"),
        Index("ix_ai_model_ratings_target_value", "target_id", "value"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    target_id: Mapped[int] = mapped_column(
        ForeignKey("ai_rating_targets.id", ondelete="RESTRICT"), nullable=False
    )
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AiUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    api_key_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_api_keys.id", ondelete="SET NULL")
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(64), default="chat", nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer)
    units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    billed_units: Mapped[int | None] = mapped_column(Integer)
    charged_units: Mapped[int | None] = mapped_column(Integer)
    token_source: Mapped[str | None] = mapped_column(String(16))
    has_output: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rate_snapshot: Mapped[float | None] = mapped_column(Float)
    rating_target_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_rating_targets.id", ondelete="RESTRICT"), index=True
    )
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_models.id", ondelete="SET NULL"), index=True
    )
    provider_name_snapshot: Mapped[str | None] = mapped_column(String(64))
    model_name_snapshot: Mapped[str | None] = mapped_column(String(128))
    upstream_name_snapshot: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True, nullable=False
    )


class AiModel(Base):
    __tablename__ = "ai_models"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(128))
    logo_url: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_providers.id", ondelete="SET NULL"), index=True
    )
    upstream_name: Mapped[str | None] = mapped_column(String(128))
    context_window: Mapped[int | None] = mapped_column(Integer)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer)
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reasoning_efforts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    default_reasoning_effort: Mapped[str | None] = mapped_column(String(32))
    rate: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    min_plan: Mapped[str | None] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AiProvider(Base):
    __tablename__ = "ai_providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(32), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


@event.listens_for(AiRatingTarget, "before_update")
def _immutable_rating_target(mapper, connection, target: AiRatingTarget) -> None:
    state = inspect(target)
    for name in ("provider_id", "upstream_name"):
        if state.attrs[name].history.has_changes():
            raise ValueError("ai rating target identity is immutable")
