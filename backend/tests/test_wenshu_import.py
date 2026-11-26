import asyncio
import hashlib
import json
import shutil
from collections import Counter

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, User
from app.seeds import (
    DEFAULT_DATA_DIR,
    WENSHU_ARGUMENTATIVE_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_REVISION,
    WENSHU_ARGUMENTATIVE_REVISION,
    WENSHU_COLLECTIONS,
    import_context_supplement,
    import_wenshu,
    import_wenshu_records_with_stats,
    load_wenshu,
    parse_gushiwen,
    run_import,
)
from tests.conftest import auth_headers

WENSHU_DIR = DEFAULT_DATA_DIR / "chinese" / "wenshu"
WECHAT_PATH = DEFAULT_DATA_DIR / "chinese" / "dictation-wechat.json"
ARGUMENTATIVE_COUNTS = {"passages": 32, "frames": 25, "lexicon": 55}
EXPECTED_COUNTS = {
    "materials": 130,
    "passages": 32,
    "questions": 31,
    "frames": 25,
    "mothers": 6,
    "units": 28,
    "lexicon": 55,
    "lexcats": 7,
    "langup": 22,
    "daily": 63,
    "essays": 23,
    "cognition": 1,
    "material": 1,
}


def _run(coro):
    return asyncio.run(coro)


def _records():
    return load_wenshu(WENSHU_DIR)


def test_load_wenshu_counts_source_meta_and_original_order():
    records = _records()
    assert len(records) == 424
    counts = Counter(record["collection"] for record in records)
    assert dict(counts) == EXPECTED_COUNTS
    assert all(record["source_key"].startswith(f"wenshu:{record['collection']}:") for record in records)
    assert all(record["stem"]["source"]["seed_meta"]["db"] == "v4" for record in records)
    assert all(record["stem"]["source"]["source_sha256"] for record in records)

    material_ids = [record["payload"]["id"] for record in records if record["collection"] == "materials"]
    assert material_ids[:3] == ["m01", "m02", "m03"]
    essay_ids = [record["payload"]["id"] for record in records if record["collection"] == "essays"]
    assert essay_ids[:3] == ["fw01", "fw02", "fw03"]

    question = next(record for record in records if record["source_key"] == "wenshu:questions:q2024n1")
    assert question["kind"] == "writing_prompt"
    assert question["stem"]["material"] == question["payload"]["material"]
    assert question["stem"]["requirements"] == [question["payload"]["tips"]]
    assert question["stem"]["angle_hints"] == question["payload"]["angles"]
    assert question["stem"]["title"]


def test_import_wenshu_counts_ids_and_second_run_is_noop():
    records = _records()

    async def run():
        async with SessionLocal() as db:
            first = await import_wenshu(db, WENSHU_DIR)
            second = await import_wenshu(db, WENSHU_DIR)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.subject == "chinese").order_by(ContentItem.id))
            ).scalars().all()
        return first, second, rows

    first, second, rows = _run(run())
    assert first == 424
    assert second == 0
    assert len(rows) == 424
    assert Counter(row.kind for row in rows) == {"writing_prompt": 31, "material": 130, "writing_reference": 263}
    assert all(row.source_type == "bank" and row.verification_status == "pending" for row in rows)
    assert len({row.source_key for row in rows}) == 424
    assert [row.id for row in rows] == sorted(row.id for row in rows)

    for collection in WENSHU_COLLECTIONS:
        expected = [record["source_key"] for record in records if record["collection"] == collection]
        actual = [row.source_key for row in rows if (row.stem or {}).get("collection") == collection]
        assert actual == expected


def test_wenshu_questions_feed_existing_composition_topics_api(client):
    async def seed():
        async with SessionLocal() as db:
            return await import_wenshu(db, WENSHU_DIR)

    assert _run(seed()) == 424
    response = client.get("/api/v1/chinese/composition/topics?limit=50", headers=auth_headers())
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 31
    assert all(item["material"] and item["requirements"] and item["angleHints"] for item in items)
    assert any("我们的问题是否会越来越少" in item["material"] for item in items)


