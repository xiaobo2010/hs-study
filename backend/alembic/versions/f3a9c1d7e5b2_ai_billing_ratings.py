"""ai billing reservations and model ratings

Revision ID: f3a9c1d7e5b2
Revises: a4d8e2c7f901
Create Date: 2026-11-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "f3a9c1d7e5b2"
down_revision: Union[str, None] = "a4d8e2c7f901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

USAGE_COLUMNS = (
    sa.Column("rating_target_id", sa.Integer(), nullable=True),
    sa.Column("model_id", sa.Integer(), nullable=True),
    sa.Column("provider_name_snapshot", sa.String(length=64), nullable=True),
    sa.Column("model_name_snapshot", sa.String(length=128), nullable=True),
    sa.Column("upstream_name_snapshot", sa.String(length=128), nullable=True),
    sa.Column("has_output", sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column("billed_units", sa.Integer(), nullable=True),
    sa.Column("charged_units", sa.Integer(), nullable=True),
    sa.Column("token_source", sa.String(length=16), nullable=True),
)


def _create_target_guard() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS ai_rating_targets_immutable_trg
            BEFORE UPDATE OF provider_id, upstream_name ON ai_rating_targets
            BEGIN
                SELECT RAISE(ABORT, 'ai rating target identity is immutable');
            END
            """
        )
        return
    op.execute(
        """
        CREATE OR REPLACE FUNCTION ai_rating_targets_immutable_fn()
        RETURNS trigger AS $$
        BEGIN
            IF NEW.provider_id IS DISTINCT FROM OLD.provider_id
               OR NEW.upstream_name IS DISTINCT FROM OLD.upstream_name THEN
                RAISE EXCEPTION 'ai rating target identity is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute("DROP TRIGGER IF EXISTS ai_rating_targets_immutable_trg ON ai_rating_targets")
    op.execute(
        """
        CREATE TRIGGER ai_rating_targets_immutable_trg
        BEFORE UPDATE ON ai_rating_targets
        FOR EACH ROW EXECUTE FUNCTION ai_rating_targets_immutable_fn()
        """
    )


def _drop_target_guard() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS ai_rating_targets_immutable_trg")
        return
    op.execute("DROP TRIGGER IF EXISTS ai_rating_targets_immutable_trg ON ai_rating_targets")
    op.execute("DROP FUNCTION IF EXISTS ai_rating_targets_immutable_fn()")


def _create_job_indexes() -> None:
    op.create_index(
        "ix_jobs_user_status", "jobs", ["user_id", "status"], if_not_exists=True
    )
    op.create_index(
        "ix_jobs_user_created_at",
        "jobs",
        ["user_id", "created_at"],
        if_not_exists=True,
    )


def _drop_job_indexes() -> None:
    op.drop_index("ix_jobs_user_created_at", table_name="jobs", if_exists=True)
    op.drop_index("ix_jobs_user_status", table_name="jobs", if_exists=True)


def _create_reservations() -> None:
    op.create_table(
        "ai_quota_reservations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("endpoint", sa.String(length=64), nullable=False),
        sa.Column("plan", sa.String(length=16), nullable=True),
        sa.Column("period", sa.String(length=8), nullable=False),
        sa.Column("day_period", sa.String(length=8), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("rate", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("provider_id", sa.Integer(), nullable=True),
        sa.Column("provider_name_snapshot", sa.String(length=64), nullable=True),
        sa.Column("upstream_name_snapshot", sa.String(length=128), nullable=True),
        sa.Column("rating_target_id", sa.Integer(), nullable=True),
        sa.Column("billed_units", sa.Integer(), nullable=True),
        sa.Column("charged_units", sa.Integer(), nullable=True),
        sa.Column("overage_units", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["model_id"], ["ai_models.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"], ["ai_providers.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["rating_target_id"], ["ai_rating_targets.id"], ondelete="RESTRICT"
        ),
    )
    op.create_index(
        "ix_ai_quota_reservations_user_id", "ai_quota_reservations", ["user_id"]
    )
    op.create_index(
        "ix_ai_quota_reservations_request_id", "ai_quota_reservations", ["request_id"]
    )
    op.create_index(
        "ix_ai_quota_reservations_model_id", "ai_quota_reservations", ["model_id"]
    )
    op.create_index(
        "ix_ai_quota_reservations_provider_id",
        "ai_quota_reservations",
        ["provider_id"],
    )
    op.create_index(
        "ix_ai_quota_reservations_rating_target_id",
        "ai_quota_reservations",
        ["rating_target_id"],
    )
    op.create_index(
        "ix_ai_quota_reservations_created_at",
        "ai_quota_reservations",
        ["created_at"],
    )


def _create_targets() -> None:
    op.create_table(
        "ai_rating_targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_id", sa.Integer(), nullable=False),
        sa.Column("upstream_name", sa.String(length=128), nullable=False),
        sa.Column("provider_name_snapshot", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"], ["ai_providers.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "provider_id", "upstream_name", name="uq_ai_rating_targets_provider_upstream"
        ),
    )
    op.create_index(
        "ix_ai_rating_targets_provider_id", "ai_rating_targets", ["provider_id"]
    )
    op.create_table(
        "ai_model_ratings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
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
        sa.CheckConstraint("value IN (-1, 1)", name="ck_ai_model_ratings_value"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["target_id"], ["ai_rating_targets.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "user_id", "target_id", name="uq_ai_model_ratings_user_target"
        ),
    )
    op.create_index("ix_ai_model_ratings_user_id", "ai_model_ratings", ["user_id"])
    op.create_index(
        "ix_ai_model_ratings_target_value",
        "ai_model_ratings",
        ["target_id", "value"],
    )


def _usage_foreign_keys() -> dict[str, str]:
    from alembic import context

    if context.is_offline_mode():
        return {"api_key_id": "ai_usage_logs_api_key_id_fkey"}
    bind = op.get_bind()
    found: dict[str, str] = {}
    for item in sa.inspect(bind).get_foreign_keys("ai_usage_logs"):
        columns = item.get("constrained_columns") or []
        name = item.get("name")
        if name and columns:
            found[columns[0]] = name
    return found


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    op.add_column(
        "ai_quota",
        sa.Column("reserved", sa.Integer(), server_default="0", nullable=False),
    )
    _create_targets()
    _create_reservations()
    _create_target_guard()
    _create_job_indexes()

    if dialect == "sqlite":
        with op.batch_alter_table(
            "ai_usage_logs", recreate="always", naming_convention=NAMING
        ) as batch:
            batch.drop_constraint(
                "fk_ai_usage_logs_api_key_id_ai_api_keys", type_="foreignkey"
            )
            batch.create_foreign_key(
                "fk_ai_usage_logs_api_key_id_ai_api_keys",
                "ai_api_keys",
                ["api_key_id"],
                ["id"],
                ondelete="SET NULL",
            )
            for column in USAGE_COLUMNS:
                batch.add_column(column)
            batch.create_foreign_key(
                "fk_ai_usage_logs_rating_target_id_ai_rating_targets",
                "ai_rating_targets",
                ["rating_target_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            batch.create_foreign_key(
                "fk_ai_usage_logs_model_id_ai_models",
                "ai_models",
                ["model_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch.create_index(
                "ix_ai_usage_logs_rating_target_id", ["rating_target_id"]
            )
            batch.create_index("ix_ai_usage_logs_model_id", ["model_id"])
    else:
        if context.is_offline_mode():
            op.execute(
                "ALTER TABLE ai_usage_logs "
                "DROP CONSTRAINT IF EXISTS ai_usage_logs_api_key_id_fkey"
            )
        else:
            names = _usage_foreign_keys()
            if "api_key_id" in names:
                op.drop_constraint(names["api_key_id"], "ai_usage_logs", type_="foreignkey")
        op.create_foreign_key(
            "fk_ai_usage_logs_api_key_id_ai_api_keys",
            "ai_usage_logs",
            "ai_api_keys",
            ["api_key_id"],
            ["id"],
            ondelete="SET NULL",
        )
        for column in USAGE_COLUMNS:
            op.add_column("ai_usage_logs", column)
        op.create_foreign_key(
            "fk_ai_usage_logs_rating_target_id_ai_rating_targets",
            "ai_usage_logs",
            "ai_rating_targets",
            ["rating_target_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            "fk_ai_usage_logs_model_id_ai_models",
            "ai_usage_logs",
            "ai_models",
            ["model_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            "ix_ai_usage_logs_rating_target_id", "ai_usage_logs", ["rating_target_id"]
        )
        op.create_index("ix_ai_usage_logs_model_id", "ai_usage_logs", ["model_id"])


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    _drop_job_indexes()
    _drop_target_guard()
    if dialect == "sqlite":
        with op.batch_alter_table(
            "ai_usage_logs", recreate="always", naming_convention=NAMING
        ) as batch:
            batch.drop_index("ix_ai_usage_logs_model_id")
            batch.drop_index("ix_ai_usage_logs_rating_target_id")
            batch.drop_constraint(
                "fk_ai_usage_logs_model_id_ai_models", type_="foreignkey"
            )
            batch.drop_constraint(
                "fk_ai_usage_logs_rating_target_id_ai_rating_targets",
                type_="foreignkey",
            )
            batch.drop_constraint(
                "fk_ai_usage_logs_api_key_id_ai_api_keys", type_="foreignkey"
            )
            batch.create_foreign_key(
                "fk_ai_usage_logs_api_key_id_ai_api_keys",
                "ai_api_keys",
                ["api_key_id"],
                ["id"],
            )
            for column in reversed(USAGE_COLUMNS):
                batch.drop_column(column.name)
    else:
        op.drop_index("ix_ai_usage_logs_model_id", table_name="ai_usage_logs")
        op.drop_index("ix_ai_usage_logs_rating_target_id", table_name="ai_usage_logs")
        op.drop_constraint(
            "fk_ai_usage_logs_model_id_ai_models", "ai_usage_logs", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_ai_usage_logs_rating_target_id_ai_rating_targets",
            "ai_usage_logs",
            type_="foreignkey",
        )
        if context.is_offline_mode():
            op.execute(
                "ALTER TABLE ai_usage_logs DROP CONSTRAINT IF EXISTS "
                "fk_ai_usage_logs_api_key_id_ai_api_keys"
            )
        else:
            op.drop_constraint(
                "fk_ai_usage_logs_api_key_id_ai_api_keys",
                "ai_usage_logs",
                type_="foreignkey",
            )
        op.create_foreign_key(
            "fk_ai_usage_logs_api_key_id_ai_api_keys",
            "ai_usage_logs",
            "ai_api_keys",
            ["api_key_id"],
            ["id"],
        )
        for column in reversed(USAGE_COLUMNS):
            op.drop_column("ai_usage_logs", column.name)
    op.drop_index("ix_ai_model_ratings_target_value", table_name="ai_model_ratings")
    op.drop_index("ix_ai_model_ratings_user_id", table_name="ai_model_ratings")
    op.drop_table("ai_model_ratings")
    for index in (
        "ix_ai_quota_reservations_created_at",
        "ix_ai_quota_reservations_rating_target_id",
        "ix_ai_quota_reservations_provider_id",
        "ix_ai_quota_reservations_model_id",
        "ix_ai_quota_reservations_request_id",
        "ix_ai_quota_reservations_user_id",
    ):
        op.drop_index(index, table_name="ai_quota_reservations")
    op.drop_table("ai_quota_reservations")
    op.drop_index("ix_ai_rating_targets_provider_id", table_name="ai_rating_targets")
    op.drop_table("ai_rating_targets")
    with op.batch_alter_table("ai_quota") as batch:
        batch.drop_column("reserved")
