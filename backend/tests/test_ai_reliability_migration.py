import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = "a4d8e2c7f901"
CURRENT = "f3a9c1d7e5b2"


def migrate(path, command, revision):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", command, revision], cwd=ROOT,
        env={**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{path}",
             "STORAGE_DIR": str(path.parent / "uploads")},
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_existing_usage_survives_upgrade_downgrade_and_identity_is_guarded(tmp_path):
    path = tmp_path / "reliability-migration.db"
    migrate(path, "upgrade", PREVIOUS)
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as db:
        db.execute(text("INSERT INTO users(id,authentik_uid,role,plan) VALUES(1,'migration-user','student','free')"))
        db.execute(text("INSERT INTO ai_api_keys(id,user_id,name,token_hash,key_hint,enabled) VALUES(1,1,'history','synthetic','synthetic',1)"))
        db.execute(text("INSERT INTO ai_usage_logs(user_id,api_key_id,request_id,model,endpoint,status,latency_ms,units) VALUES(1,1,'old-call','legacy','chat','success',1,20)"))
        db.execute(text("INSERT INTO ai_quota(user_id,period,kind,used,limit_count) VALUES(1,'202611','af',20,100)"))
    engine.dispose()
    migrate(path, "upgrade", CURRENT)
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as db:
        db.execute(text("PRAGMA foreign_keys=ON"))
        db.commit()
        columns = {column["name"] for column in inspect(db).get_columns("ai_usage_logs")}
        assert {"rating_target_id", "has_output", "billed_units", "charged_units", "token_source"} <= columns
        row = db.execute(text("SELECT units,rating_target_id,has_output,billed_units FROM ai_usage_logs")).one()
        assert tuple(row) == (20, None, 0, None)
        assert db.scalar(text("SELECT reserved FROM ai_quota")) == 0
        db.execute(text("INSERT INTO ai_providers(id,name,base_url,key_encrypted,key_hint,enabled,priority) VALUES(1,'synthetic','https://provider.example','synthetic','synthetic',1,0)"))
        db.execute(text("INSERT INTO ai_rating_targets(id,provider_id,upstream_name,provider_name_snapshot) VALUES(1,1,'upstream','synthetic')"))
        db.execute(text("INSERT INTO ai_model_ratings(user_id,target_id,value) VALUES(1,1,1)"))
        db.commit()
        with pytest.raises(IntegrityError):
            db.execute(text("UPDATE ai_rating_targets SET upstream_name='other' WHERE id=1"))
        db.rollback()
        with pytest.raises(IntegrityError):
            db.execute(text("INSERT INTO ai_model_ratings(user_id,target_id,value) VALUES(1,1,0)"))
        db.rollback()
        with pytest.raises(IntegrityError):
            db.execute(text("DELETE FROM ai_providers WHERE id=1"))
        db.rollback()
        db.execute(text("DELETE FROM ai_api_keys WHERE id=1"))
        db.commit()
        assert db.scalar(text("SELECT api_key_id FROM ai_usage_logs")) is None
        assert db.scalar(text("SELECT units FROM ai_usage_logs")) == 20
    engine.dispose()
    migrate(path, "downgrade", PREVIOUS)
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as db:
        assert "ai_rating_targets" not in inspect(db).get_table_names()
        assert "reserved" not in {column["name"] for column in inspect(db).get_columns("ai_quota")}
        assert db.execute(text("SELECT units,model,api_key_id FROM ai_usage_logs")).one() == (20, "legacy", None)
    engine.dispose()
    migrate(path, "upgrade", CURRENT)