def test_wenshu_skips_legacy_duplicates_without_overwriting_them():
    async def run():
        records = _records()
        question = next(record for record in records if record["source_key"] == "wenshu:questions:q2024n1")
        material = next(record for record in records if record["source_key"] == "wenshu:materials:m01")
        async with SessionLocal() as db:
            legacy_question = ContentItem(
                subject="chinese",
                kind="writing_prompt",
                stem={
                    key: question["stem"][key]
                    for key in ("title", "material", "requirements", "angle_hints")
                },
                answer={"text": "user-data"},
                source_type="bank",
                verification_status="verified",
            )
            legacy_material = ContentItem(
                subject="chinese",
                kind="material",
                stem={"title": material["payload"]["title"], "text": material["payload"]["text"]},
                source_type="bank",
                verification_status="verified",
            )
            db.add_all([legacy_question, legacy_material])
            await db.commit()
            legacy_ids = (legacy_question.id, legacy_material.id)
            created = await import_wenshu(db, WENSHU_DIR)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.subject == "chinese"))
            ).scalars().all()
            legacy_question = await db.get(ContentItem, legacy_ids[0])
            legacy_material = await db.get(ContentItem, legacy_ids[1])
        return created, rows, legacy_question, legacy_material

    created, rows, legacy_question, legacy_material = _run(run())
    assert created == 422
    assert len(rows) == 424
    assert legacy_question.source_key is None
    assert legacy_question.verification_status == "verified"
    assert legacy_question.answer == {"text": "user-data"}
    assert legacy_material.source_key is None
    assert legacy_material.verification_status == "verified"


def test_wenshu_keeps_shared_material_question_with_different_angles():
    async def run():
        records = _records()
        question = next(record for record in records if record["source_key"] == "wenshu:questions:q2024n1")
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject="chinese",
                    kind="writing_prompt",
                    stem={
                        "title": question["stem"]["title"],
                        "material": question["stem"]["material"],
                        "requirements": question["stem"]["requirements"],
                        "angle_hints": [*question["stem"]["angle_hints"], "额外的不同角度"],
                    },
                    source_type="bank",
                    verification_status="verified",
                )
            )
            await db.commit()
            created = await import_wenshu(db, WENSHU_DIR)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.subject == "chinese"))
            ).scalars().all()
        return created, rows

    created, rows = _run(run())
    assert created == 424
    assert len(rows) == 425
    assert any(row.source_key == "wenshu:questions:q2024n1" for row in rows)


def test_context_supplement_validates_answers_and_preserves_source_refs(tmp_path):
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    piece = next(candidate for candidate in pieces if candidate.title == "劝学")
    answer = "学不可以已"
    prompt = f"{piece.title}中，「________」一句开宗明义。"
    payload = [
        {
            "id": "wx1",
            "piece": piece.title,
            "prompt": prompt,
            "answer": answer,
            "difficulty": 1,
            "source_ref": "https://mp.weixin.qq.com/s/example",
            "source_locs": {"article": 1, "paragraph": 2},
        },
        {
            "id": "wx2",
            "piece": piece.title,
            "prompt": prompt,
            "answer": "原文中不存在的句子",
            "difficulty": 1,
            "source_ref": "https://mp.weixin.qq.com/s/example",
            "source_locs": [],
        },
        {
            "id": "wx3",
            "piece": piece.title,
            "prompt": prompt,
            "answer": answer,
            "difficulty": 1,
            "needs_review": True,
            "source_ref": "https://mp.weixin.qq.com/s/example",
            "source_locs": [],
        },
    ]
    path = tmp_path / "dictation-wechat.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    async def run():
        async with SessionLocal() as db:
            stats = await import_context_supplement(db, path, pieces)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return stats, rows

    stats, rows = _run(run())
    assert stats == {"total": 3, "created": 1, "skipped": 0, "needs_review": 1, "invalid": 1}
    assert len(rows) == 1
    row = rows[0]
    assert row.answer["text"] == answer
    assert row.stem["source_ref"] == "https://mp.weixin.qq.com/s/example"
    assert row.stem["source_locs"] == {"article": 1, "paragraph": 2}
    assert row.source_key == "wenshu:dictation-wechat:wx1"


