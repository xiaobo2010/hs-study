from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.models import ContentItem, User
from app.seeds import (
    DEFAULT_DATA_DIR,
    WENSHU_ARGUMENTATIVE_LEXICON_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_REVISION,
    WENSHU_LANGUP_ARGUMENTATIVE_COUNT,
    WENSHU_LANGUP_DEMO_MAX,
    WENSHU_LANGUP_DEMO_MIN,
    _stable_hash,
    import_wenshu_records_with_stats,
    load_wenshu,
)

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "import_argumentative_lexicon_overlay.py"
)
LEXICON_PATH = WENSHU_DIR / "lexicon.json"
EDITION_PATH = WENSHU_DIR / WENSHU_ARGUMENTATIVE_LEXICON_EDITION
LANGUP_PATH = WENSHU_DIR / "langup-argumentative.json"


def _load_script():
    spec = importlib.util.spec_from_file_location("import_argumentative_lexicon_overlay", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


overlay_script = _load_script()


def _run(coro):
    return asyncio.run(coro)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _args(*, dry_run: bool = False, apply: bool = False, data_dir: Path = WENSHU_DIR, confirm: str = ""):
    return argparse.Namespace(
        data_dir=data_dir,
        dry_run=dry_run,
        apply=apply,
        confirm_revision=confirm,
    )


def _final_word(item: dict) -> str:
    return item["next"] if "next" in item else item["w"]


def _seed_with_legacy_lexicon() -> None:
    records = load_wenshu(WENSHU_DIR)
    originals = _json(LEXICON_PATH)

    async def run():
        async with SessionLocal() as db:
            await import_wenshu_records_with_stats(db, records)
            rows = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key.like("wenshu:lexicon:%"))
                )
            ).scalars().all()
            by_key = {row.source_key: row for row in rows}
            for item in originals:
                row = by_key[f"wenshu:lexicon:h:{_stable_hash(item)}"]
                stem = json.loads(json.dumps(row.stem))
                stem["payload"] = dict(item)
                source = dict(stem["source"])
                source.pop("editorial", None)
                stem["source"] = source
                row.stem = stem
            await db.commit()

    _run(run())


def _stems(prefix: str = "wenshu:%") -> dict[str, dict]:
    async def read():
        async with SessionLocal() as db:
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.source_key.like(prefix)))
            ).scalars().all()
        return {row.source_key: row.stem for row in rows}

    return _run(read())


def test_lexicon_overlay_matches_word_contract():
    document = _json(EDITION_PATH)
    source = {item["w"]: item for item in _json(LEXICON_PATH)}
    langup = _json(LANGUP_PATH)

    assert document["revision"] == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
    assert document["collection"] == "lexicon"
    assert document["identity"] == "w"

    items = document["items"]
    assert len(items) == 55
    anchors = [item["w"] for item in items]
    finals = [_final_word(item) for item in items]
    assert len(set(anchors)) == 55
    assert set(anchors) == set(source)
    assert len(set(finals)) == 55
    assert all(len(word) >= 2 for word in finals)

    replaced = {item["w"] for item in items if "next" in item}
    assert len(replaced) == 31
    assert not (replaced & set(finals))
    for item in items:
        assert set(item) <= {"w", "next", "cat", "gloss", "bad", "good", "note"}
        assert {"w", "cat", "gloss", "bad", "good", "note"} <= set(item)
        for key, value in item.items():
            assert isinstance(value, str) and value.strip()
        if "next" in item:
            assert item["next"] != item["w"]

    langup_words = [word for item in langup for word in item["words"]]
    assert len(langup) == WENSHU_LANGUP_ARGUMENTATIVE_COUNT
    assert len(langup_words) == 66
    assert len(set(langup_words)) == 55
    assert set(langup_words) == set(finals)
    for item in langup:
        assert len(item["words"]) == 3
        assert len(set(item["words"])) == 3
        assert WENSHU_LANGUP_DEMO_MIN <= len(item["demo"]) <= WENSHU_LANGUP_DEMO_MAX
        assert all(word in item["demo"] for word in item["words"])


