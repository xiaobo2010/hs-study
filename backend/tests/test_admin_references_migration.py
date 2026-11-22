import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def test_admin_references_sqlite_upgrade_preserves_legacy_metadata(tmp_path, monkeypatch):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'references.db'}")
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    documents = sa.Table(
        "reference_documents", metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("metadata", sa.JSON()),
    )
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "e4b7c2d8a901_reference_owner_management.py"
    spec = importlib.util.spec_from_file_location("reference_migration_test", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as connection:
        metadata.create_all(connection)
        connection.execute(documents.insert(), [
            {"id": 1, "status": "active", "metadata": {"review_status": "reviewed", "review_note": "旧审阅"}},
            {"id": 2, "status": "active", "metadata": {"review_status": "remove"}},
            {"id": 3, "status": "active", "metadata": None},
        ])
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
        upgraded = sa.Table("reference_documents", sa.MetaData(), autoload_with=connection)
        rows = connection.execute(sa.select(upgraded).order_by(upgraded.c.id)).mappings().all()
        assert [row["review_status"] for row in rows] == ["retained", "removed", "pending"]
        assert rows[0]["review_note"] == "旧审阅" and rows[0]["version"] == 1
        assert rows[1]["status"] == "quarantined"
        assert "reference_files" in sa.inspect(connection).get_table_names()
        migration.downgrade()
        assert "reference_files" not in sa.inspect(connection).get_table_names()
        assert "version" not in {column["name"] for column in sa.inspect(connection).get_columns("reference_documents")}
    engine.dispose()