def test_context_supplement_real_wechat_counts_source_fields_and_order():
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    raw = json.loads(WECHAT_PATH.read_text(encoding="utf-8"))

    async def run():
        async with SessionLocal() as db:
            first = await import_context_supplement(db, WECHAT_PATH, pieces)
            second = await import_context_supplement(db, WECHAT_PATH, pieces)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context").order_by(ContentItem.id))
            ).scalars().all()
        return first, second, rows

    first, second, rows = _run(run())
    assert first == {"total": 185, "created": 185, "skipped": 0, "needs_review": 0, "invalid": 0}
    assert second["created"] == 0
    assert second["skipped"] == 185
    assert len(rows) == 185
    assert [row.source_key for row in rows] == [f"wenshu:dictation-wechat:{item['id']}" for item in raw]
    assert all(row.stem["source_ref"].startswith("https://mp.weixin.qq.com/") for row in rows)
    assert all(row.stem["source_locs"] for row in rows)
    assert all(row.stem["source_locator"] for row in rows)
    assert all("________" in row.stem["hint"] for row in rows)
    assert all(row.answer["text"] for row in rows)
    assert all(row.source_type == "bank" and row.verification_status == "pending" for row in rows)
    assert all(row.stem["title"] for row in rows)


def test_context_supplement_does_not_overwrite_legacy_context():
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    raw = json.loads(WECHAT_PATH.read_text(encoding="utf-8"))[0]

    async def run():
        async with SessionLocal() as db:
            legacy = ContentItem(
                subject="chinese",
                kind="context",
                stem={"title": raw["piece"], "hint": raw["prompt"], "source": "legacy-source"},
                answer={"text": raw["answer"], "common_errors": []},
                source_type="bank",
                verification_status="verified",
            )
            db.add(legacy)
            await db.commit()
            legacy_id = legacy.id
            stats = await import_context_supplement(db, WECHAT_PATH, pieces)
            legacy = await db.get(ContentItem, legacy_id)
            total = len(
                (await db.execute(select(ContentItem).where(ContentItem.kind == "context"))).scalars().all()
            )
        return stats, legacy, total

    stats, legacy, total = _run(run())
    assert stats["created"] == 184
    assert stats["skipped"] == 1
    assert total == 185
    assert legacy.source_key is None
    assert legacy.verification_status == "verified"
    assert legacy.stem["source"] == "legacy-source"


def test_context_supplement_does_not_merge_same_prompt_across_pieces():
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    raw = json.loads(WECHAT_PATH.read_text(encoding="utf-8"))[0]

    async def run():
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject="chinese",
                    kind="context",
                    stem={"title": "另一个篇目", "hint": raw["prompt"], "source": "另一个篇目"},
                    answer={"text": raw["answer"], "common_errors": []},
                    source_type="bank",
                    verification_status="verified",
                )
            )
            await db.commit()
            stats = await import_context_supplement(db, WECHAT_PATH, pieces)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return stats, rows

    stats, rows = _run(run())
    assert stats["created"] == 185
    assert stats["skipped"] == 0
    assert len(rows) == 186


def test_context_supplement_exact_duplicate_within_file_is_skipped(tmp_path):
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")
    raw = json.loads(WECHAT_PATH.read_text(encoding="utf-8"))[0]
    duplicate = dict(raw)
    duplicate["id"] = "wx-duplicate"
    path = tmp_path / "dictation-wechat.json"
    path.write_text(json.dumps([raw, duplicate], ensure_ascii=False), encoding="utf-8")

    async def run():
        async with SessionLocal() as db:
            stats = await import_context_supplement(db, path, pieces)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return stats, rows

    stats, rows = _run(run())
    assert stats == {"total": 2, "created": 1, "skipped": 1, "needs_review": 0, "invalid": 0}
    assert len(rows) == 1