def test_lexicon_records_keep_source_identity_and_replace_payload_name():
    document = _json(EDITION_PATH)
    originals = _json(LEXICON_PATH)
    by_final = {_final_word(item): item for item in document["items"]}
    records = [record for record in load_wenshu(WENSHU_DIR) if record["collection"] == "lexicon"]

    assert len(records) == 55
    by_key = {record["source_key"]: record for record in records}
    assert set(by_key) == {f"wenshu:lexicon:h:{_stable_hash(item)}" for item in originals}

    for item in originals:
        record = by_key[f"wenshu:lexicon:h:{_stable_hash(item)}"]
        entry = by_final[record["payload"]["w"]]
        assert entry["w"] == item["w"]
        assert record["payload"] == {
            "w": _final_word(entry),
            "cat": entry["cat"],
            "gloss": entry["gloss"],
            "bad": entry["bad"],
            "good": entry["good"],
            "note": entry["note"],
        }
        editorial = record["stem"]["source"]["editorial"]
        assert editorial["revision"] == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
        assert editorial["collection"] == "lexicon"
        assert editorial["source_file"] == WENSHU_ARGUMENTATIVE_LEXICON_EDITION
        assert editorial["derived_from"]["file"] == "lexicon.json"


def _edition_dir(tmp_path, name: str, mutate) -> Path:
    target = tmp_path / name
    shutil.copytree(WENSHU_DIR, target)
    document = _json(EDITION_PATH)
    mutate(document)
    (target / WENSHU_ARGUMENTATIVE_LEXICON_EDITION).write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )
    return target


def test_lexicon_edition_rejects_contract_violations(tmp_path):
    def wrong_revision(document):
        document["revision"] = "other-revision"

    def unknown_top_key(document):
        document["extra"] = True

    def unknown_item_key(document):
        document["items"][0]["extra"] = "unexpected"

    def missing_item_field(document):
        document["items"][0].pop("note")

    def duplicate_source_key(document):
        document["items"][1]["w"] = document["items"][0]["w"]

    def unknown_source_word(document):
        document["items"][0]["w"] = "词库里没有的词"

    def self_replacement(document):
        document["items"][0]["next"] = document["items"][0]["w"]

    def duplicate_final_word(document):
        document["items"][1]["next"] = _final_word(document["items"][0])

    def keeps_replaced_word(document):
        document["items"][1]["next"] = document["items"][0]["w"]
        document["items"][0]["next"] = "全新的词"

    def missing_coverage(document):
        document["items"].pop()

    cases = (
        ("wrong-revision", wrong_revision, "revision must be"),
        ("unknown-top-key", unknown_top_key, "unknown keys"),
        ("unknown-item-key", unknown_item_key, "field-compatible"),
        ("missing-item-field", missing_item_field, "field-compatible"),
        ("duplicate-source-key", duplicate_source_key, "duplicate wenshu argumentative lexicon source key"),
        ("unknown-source-word", unknown_source_word, "not in the source lexicon"),
        ("self-replacement", self_replacement, "next must differ from w"),
        ("duplicate-final-word", duplicate_final_word, "duplicate wenshu argumentative lexicon word"),
        ("keeps-replaced-word", keeps_replaced_word, "keeps replaced words"),
        ("missing-coverage", missing_coverage, "must contain"),
    )
    for name, mutate, message in cases:
        target = _edition_dir(tmp_path, name, mutate)
        with pytest.raises(ValueError, match=message):
            load_wenshu(target)


def test_script_dry_run_reports_55_and_rolls_back(tmp_path, capsys):
    _seed_with_legacy_lexicon()
    before = _stems()

    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 0
    assert _stems() == before

    output = capsys.readouterr().out
    assert "target_total: 55" in output
    assert "target_collection: lexicon=55" in output
    assert "planned_create: 0" in output
    assert "planned_update: 55" in output
    assert "planned_skip: 0" in output
    assert output.count('"source_key"') == 55
    assert "dry_run: 已回滚，未写入数据库" in output


