from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, User, WenshuProfile
from app.seeds import (
    DEFAULT_DATA_DIR,
    WENSHU_ARGUMENTATIVE_COLLECTIONS,
    WENSHU_ARGUMENTATIVE_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_REVISION,
    WENSHU_ARGUMENTATIVE_REVISION,
    WENSHU_LANGUP_ARGUMENTATIVE_EDITION,
    WENSHU_LANGUP_ARGUMENTATIVE_IDS,
    WENSHU_LANGUP_ARGUMENTATIVE_REVISION,
    WENSHU_LANGUP_CLAIM_KIND,
    WENSHU_LANGUP_PLAIN_MAX,
    WENSHU_LANGUP_PLAIN_MIN,
    classify_langup_claim,
    import_wenshu_records_with_stats,
    load_wenshu,
    run_import,
)

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
LANGUP_PATH = WENSHU_DIR / "langup.json"
EDITION_PATH = WENSHU_DIR / WENSHU_LANGUP_ARGUMENTATIVE_EDITION
ARCHIVE_PATH = WENSHU_DIR / "langup-narrative.json"
LEXICON_PATH = WENSHU_DIR / "lexicon.json"
LEXICON_EDITION_PATH = WENSHU_DIR / WENSHU_ARGUMENTATIVE_LEXICON_EDITION
MANIFEST_PATH = WENSHU_DIR / "manifest.json"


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


def _edition_dir(tmp_path, name: str, mutate) -> Path:
    target = tmp_path / name
    shutil.copytree(WENSHU_DIR, target)
    document = _json(target / WENSHU_LANGUP_ARGUMENTATIVE_EDITION)
    mutate(document)
    (target / WENSHU_LANGUP_ARGUMENTATIVE_EDITION).write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )
    return target


def test_argumentative_langup_edition_matches_contract():
    source = _json(LANGUP_PATH)
    edition = _json(EDITION_PATH)
    lexicon_edition = _json(LEXICON_EDITION_PATH)
    lexicon = {
        item["next"] if "next" in item else item["w"] for item in lexicon_edition["items"]
    }
    anchors = {item["w"] for item in lexicon_edition["items"]}

    assert len(source) == 22
    assert [item["id"] for item in edition] == [item["id"] for item in source]
    assert tuple(item["id"] for item in edition) == WENSHU_LANGUP_ARGUMENTATIVE_IDS
    assert len(lexicon) == 55
    assert anchors == {item["w"] for item in _json(LEXICON_PATH)}

    for item, original in zip(edition, source):
        assert set(item) == {
            "id",
            "plain",
            "words",
            "skill",
            "cards",
            "demo",
            "why",
            "miss",
            "genre",
            "editorialRevision",
        }
        assert item["genre"] == "argumentative"
        assert item["editorialRevision"] == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
        assert len(item["words"]) == 3
        assert len(set(item["words"])) == 3
        assert all(word in lexicon for word in item["words"])
        assert all(len(word) >= 2 for word in item["words"])
        assert 120 <= len(item["demo"]) <= 240
        assert isinstance(item["cards"], list)
        assert all(isinstance(card, str) for card in item["cards"])
        for key in ("plain", "skill", "demo", "why", "miss"):
            assert item[key].strip()
        assert item["demo"] != original["demo"]
        assert item["miss"] != original["miss"]

    demos = [item["demo"] for item in edition]
    assert len(set(demos)) == 22


def test_argumentative_langup_plains_are_discussion_claims():
    edition = _json(EDITION_PATH)

    for item in edition:
        assert classify_langup_claim(item["plain"]) == WENSHU_LANGUP_CLAIM_KIND, item["id"]
        assert WENSHU_LANGUP_PLAIN_MIN <= len(item["plain"]) <= WENSHU_LANGUP_PLAIN_MAX, item["id"]
        assert item["plain"].endswith("。") and item["plain"].count("。") == 1, item["id"]


def test_historical_langup_scene_plains_are_not_classified_as_claims():
    historical = _json(LANGUP_PATH)

    assert len(historical) == 22
    for item in historical:
        assert classify_langup_claim(item["plain"]) != WENSHU_LANGUP_CLAIM_KIND, item["id"]


@pytest.mark.parametrize(
    "plain",
    (
        "现在大家都在讨论 AI 会不会取代人，心里很没底。",
        "昨天班会讨论了很久，最后也没讨论出什么结果。",
        "我们要守住人的尊严，不能让技术替我们做判断。",
        "AI 已经进入课堂，很多学校开始试点使用。",
    ),
)
def test_langup_claim_classifier_does_not_call_scenes_slogans_or_flat_sentences_claims(plain):
    assert classify_langup_claim(plain) != WENSHU_LANGUP_CLAIM_KIND


def test_argumentative_langup_words_are_used_in_demo_and_explained_in_why():
    edition = _json(EDITION_PATH)

    for item in edition:
        assert len(item["why"]) >= 60, item["id"]
        for word in item["words"]:
            assert word in item["demo"], item["id"]
            assert f"「{word}」" in item["why"], item["id"]