def test_pending_wechat_context_is_served_by_dictation_queue(client):
    pieces = parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")

    async def seed():
        async with SessionLocal() as db:
            stats = await import_context_supplement(db, WECHAT_PATH, pieces)
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return stats, rows

    stats, rows = _run(seed())
    assert stats["created"] == 185
    assert all(row.verification_status == "pending" for row in rows)
    response = client.get(
        "/api/v1/chinese/dictation/queue?kind=context&difficulty=3", headers=auth_headers()
    )
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["answer"]
    assert items[0]["source"]
    assert "________" in items[0]["hint"]


def test_run_import_preflight_424_wenshu_185_wechat_and_rerun_is_noop():
    async def run():
        first = await run_import(DEFAULT_DATA_DIR, {"chinese"})
        second = await run_import(DEFAULT_DATA_DIR, {"chinese"})
        async with SessionLocal() as db:
            wenshu = (
                await db.execute(
                    select(ContentItem).where(
                        ContentItem.source_key.like("wenshu:%"), ContentItem.kind != "context"
                    )
                )
            ).scalars().all()
            wechat = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key.like("wenshu:dictation-wechat:%"))
                )
            ).scalars().all()
            contexts = (
                await db.execute(select(ContentItem).where(ContentItem.kind == "context"))
            ).scalars().all()
        return first, second, wenshu, wechat, contexts

    first, second, wenshu, wechat, contexts = _run(run())
    assert first["chinese_wenshu_total"] == 424
    assert first["chinese_wenshu_created"] == 424
    assert first["chinese_context_supplement_total"] == 185
    assert first["chinese_context_supplement_created"] == 185
    assert first["chinese_context_supplement_invalid"] == 0
    assert first["chinese_context_supplement_needs_review"] == 0
    assert second["chinese_wenshu_created"] == 0
    assert second["chinese_context_supplement_created"] == 0
    assert second["chinese_context_supplement_skipped"] == 185
    assert len(wenshu) == 424
    assert len(wechat) == 185
    assert len(contexts) == 24 + 185


def _argumentative_document() -> dict:
    source = {
        collection: json.loads((WENSHU_DIR / f"{collection}.json").read_text(encoding="utf-8"))
        for collection in ARGUMENTATIVE_COUNTS
    }
    return {
        "revision": WENSHU_ARGUMENTATIVE_REVISION,
        "passages": [{**item, "text": item["text"] + "〔修订〕"} for item in source["passages"]],
        "frames": [{**item, "example": item["example"] + "〔修订〕"} for item in source["frames"]],
        "lexicon": [{**item, "gloss": item["gloss"] + "〔修订〕"} for item in source["lexicon"]],
    }


def _without_overlay(tmp_path, name: str = "without-overlay"):
    target = tmp_path / name
    shutil.copytree(
        WENSHU_DIR,
        target,
        ignore=shutil.ignore_patterns(WENSHU_ARGUMENTATIVE_EDITION),
    )
    return target


def _overlay_dir(tmp_path, name: str = "wenshu", document: dict | None = None):
    target = _without_overlay(tmp_path, name)
    payload = document or _argumentative_document()
    (target / WENSHU_ARGUMENTATIVE_EDITION).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return target


def test_argumentative_overlay_is_optional_and_leaves_original_payloads(tmp_path):
    records = load_wenshu(_without_overlay(tmp_path))
    original = {
        collection: {
            str(item["id"]) if "id" in item else item["w"]: item
            for item in json.loads((WENSHU_DIR / f"{collection}.json").read_text(encoding="utf-8"))
        }
        for collection in ("passages", "frames")
    }
    assert sum(1 for record in records if record["revised"]) == 22 + 55
    for collection in ("passages", "frames"):
        rows = [record for record in records if record["collection"] == collection]
        assert len(rows) == ARGUMENTATIVE_COUNTS[collection]
        for record in rows:
            identity = str(record["payload"].get("id") or record["payload"].get("w"))
            assert record["payload"] == original[collection][identity]
            assert record["revised"] is False
            assert "editorial" not in record["stem"]["source"]
    lexicon_rows = [record for record in records if record["collection"] == "lexicon"]
    assert len(lexicon_rows) == ARGUMENTATIVE_COUNTS["lexicon"]
    for record in lexicon_rows:
        assert record["revised"] is True
        assert record["editorial_revision"] == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
        assert record["stem"]["source"]["editorial"]["source_file"] == WENSHU_ARGUMENTATIVE_LEXICON_EDITION


