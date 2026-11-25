from __future__ import annotations

import asyncio
import hashlib
import json
import re

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, User, WenshuProfile
from app.seeds import (
    DEFAULT_DATA_DIR,
    import_wenshu_records_with_stats,
    load_wenshu,
    run_import,
)

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
LANGUP_PATH = WENSHU_DIR / "langup.json"
EDITION_PATH = WENSHU_DIR / "langup-narrative.json"
MANIFEST_PATH = WENSHU_DIR / "manifest.json"
COUNTABLE_RE = re.compile(r"[0-9一二三四五六七八九十百千两]")


def _run(coro):
    return asyncio.run(coro)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _original_langup():
    return {item["id"]: item for item in _json(LANGUP_PATH)}


def _edition_langup():
    return {item["id"]: item for item in _json(EDITION_PATH)}


def _langup_records():
    return [record for record in load_wenshu(WENSHU_DIR) if record["collection"] == "langup"]


def _legacy_stem(record: dict) -> dict:
    original = _original_langup()[record["payload"]["id"]]
    stem = {key: value for key, value in record["stem"].items() if key != "source"}
    stem["payload"] = original
    stem["source"] = {
        key: value for key, value in record["stem"]["source"].items() if key != "editorial"
    }
    return stem


def test_narrative_edition_covers_every_drill_with_narrative_fields():
    source = _json(LANGUP_PATH)
    edition = _json(EDITION_PATH)

    assert len(source) == 22
    assert [item["id"] for item in edition] == [item["id"] for item in source]
    assert len({item["id"] for item in edition}) == 22

    for item, original in zip(edition, source):
        assert item["genre"] == "narrative"
        assert item["editorialRevision"] == "0.1.6"
        assert len(item["words"]) == 3
        assert all(word and word in item["demo"] for word in item["words"])
        assert 120 <= len(item["demo"]) <= 180
        assert COUNTABLE_RE.search(item["demo"])
        assert "我" in item["demo"]
        assert item["cards"] == []
        for key in ("plain", "skill", "demo", "why", "miss"):
            assert item[key].strip()
        assert item["plain"] != original["plain"] or item["demo"] != original["demo"]
        assert item["demo"] != original["demo"]
        assert item["miss"] != original["miss"]

    demos = [item["demo"] for item in edition]
    assert len(set(demos)) == 22


def test_load_wenshu_overlays_langup_and_keeps_extraction_provenance():
    records = load_wenshu(WENSHU_DIR)
    edition = _edition_langup()
    manifest = _json(MANIFEST_PATH)
    edition_sha = hashlib.sha256(EDITION_PATH.read_bytes()).hexdigest()
    original_sha = hashlib.sha256(LANGUP_PATH.read_bytes()).hexdigest()

    assert len(records) == 424
    langup = [record for record in records if record["collection"] == "langup"]
    assert len(langup) == 22
    assert {record["payload"]["id"] for record in langup} == set(edition)

    for record in langup:
        payload = record["payload"]
        assert payload == edition[payload["id"]]
        assert record["source_key"] == f"wenshu:langup:{payload['id']}"
        assert record["revised"] is True

        source = record["stem"]["source"]
        assert source["corpus"] == "wenshu"
        assert source["manifest"] == "manifest.json"
        assert source["source_path"] == manifest["source"]["path"]
        assert source["source_bytes"] == manifest["source"]["bytes"]
        assert source["source_sha256"] == manifest["source"]["sha256"]
        assert source["seed_meta"] == manifest["seed_meta"]

        editorial = source["editorial"]
        assert editorial["revision"] == "0.1.6"
        assert editorial["genre"] == "narrative"
        assert editorial["source_file"] == "langup-narrative.json"
        assert editorial["source_sha256"] == edition_sha
        assert editorial["source_bytes"] == EDITION_PATH.stat().st_size
        assert editorial["derived_from"]["file"] == "langup.json"
        assert editorial["derived_from"]["sha256"] == original_sha

    for record in records:
        if record["collection"] != "langup":
            assert "editorial" not in record["stem"]["source"]


def test_first_import_writes_narrative_payloads_and_rerun_is_noop():
    async def run():
        async with SessionLocal() as db:
            first = await import_wenshu_records_with_stats(db, load_wenshu(WENSHU_DIR))
            second = await import_wenshu_records_with_stats(db, load_wenshu(WENSHU_DIR))
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.subject == "chinese"))
            ).scalars().all()
        return first, second, rows

    first, second, rows = _run(run())
    assert first == {"total": 424, "created": 424, "updated": 0, "skipped": 0}
    assert second == {"total": 424, "created": 0, "updated": 0, "skipped": 424}
    assert len(rows) == 424
    assert sum(1 for row in rows if row.stem["collection"] == "langup") == 22
    assert all(
        row.stem["payload"]["genre"] == "narrative"
        for row in rows
        if row.stem["collection"] == "langup"
    )

    async def count_langup():
        async with SessionLocal() as db:
            return len(
                (
                    await db.execute(
                        select(ContentItem).where(ContentItem.source_key.like("wenshu:langup:%"))
                    )
                ).scalars().all()
            )

    assert _run(count_langup()) == 22