def test_script_apply_updates_55_and_preserves_other_rows(tmp_path, capsys):
    _seed_with_legacy_lexicon()

    async def annotate():
        async with SessionLocal() as db:
            user = User(
                authentik_uid="uid-lexicon-user",
                username="lexicon-user",
                email="lexicon@example.com",
                name="Lexicon",
            )
            db.add(user)
            await db.flush()
            passage = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:passages:p01")
                )
            ).scalar_one()
            passage.answer = {"text": "keep-me"}
            passage.verification_status = "verified"
            personal = ContentItem(
                subject="chinese",
                kind="writing_reference",
                stem={"collection": "materials", "payload": {"id": "mc9", "title": "我的素材"}},
                source_type="user",
                verification_status="verified",
                created_by=user.id,
            )
            db.add(personal)
            await db.commit()
            return passage.version, personal.id, dict(personal.stem)

    before_version, personal_id, personal_stem = _run(annotate())
    before = _stems()
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_ARGUMENTATIVE_LEXICON_REVISION)))
    assert code == 0
    after = _stems()

    changed = {key for key in before if before[key] != after[key]}
    assert len(changed) == 55
    assert all(key.startswith("wenshu:lexicon:") for key in changed)
    assert len(before) == 424
    assert len(before) - len(changed) == 369

    async def inspect_rows():
        async with SessionLocal() as db:
            passage = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:passages:p01")
                )
            ).scalar_one()
            personal = await db.get(ContentItem, personal_id)
        return passage, personal

    passage, personal = _run(inspect_rows())
    assert passage.answer == {"text": "keep-me"}
    assert passage.verification_status == "verified"
    assert passage.version == before_version
    assert passage.stem == before["wenshu:passages:p01"]
    assert personal.source_type == "user"
    assert personal.created_by is not None
    assert personal.stem == personal_stem

    output = capsys.readouterr().out
    assert 'applied_stats: {"total": 55, "created": 0, "updated": 55, "skipped": 0}' in output


def test_script_second_apply_is_noop(capsys):
    _seed_with_legacy_lexicon()
    confirm = WENSHU_ARGUMENTATIVE_LEXICON_REVISION
    assert _run(overlay_script.run(_args(apply=True, confirm=confirm))) == 0
    before = _stems()

    assert _run(overlay_script.run(_args(apply=True, confirm=confirm))) == 0
    assert _stems() == before

    lines = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("applied_stats: ")
    ]
    assert json.loads(lines[-1].split(": ", 1)[1]) == {
        "total": 55,
        "created": 0,
        "updated": 0,
        "skipped": 55,
    }


def test_script_rejects_unmanaged_target_row(capsys):
    _seed_with_legacy_lexicon()

    async def hijack():
        async with SessionLocal() as db:
            user = User(
                authentik_uid="uid-lexicon-hijack",
                username="lexicon-hijack",
                email="hijack@example.com",
                name="Hijack",
            )
            db.add(user)
            await db.flush()
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key.like("wenshu:lexicon:%"))
                )
            ).scalars().first()
            row.created_by = user.id
            await db.commit()

    _run(hijack())
    code = _run(overlay_script.run(_args(apply=True, confirm=WENSHU_ARGUMENTATIVE_LEXICON_REVISION)))
    assert code == 2
    assert "拒绝：目标不是公有受管记录" in capsys.readouterr().err


def test_script_dry_run_without_tables_reports_error_and_does_not_create(capsys):
    async def drop_tables():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    _run(drop_tables())
    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 2
    assert "dry-run 不创建任何表" in capsys.readouterr().err


def test_script_rejects_wrong_revision(tmp_path, capsys):
    def wrong_revision(document):
        document["revision"] = "other-revision"

    target = _edition_dir(tmp_path, "wrong-revision", wrong_revision)
    code = _run(overlay_script.run(_args(dry_run=True, data_dir=target)))
    assert code == 2
    assert "受控错误" in capsys.readouterr().err


def test_script_apply_requires_confirmation_token_when_non_interactive(monkeypatch):
    monkeypatch.setattr(overlay_script.sys.stdin, "isatty", lambda: False)
    code = _run(overlay_script.run(_args(apply=True, confirm="")))
    assert code == 2
