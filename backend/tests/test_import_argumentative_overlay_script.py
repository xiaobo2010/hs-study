from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
from pathlib import Path

from sqlalchemy import inspect, select

from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.seeds import (
    DEFAULT_DATA_DIR,
    WENSHU_ARGUMENTATIVE_EDITION,
    WENSHU_ARGUMENTATIVE_REVISION,
    import_wenshu,
)

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "import_argumentative_overlay.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("import_argumentative_overlay", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


overlay_script = _load_script()


def _run(coro):
    return asyncio.run(coro)


def _args(*, dry_run: bool = False, apply: bool = False, data_dir: Path = WENSHU_DIR, confirm: str = ""):
    return argparse.Namespace(
        data_dir=data_dir,
        dry_run=dry_run,
        apply=apply,
        confirm_revision=confirm,
    )


def _without_overlay(tmp_path):
    target = tmp_path / "without-overlay"
    shutil.copytree(
        WENSHU_DIR,
        target,
        ignore=shutil.ignore_patterns(WENSHU_ARGUMENTATIVE_EDITION),
    )
    return target


def _seed_without_overlay(tmp_path):
    baseline = _without_overlay(tmp_path)

    async def seed():
        async with SessionLocal() as db:
            await import_wenshu(db, baseline)

    _run(seed())
    return baseline


def _stems():
    async def read():
        async with SessionLocal() as db:
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.source_key.like("wenshu:%")))
            ).scalars().all()
        return {row.source_key: row.stem for row in rows}

    return _run(read())


def test_script_dry_run_reports_112_and_rolls_back(tmp_path, capsys):
    _seed_without_overlay(tmp_path)
    before = _stems()

    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 0
    assert _stems() == before

    output = capsys.readouterr().out
    assert "target_total: 112" in output
    assert "target_collections: passages=32 frames=25 lexicon=55" in output
    assert "planned_create: 0" in output
    assert "planned_update: 112" in output
    assert "planned_skip: 0" in output
    assert output.count('"source_key"') == 112
    assert "dry_run: 已回滚，未写入数据库" in output


def test_script_apply_updates_112_and_preserves_other_rows(tmp_path, capsys):
    _seed_without_overlay(tmp_path)

    async def annotate():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:passages:p01")
                )
            ).scalar_one()
            row.answer = {"text": "keep-me"}
            row.difficulty = 3
            row.verification_status = "verified"
            await db.commit()
            return row.version

    before_version = _run(annotate())
    before = _stems()
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_ARGUMENTATIVE_REVISION)))
    assert code == 0
    after = _stems()

    changed = {key for key in before if before[key] != after[key]}
    assert len(changed) == 112
    assert all(
        key.startswith(("wenshu:passages:", "wenshu:frames:", "wenshu:lexicon:"))
        for key in changed
    )
    assert len(before) == 424
    assert len(before) - len(changed) == 312

    async def inspect_row():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:passages:p01")
                )
            ).scalar_one()

    row = _run(inspect_row())
    assert row.answer == {"text": "keep-me"}
    assert row.difficulty == 3
    assert row.verification_status == "verified"
    assert row.version == before_version + 1
    assert row.stem["source"]["editorial"]["revision"] == WENSHU_ARGUMENTATIVE_REVISION

    output = capsys.readouterr().out
    assert 'applied_stats: {"total": 112, "created": 0, "updated": 112, "skipped": 0}' in output


def test_script_second_apply_is_noop(tmp_path, capsys):
    _seed_without_overlay(tmp_path)
    assert _run(overlay_script.run(_args(apply=True, confirm=WENSHU_ARGUMENTATIVE_REVISION))) == 0
    before = _stems()

    assert _run(overlay_script.run(_args(apply=True, confirm=WENSHU_ARGUMENTATIVE_REVISION))) == 0
    assert _stems() == before

    lines = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("applied_stats: ")
    ]
    assert json.loads(lines[-1].split(": ", 1)[1]) == {
        "total": 112,
        "created": 0,
        "updated": 0,
        "skipped": 112,
    }


def test_script_dry_run_without_tables_reports_error_and_does_not_create(capsys):
    async def drop_tables():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    _run(drop_tables())
    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 2
    assert "dry-run 不创建任何表" in capsys.readouterr().err

    async def has_content_items():
        async with engine.connect() as conn:
            return await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table("content_items"))

    assert _run(has_content_items()) is False


def test_script_rejects_wrong_revision_or_collection_mismatch(tmp_path, capsys):
    original = json.loads((WENSHU_DIR / WENSHU_ARGUMENTATIVE_EDITION).read_text(encoding="utf-8"))
    wrong_revision = json.loads(json.dumps(original))
    wrong_revision["revision"] = "other-revision"
    missing_passage = json.loads(json.dumps(original))
    missing_passage["collections"]["passages"].pop()

    for index, document in enumerate((wrong_revision, missing_passage)):
        target = tmp_path / f"case-{index}"
        shutil.copytree(WENSHU_DIR, target)
        (target / WENSHU_ARGUMENTATIVE_EDITION).write_text(
            json.dumps(document, ensure_ascii=False), encoding="utf-8"
        )
        code = _run(overlay_script.run(_args(dry_run=True, data_dir=target)))
        assert code == 2

    assert "受控错误" in capsys.readouterr().err


def test_script_apply_requires_confirmation_token_when_non_interactive(monkeypatch):
    monkeypatch.setattr(overlay_script.sys.stdin, "isatty", lambda: False)
    code = _run(overlay_script.run(_args(apply=True, confirm="")))
    assert code == 2
