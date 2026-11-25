from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import inspect, select

from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.models import ContentItem, User
from app.seeds import (
    DEFAULT_DATA_DIR,
    WENSHU_LANGUP_ARGUMENTATIVE_EDITION,
    WENSHU_LANGUP_ARGUMENTATIVE_REVISION,
    import_wenshu,
    load_wenshu,
)

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "import_langup_overlay.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("import_langup_overlay", SCRIPT_PATH)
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


def _seed_legacy_langup():
    original = {
        item["id"]: item
        for item in json.loads((WENSHU_DIR / "langup.json").read_text(encoding="utf-8"))
    }
    records = [
        record for record in load_wenshu(WENSHU_DIR) if record["collection"] == "langup"
    ]

    async def seed():
        async with SessionLocal() as db:
            await import_wenshu(db, WENSHU_DIR)
            rows = (
                await db.execute(
                    select(ContentItem).where(
                        ContentItem.subject == "chinese",
                        ContentItem.source_key.in_([record["source_key"] for record in records]),
                    )
                )
            ).scalars().all()
            by_key = {row.source_key: row for row in rows}
            for record in records:
                row = by_key[record["source_key"]]
                stem = {key: value for key, value in record["stem"].items() if key != "source"}
                stem["payload"] = original[record["payload"]["id"]]
                stem["source"] = {
                    key: value
                    for key, value in record["stem"]["source"].items()
                    if key != "editorial"
                }
                row.stem = stem
            await db.commit()

    _run(seed())


def _stems():
    async def read():
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(ContentItem).where(
                        ContentItem.subject == "chinese",
                        ContentItem.source_key.like("wenshu:%"),
                    )
                )
            ).scalars().all()
        return {row.source_key: row.stem for row in rows}

    return _run(read())


def _langup_count():
    async def read():
        async with SessionLocal() as db:
            return len(
                (
                    await db.execute(
                        select(ContentItem).where(
                            ContentItem.subject == "chinese",
                            ContentItem.kind == "writing_reference",
                            ContentItem.source_key.like("wenshu:langup:%"),
                        )
                    )
                ).scalars().all()
            )

    return _run(read())


def _target_stem(source_key: str = "wenshu:langup:u01"):
    async def read():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(
                        ContentItem.subject == "chinese",
                        ContentItem.kind == "writing_reference",
                        ContentItem.source_key == source_key,
                    )
                )
            ).scalar_one()
        return row.stem

    return _run(read())


def test_script_dry_run_reports_22_and_rolls_back(tmp_path, capsys):
    _seed_legacy_langup()
    before = _stems()

    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 0
    assert _stems() == before

    output = capsys.readouterr().out
    assert "target_total: 22" in output
    assert "target_collection: langup=22" in output
    assert "planned_create: 0" in output
    assert "planned_update: 22" in output
    assert "planned_skip: 0" in output
    assert output.count('"source_key"') == 22
    assert "dry_run: 已回滚，未写入数据库" in output


def test_script_apply_updates_22_and_preserves_other_402_rows(tmp_path, capsys):
    _seed_legacy_langup()

    async def annotate():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:langup:u01")
                )
            ).scalar_one()
            row.answer = {"text": "keep-me"}
            row.difficulty = 3
            row.verification_status = "verified"
            await db.commit()
            return row.id, row.version

    before_id, before_version = _run(annotate())
    before = _stems()
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION)))
    assert code == 0
    after = _stems()

    changed = {key for key in before if before[key] != after[key]}
    assert len(changed) == 22
    assert all(key.startswith("wenshu:langup:") for key in changed)
    assert len(before) == 424
    assert len(before) - len(changed) == 402

    async def inspect_row():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:langup:u01")
                )
            ).scalar_one()

    row = _run(inspect_row())
    assert row.id == before_id
    assert row.answer == {"text": "keep-me"}
    assert row.difficulty == 3
    assert row.verification_status == "verified"
    assert row.version == before_version + 1
    assert row.stem["payload"]["genre"] == "argumentative"
    assert (
        row.stem["source"]["editorial"]["revision"]
        == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
    )

    output = capsys.readouterr().out
    assert 'applied_stats: {"total": 22, "created": 0, "updated": 22, "skipped": 0}' in output


