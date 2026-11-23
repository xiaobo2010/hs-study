import ast
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "f1a2b3c4d502_ai_model_upstream_binding.py"
)

NEW_COLUMNS = (
    "provider_id",
    "upstream_name",
    "context_window",
    "max_output_tokens",
    "capabilities",
    "reasoning_efforts",
    "default_reasoning_effort",
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("ai_model_upstream_binding", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_revision_chain_and_new_columns() -> None:
    tree = ast.parse(MIGRATION.read_text())
    assignments = {
        node.target.id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    }
    assert assignments["revision"] == "f1a2b3c4d502"
    assert assignments["down_revision"] == "f1a2b3c4d501"

    source = MIGRATION.read_text()
    for column in NEW_COLUMNS:
        assert f'"{column}"' in source
        assert source.count(f'"{column}"') >= 2
    assert "ix_ai_models_provider_id" in source
    assert "fk_ai_models_provider_id_ai_providers" in source
    assert 'ondelete="SET NULL"' in source


def test_migration_preserves_existing_rows_and_round_trips(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE ai_providers (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(64) NOT NULL UNIQUE
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE ai_models (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(128) NOT NULL UNIQUE,
                    display_name VARCHAR(128),
                    rate FLOAT NOT NULL DEFAULT 1,
                    min_plan VARCHAR(16),
                    enabled BOOLEAN NOT NULL DEFAULT 1,
                    updated_by INTEGER,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO ai_models (name, display_name, rate, min_plan, enabled) "
                "VALUES ('legacy-keep-me', '旧模型', 2.5, 'premium', 1)"
            )
        )

    module = _load_migration()
    with engine.begin() as conn:
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            module.upgrade()

        columns = {column["name"] for column in inspect(conn).get_columns("ai_models")}
        assert set(NEW_COLUMNS).issubset(columns)
        row = conn.execute(
            text("SELECT name, display_name, rate, min_plan, capabilities FROM ai_models")
        ).one()
        assert row.name == "legacy-keep-me"
        assert row.display_name == "旧模型"
        assert row.rate == 2.5
        assert row.min_plan == "premium"
        assert row.capabilities == "[]"
        assert conn.execute(text("SELECT COUNT(*) FROM ai_models")).scalar_one() == 1

        with Operations.context(context):
            module.downgrade()
        columns = {column["name"] for column in inspect(conn).get_columns("ai_models")}
        assert not set(NEW_COLUMNS).intersection(columns)
        assert conn.execute(text("SELECT name, rate FROM ai_models")).one() == (
            "legacy-keep-me",
            2.5,
        )
    engine.dispose()