def test_argumentative_overlay_covers_112_ids_and_keeps_source_keys_and_order(tmp_path):
    original_records = load_wenshu(_without_overlay(tmp_path))
    original_by_key = {record["source_key"]: record for record in original_records}
    records = load_wenshu(_overlay_dir(tmp_path))
    layers = {
        "passages": (WENSHU_ARGUMENTATIVE_EDITION, WENSHU_ARGUMENTATIVE_REVISION),
        "frames": (WENSHU_ARGUMENTATIVE_EDITION, WENSHU_ARGUMENTATIVE_REVISION),
        "lexicon": (WENSHU_ARGUMENTATIVE_LEXICON_EDITION, WENSHU_ARGUMENTATIVE_LEXICON_REVISION),
    }
    lexicon_original = {
        item["w"]: item
        for item in json.loads((WENSHU_DIR / "lexicon.json").read_text(encoding="utf-8"))
    }
    lexicon_anchor = {
        (item["next"] if "next" in item else item["w"]): item["w"]
        for item in json.loads((WENSHU_DIR / WENSHU_ARGUMENTATIVE_LEXICON_EDITION).read_text(encoding="utf-8"))[
            "items"
        ]
    }

    assert len(records) == 424
    assert [record["source_key"] for record in records] == [
        record["source_key"] for record in original_records
    ]
    revised = [
        record
        for record in records
        if record["revised"] and record["collection"] in ARGUMENTATIVE_COUNTS
    ]
    assert Counter(record["collection"] for record in revised) == ARGUMENTATIVE_COUNTS

    overlay_dir = tmp_path / "wenshu"
    overlay_sha = {
        name: hashlib.sha256((overlay_dir / name).read_bytes()).hexdigest()
        for name in (WENSHU_ARGUMENTATIVE_EDITION, WENSHU_ARGUMENTATIVE_LEXICON_EDITION)
    }
    for record in revised:
        edition, revision = layers[record["collection"]]
        assert record["editorial_revision"] == revision
        original = original_by_key[record["source_key"]]
        assert record["source_key"] == original["source_key"]
        if record["collection"] == "lexicon":
            anchor = lexicon_anchor[record["payload"]["w"]]
            assert anchor in lexicon_original
            assert record["payload"] != lexicon_original[anchor]
        else:
            assert record["payload"] != original["payload"]
        authority = record["stem"]["source"]["editorial"]
        assert authority["revision"] == revision
        assert authority["collection"] == record["collection"]
        assert authority["source_file"] == edition
        assert authority["source_sha256"] == overlay_sha[edition]
        assert authority["derived_from"]["file"] == f"{record['collection']}.json"
        assert authority["derived_from"]["sha256"] == hashlib.sha256(
            (overlay_dir / f"{record['collection']}.json").read_bytes()
        ).hexdigest()

    for record in records:
        if record["collection"] not in ARGUMENTATIVE_COUNTS and record["collection"] != "langup":
            assert "editorial" not in record["stem"]["source"]


def test_argumentative_overlay_rejects_wrong_revision_missing_ids_and_incompatible_fields(tmp_path):
    base = _argumentative_document()
    wrong_revision = json.loads(json.dumps(base))
    wrong_revision["revision"] = "other-revision"
    missing_id = json.loads(json.dumps(base))
    missing_id["passages"] = missing_id["passages"][:-1]
    extra_id = json.loads(json.dumps(base))
    extra_id["passages"] = [*extra_id["passages"], {**extra_id["passages"][0], "id": "p99"}]
    incompatible = json.loads(json.dumps(base))
    incompatible["frames"][0].pop("template")
    unknown_field = json.loads(json.dumps(base))
    unknown_field["lexicon"][0]["extra"] = "unexpected"

    for index, document in enumerate(
        (wrong_revision, missing_id, extra_id, incompatible, unknown_field)
    ):
        with pytest.raises(ValueError):
            load_wenshu(_overlay_dir(tmp_path, name=f"case-{index}", document=document))