def test_script_second_apply_is_noop(tmp_path, capsys):
    _seed_legacy_langup()
    assert _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION))) == 0
    before = _stems()

    assert _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION))) == 0
    assert _stems() == before

    lines = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("applied_stats: ")
    ]
    assert json.loads(lines[-1].split(": ", 1)[1]) == {
        "total": 22,
        "created": 0,
        "updated": 0,
        "skipped": 22,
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


def test_script_rejects_wrong_revision_type_or_words(tmp_path, capsys):
    original = json.loads(
        (WENSHU_DIR / WENSHU_LANGUP_ARGUMENTATIVE_EDITION).read_text(encoding="utf-8")
    )
    wrong_revision = json.loads(json.dumps(original))
    wrong_revision[0]["editorialRevision"] = "other-revision"
    wrong_type = json.loads(json.dumps(original))
    wrong_type[0]["words"] = "稀薄"
    wrong_words = json.loads(json.dumps(original))
    wrong_words[0]["words"] = ["不存在甲", "不存在乙", "不存在丙"]
    wrong_genre = json.loads(json.dumps(original))
    wrong_genre[0]["genre"] = "narrative"

    for index, document in enumerate((wrong_revision, wrong_type, wrong_words, wrong_genre)):
        target = tmp_path / f"case-{index}"
        shutil.copytree(WENSHU_DIR, target)
        (target / WENSHU_LANGUP_ARGUMENTATIVE_EDITION).write_text(
            json.dumps(document, ensure_ascii=False), encoding="utf-8"
        )
        code = _run(overlay_script.run(_args(dry_run=True, data_dir=target)))
        assert code == 2

    assert "受控错误" in capsys.readouterr().err


def test_script_refuses_missing_target_instead_of_creating(tmp_path, capsys):
    _seed_legacy_langup()

    async def remove_target():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:langup:u22")
                )
            ).scalar_one()
            await db.delete(row)
            await db.commit()

    _run(remove_target())
    assert _langup_count() == 21
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION)))
    assert code == 2
    assert _langup_count() == 21
    assert "拒绝：目标生产记录不存在" in capsys.readouterr().err


def test_script_refuses_non_public_managed_record(tmp_path, capsys):
    _seed_legacy_langup()

    async def make_private():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:langup:u01")
                )
            ).scalar_one()
            row.source_type = "user"
            await db.commit()

    _run(make_private())
    before = _stems()
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION)))
    assert code == 2
    assert _stems() == before
    assert "拒绝：目标不是公有受管记录" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("duplicate_subject", "duplicate_kind"),
    (("math", "writing_reference"), ("chinese", "material")),
)
def test_script_refuses_duplicate_source_key_across_subjects_or_kinds(
    capsys, duplicate_subject, duplicate_kind
):
    _seed_legacy_langup()

    async def add_duplicate():
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject=duplicate_subject,
                    kind=duplicate_kind,
                    stem={"collection": "langup", "payload": {"id": "u01"}},
                    source_type="bank",
                    verification_status="pending",
                    source_key="wenshu:langup:u01",
                )
            )
            await db.commit()

    _run(add_duplicate())
    before = _target_stem()
    assert _langup_count() == 22
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION)))
    assert code == 2
    assert _target_stem() == before
    assert "source_key 不唯一" in capsys.readouterr().err


def test_script_missing_active_edition_fails_closed(tmp_path, capsys):
    target = tmp_path / "missing-active-edition"
    shutil.copytree(
        WENSHU_DIR,
        target,
        ignore=shutil.ignore_patterns(WENSHU_LANGUP_ARGUMENTATIVE_EDITION),
    )
    code = _run(overlay_script.run(_args(dry_run=True, data_dir=target)))
    assert code == 2
    assert "missing wenshu langup edition" in capsys.readouterr().err


def test_script_refuses_bank_record_with_created_by_and_rolls_back(capsys):
    _seed_legacy_langup()

    async def attach_owner():
        async with SessionLocal() as db:
            user = User(
                authentik_uid="uid-langup-owner",
                username="langup-owner",
                email="langup-owner@example.com",
                name="Langup Owner",
            )
            db.add(user)
            await db.flush()
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:langup:u01")
                )
            ).scalar_one()
            row.created_by = user.id
            row.answer = {"text": "keep-me"}
            await db.commit()
            return user.id, row.id, row.version

    owner_id, row_id, before_version = _run(attach_owner())
    before = _target_stem()
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_LANGUP_ARGUMENTATIVE_REVISION)))
    assert code == 2
    assert _target_stem() == before
    assert "created_by=" in capsys.readouterr().err

    async def inspect_row():
        async with SessionLocal() as db:
            return await db.get(ContentItem, row_id)

    row = _run(inspect_row())
    assert row.created_by == owner_id
    assert row.version == before_version
    assert row.answer == {"text": "keep-me"}
    assert row.stem == before


def test_script_apply_requires_confirmation_token_when_non_interactive(monkeypatch):
    monkeypatch.setattr(overlay_script.sys.stdin, "isatty", lambda: False)
    code = _run(overlay_script.run(_args(apply=True, confirm="")))
    assert code == 2