def test_reseed_upgrades_legacy_langup_once_then_stays_idempotent():
    records = _langup_records()

    async def seed_legacy():
        async with SessionLocal() as db:
            for record in records:
                db.add(
                    ContentItem(
                        subject="chinese",
                        kind=record["kind"],
                        stem=_legacy_stem(record),
                        source_type="bank",
                        verification_status="pending",
                        source_key=record["source_key"],
                    )
                )
            await db.commit()

    _run(seed_legacy())
    first = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}))
    second = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}))
    third = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}))

    assert first["chinese_wenshu_total"] == 424
    assert first["chinese_wenshu_created"] == 402
    assert first["chinese_wenshu_updated"] == 22
    assert second["chinese_wenshu_created"] == 0
    assert second["chinese_wenshu_updated"] == 0
    assert second["chinese_wenshu_skipped"] == 424
    assert third["chinese_wenshu_created"] == 0
    assert third["chinese_wenshu_updated"] == 0
    assert third["chinese_wenshu_skipped"] == 424
    assert first["chinese_context_supplement_created"] == 185
    assert second["chinese_context_supplement_created"] == 0
    assert second["chinese_context_supplement_skipped"] == 185

    async def inspect():
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key.like("wenshu:%"))
                )
            ).scalars().all()
            contexts = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return rows, contexts

    rows, contexts = _run(inspect())
    wenshu = [row for row in rows if not row.source_key.startswith("wenshu:dictation-wechat:")]
    langup = [row for row in wenshu if row.stem["collection"] == "langup"]
    assert len(wenshu) == 424
    assert len(langup) == 22
    assert all(row.stem["payload"]["genre"] == "narrative" for row in langup)
    assert all("editorial" in row.stem["source"] for row in langup)
    assert len(contexts) == 24 + 185


def test_reseed_preserves_user_wenshu_profile_and_personal_material():
    async def seed_user():
        async with SessionLocal() as db:
            user = User(
                authentik_uid="uid-narrative-user",
                username="narrative-user",
                email="narrative@example.com",
                name="Narrative",
            )
            db.add(user)
            await db.flush()
            profile = WenshuProfile(
                user_id=user.id,
                version=9,
                size_bytes=4321,
                data={
                    "fav": ["m01"],
                    "myCards": [{"id": "mc9", "title": "我的素材", "mine": True}],
                    "langup": {"idx": 3, "seen": ["u01"]},
                },
            )
            personal = ContentItem(
                subject="chinese",
                kind="writing_reference",
                stem={"collection": "materials", "payload": {"id": "mc9", "title": "我的素材"}},
                source_type="user",
                verification_status="verified",
            )
            db.add_all([profile, personal])
            await db.commit()
            return profile.id, personal.id, profile.version, dict(profile.data)

    profile_id, personal_id, version, data = _run(seed_user())
    first = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}))
    second = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}))
    assert first["chinese_wenshu_created"] == 424
    assert first["chinese_wenshu_updated"] == 0
    assert second["chinese_wenshu_updated"] == 0

    async def inspect():
        async with SessionLocal() as db:
            return await db.get(WenshuProfile, profile_id), await db.get(ContentItem, personal_id)

    profile, personal = _run(inspect())
    assert profile.version == version
    assert profile.size_bytes == 4321
    assert profile.data == data
    assert personal.source_key is None
    assert personal.source_type == "user"
    assert personal.verification_status == "verified"
    assert personal.stem == {
        "collection": "materials",
        "payload": {"id": "mc9", "title": "我的素材"},
    }


def test_dry_run_reports_projected_writes_without_persisting():
    summary = _run(run_import(DEFAULT_DATA_DIR, {"chinese"}, dry_run=True))
    assert summary["chinese_wenshu_total"] == 424
    assert summary["chinese_wenshu_created"] == 424
    assert summary["chinese_wenshu_updated"] == 0
    assert summary["chinese_context_supplement_created"] == 185

    async def count():
        async with SessionLocal() as db:
            return len(
                (await db.execute(select(ContentItem).where(ContentItem.subject == "chinese")))
                .scalars()
                .all()
            )

    assert _run(count()) == 0
