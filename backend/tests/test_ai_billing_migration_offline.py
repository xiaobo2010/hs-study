import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_offline_postgres_upgrade_sql_generates(tmp_path):
    sql_path = tmp_path / "upgrade.sql"
    log_path = tmp_path / "upgrade.log"
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+asyncpg://test@127.0.0.1/isolated_offline",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    with sql_path.open("w") as sql:
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "alembic",
                "upgrade",
                "a4d8e2c7f901:f3a9c1d7e5b2",
                "--sql",
            ],
            cwd=BACKEND,
            env=env,
            stdout=sql,
            stderr=subprocess.PIPE,
            text=True,
        )
    log_path.write_text(result.stderr)
    assert result.returncode == 0, result.stderr
    sql_text = sql_path.read_text()
    assert "DROP CONSTRAINT IF EXISTS ai_usage_logs_api_key_id_fkey" in sql_text
    assert "fk_ai_usage_logs_api_key_id_ai_api_keys" in sql_text
    assert "ON DELETE SET NULL" in sql_text


def test_offline_postgres_downgrade_sql_generates(tmp_path):
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+asyncpg://test@127.0.0.1/isolated_offline",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "alembic",
            "downgrade",
            "f3a9c1d7e5b2:a4d8e2c7f901",
            "--sql",
        ],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "DROP CONSTRAINT IF EXISTS fk_ai_usage_logs_api_key_id_ai_api_keys" in result.stdout