def test_argumentative_import_updates_only_controlled_stems_and_is_idempotent(tmp_path):
    baseline_dir = _without_overlay(tmp_path, "baseline")
    overlay_dir = _overlay_dir(tmp_path)

    async def run():
        async with SessionLocal() as db:
            await import_wenshu(db, baseline_dir)
            user = User(
                authentik_uid="uid-overlay-user",
                username="overlay-user",
                email="overlay@example.com",
                name="Overlay",
            )
            db.add(user)
            await db.flush()
            passage = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:passages:p01")
                )
            ).scalar_one()
            passage.answer = {"text": "keep-me"}
            passage.difficulty = 3
            passage.verification_status = "verified"
            passage.created_by = user.id
            await db.commit()
            passage_id = passage.id
            created_by = passage.created_by
            before_version = passage.version
            before_stem = dict(passage.stem)
            material = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:materials:m01")
                )
            ).scalar_one()
            material_stem = dict(material.stem)

            first = await import_wenshu_records_with_stats(db, load_wenshu(overlay_dir))
            second = await import_wenshu_records_with_stats(db, load_wenshu(overlay_dir))
            db.expire_all()
            row = await db.get(ContentItem, passage_id)
            material = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:materials:m01")
                )
            ).scalar_one()
            rows = (
                await db.execute(select(ContentItem).where(ContentItem.subject == "chinese"))
            ).scalars().all()
        return (
            first,
            second,
            row,
            material,
            rows,
            passage_id,
            created_by,
            before_version,
            before_stem,
            material_stem,
        )

    (
        first,
        second,
        row,
        material,
        rows,
        passage_id,
        created_by,
        before_version,
        before_stem,
        material_stem,
    ) = _run(run())
    assert first == {"total": 424, "created": 0, "updated": 57, "skipped": 367}
    assert second == {"total": 424, "created": 0, "updated": 0, "skipped": 424}
    assert len(rows) == 424

    assert row.id == passage_id
    assert row.answer == {"text": "keep-me"}
    assert row.difficulty == 3
    assert row.verification_status == "verified"
    assert row.created_by == created_by
    assert row.source_type == "bank"
    assert row.source_key == "wenshu:passages:p01"
    assert row.version == before_version + 1
    assert row.stem["payload"]["text"] != before_stem["payload"]["text"]
    assert row.stem["payload"]["id"] == "p01"
    assert row.stem["source"]["editorial"]["revision"] == WENSHU_ARGUMENTATIVE_REVISION
    assert material.stem == material_stem
    assert sum(
        1
        for item in rows
        if (item.stem or {}).get("source", {}).get("editorial", {}).get("revision")
        == WENSHU_ARGUMENTATIVE_REVISION
    ) == 57


def test_generic_revised_flag_cannot_overwrite_uncontrolled_stem():
    async def run():
        records = load_wenshu(WENSHU_DIR)
        material = next(
            record for record in records if record["source_key"] == "wenshu:materials:m01"
        )
        tampered = {
            **material,
            "revised": True,
            "stem": {
                **material["stem"],
                "payload": {**material["payload"], "text": "uncontrolled-overwrite"},
            },
        }
        async with SessionLocal() as db:
            await import_wenshu_records_with_stats(db, [material])
            stats = await import_wenshu_records_with_stats(db, [tampered])
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "wenshu:materials:m01")
                )
            ).scalar_one()
        return stats, row, material

    stats, row, material = _run(run())
    assert stats == {"total": 1, "created": 0, "updated": 0, "skipped": 1}
    assert row.stem == material["stem"]