def test_argumentative_langup_demos_carry_argumentative_connectives():
    edition = _json(EDITION_PATH)
    connectives = (
        "因为",
        "所以",
        "但",
        "若",
        "如果",
        "当",
        "只有",
        "除非",
        "取决于",
        "反而",
        "不是",
        "而是",
        "只是",
        "不再",
        "越",
        "不看",
        "不在",
        "未必",
        "要看",
        "意味着",
        "一旦",
    )

    for item in edition:
        assert sum(marker in item["demo"] for marker in connectives) >= 2, item["id"]


def test_argumentative_langup_misses_are_short_counterexamples():
    edition = _json(EDITION_PATH)

    for item in edition:
        assert item["miss"] != item["plain"], item["id"]
        assert item["miss"].count("。") <= 2, item["id"]


def test_narrative_archive_is_preserved_but_inactive():
    archive = _json(ARCHIVE_PATH)

    assert len(archive) == 22
    assert [item["id"] for item in archive] == list(WENSHU_LANGUP_ARGUMENTATIVE_IDS)
    for item in archive:
        assert item["genre"] == "narrative"
        assert item["editorialRevision"] == "0.1.6"
        assert item["cards"] == []
        assert 120 <= len(item["demo"]) <= 180

    records = _langup_records()
    assert all(record["editorial_edition"] == WENSHU_LANGUP_ARGUMENTATIVE_EDITION for record in records)
    assert all(record["payload"]["genre"] == "argumentative" for record in records)


def test_missing_active_edition_fails_closed_without_narrative_fallback(tmp_path):
    target = tmp_path / "without-active-edition"
    shutil.copytree(
        WENSHU_DIR,
        target,
        ignore=shutil.ignore_patterns(WENSHU_LANGUP_ARGUMENTATIVE_EDITION),
    )
    assert (target / "langup-narrative.json").is_file()

    with pytest.raises(ValueError, match="missing wenshu langup edition"):
        load_wenshu(target)


def test_langup_argumentative_edition_rejects_word_contract_violations(tmp_path):
    def duplicate_words(document):
        document[0]["words"] = [document[0]["words"][0]] * 3

    def one_character_words(document):
        document[0]["words"] = ["数", "走", "停"]

    def words_absent_from_demo(document):
        document[0]["demo"] = "议" * 150

    cases = (
        ("duplicate-words", duplicate_words, "words must be unique"),
        ("one-character-words", one_character_words, "at least 2 characters"),
        ("words-absent-from-demo", words_absent_from_demo, "must appear in demo"),
    )
    for name, mutate, message in cases:
        target = _edition_dir(tmp_path, name, mutate)
        with pytest.raises(ValueError, match=message):
            load_wenshu(target)


@pytest.mark.parametrize("field", ("plain", "skill", "why", "miss"))
def test_langup_argumentative_edition_rejects_empty_text_fields(tmp_path, field):
    target = _edition_dir(
        tmp_path,
        f"empty-{field}",
        lambda document: document[0].__setitem__(field, "   "),
    )
    with pytest.raises(ValueError, match="field must not be empty"):
        load_wenshu(target)


def test_load_wenshu_overlays_argumentative_langup_and_keeps_extraction_provenance():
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
        assert editorial["revision"] == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
        assert editorial["genre"] == "argumentative"
        assert editorial["source_file"] == WENSHU_LANGUP_ARGUMENTATIVE_EDITION
        assert editorial["source_sha256"] == edition_sha
        assert editorial["source_bytes"] == EDITION_PATH.stat().st_size
        assert editorial["derived_from"]["file"] == "langup.json"
        assert editorial["derived_from"]["sha256"] == original_sha

    for record in records:
        collection = record["collection"]
        if collection == "langup":
            continue
        if collection in WENSHU_ARGUMENTATIVE_COLLECTIONS:
            assert record["revised"] is True
            editorial = record["stem"]["source"]["editorial"]
            assert editorial["collection"] == collection
            if collection == "lexicon":
                assert editorial["revision"] == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
                assert editorial["source_file"] == WENSHU_ARGUMENTATIVE_LEXICON_EDITION
            else:
                assert editorial["revision"] == WENSHU_ARGUMENTATIVE_REVISION
                assert editorial["source_file"] == WENSHU_ARGUMENTATIVE_EDITION
        else:
            assert record["revised"] is False
            assert "editorial" not in record["stem"]["source"]


def test_first_import_writes_argumentative_langup_and_rerun_is_noop():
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
    langup = [row for row in rows if row.stem["collection"] == "langup"]
    assert len(langup) == 22
    assert all(row.stem["payload"]["genre"] == "argumentative" for row in langup)
    assert all(
        row.stem["payload"]["editorialRevision"] == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
        for row in langup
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
    assert all(row.stem["payload"]["genre"] == "argumentative" for row in langup)
    assert all("editorial" in row.stem["source"] for row in langup)
    assert len(contexts) == 24 + 185


def test_reseed_preserves_user_wenshu_profile_and_personal_material():
    async def seed_user():
        async with SessionLocal() as db:
            user = User(
                authentik_uid="uid-langup-user",
                username="langup-user",
                email="langup@example.com",
                name="Langup",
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