def test_argumentative_dry_run_reports_planned_updates_without_persisting(tmp_path):
    baseline_dir = _without_overlay(tmp_path, "baseline")
    data_dir = tmp_path / "seeds"
    shutil.copytree(DEFAULT_DATA_DIR, data_dir)
    overlay_dir = data_dir / "chinese" / "wenshu"
    (overlay_dir / WENSHU_ARGUMENTATIVE_EDITION).write_text(
        json.dumps(_argumentative_document(), ensure_ascii=False), encoding="utf-8"
    )

    async def stems():
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(ContentItem.source_key, ContentItem.stem).where(
                        ContentItem.source_key.like("wenshu:%"),
                        ContentItem.kind != "context",
                    )
                )
            ).all()
        return {source_key: stem for source_key, stem in rows}

    async def seed():
        async with SessionLocal() as db:
            await import_wenshu(db, baseline_dir)

    _run(seed())
    before = _run(stems())

    dry = _run(run_import(data_dir, {"chinese"}, dry_run=True))
    assert dry["chinese_wenshu_total"] == 424
    assert dry["chinese_wenshu_created"] == 0
    assert dry["chinese_wenshu_updated"] == 57
    assert _run(stems()) == before

    first = _run(run_import(data_dir, {"chinese"}))
    assert first["chinese_wenshu_updated"] == 57
    second = _run(run_import(data_dir, {"chinese"}))
    assert second["chinese_wenshu_created"] == 0
    assert second["chinese_wenshu_updated"] == 0
    assert second["chinese_wenshu_skipped"] == 424


def test_repository_argumentative_overlay_covers_exactly_112_records():
    overlay_path = WENSHU_DIR / WENSHU_ARGUMENTATIVE_EDITION
    overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
    assert overlay["revision"] == WENSHU_ARGUMENTATIVE_REVISION
    lexicon_overlay = json.loads(
        (WENSHU_DIR / WENSHU_ARGUMENTATIVE_LEXICON_EDITION).read_text(encoding="utf-8")
    )
    assert lexicon_overlay["revision"] == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
    records = load_wenshu(WENSHU_DIR)
    revised = [
        record
        for record in records
        if record["collection"] in ARGUMENTATIVE_COUNTS and record["revised"]
    ]
    assert Counter(record["collection"] for record in revised) == ARGUMENTATIVE_COUNTS
    assert Counter(record["editorial_edition"] for record in revised) == {
        WENSHU_ARGUMENTATIVE_EDITION: 57,
        WENSHU_ARGUMENTATIVE_LEXICON_EDITION: 55,
    }
    assert len(revised) == 112
    revisions = {record["editorial_revision"] for record in revised}
    assert revisions == {WENSHU_ARGUMENTATIVE_REVISION, WENSHU_ARGUMENTATIVE_LEXICON_REVISION}
    assert all(
        record["stem"]["source"]["editorial"]["revision"] == record["editorial_revision"]
        for record in revised
    )


def test_argumentative_overlay_rejects_incompatible_field_value_types(tmp_path):
    base = _argumentative_document()

    string_to_list = json.loads(json.dumps(base))
    string_to_list["passages"][0]["text"] = ["不是字符串"]
    list_to_string = json.loads(json.dumps(base))
    list_to_string["passages"][0]["themes"] = "苦难、创造"
    non_string_list = json.loads(json.dumps(base))
    non_string_list["passages"][0]["skill"] = [1, 2]
    frame_to_list = json.loads(json.dumps(base))
    frame_to_list["frames"][0]["template"] = ["不是字符串"]
    lexicon_to_list = json.loads(json.dumps(base))
    lexicon_to_list["lexicon"][0]["note"] = ["不是字符串"]

    for index, document in enumerate(
        (
            string_to_list,
            list_to_string,
            non_string_list,
            frame_to_list,
            lexicon_to_list,
        )
    ):
        with pytest.raises(ValueError):
            load_wenshu(_overlay_dir(tmp_path, name=f"type-case-{index}", document=document))
