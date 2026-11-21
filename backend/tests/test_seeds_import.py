import asyncio
from pathlib import Path

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, KnowledgePoint, Word
from app.seeds import (
    DEFAULT_DATA_DIR,
    import_chinese,
    import_composition_topics,
    import_dictation_context,
    import_english,
    import_math,
    import_writing_tasks,
    parse_composition_topics,
    parse_dictation_context,
    parse_gushiwen,
    parse_outline,
    parse_vocab,
    parse_writing_tasks,
)
from tests.conftest import auth_headers


def _pieces():
    return parse_gushiwen(DEFAULT_DATA_DIR / "chinese" / "gushiwen.md")


def _modules():
    return parse_outline(DEFAULT_DATA_DIR / "math" / "knowledge-outline.md")


def _entries():
    return parse_vocab(DEFAULT_DATA_DIR / "english" / "vocab-3500.txt")


def _run(coro):
    return asyncio.run(coro)


def test_gushiwen_parse_counts_and_meta():
    pieces = _pieces()
    assert len(pieces) == 72
    assert all(p.text.strip() for p in pieces)
    assert all(p.author for p in pieces)
    assert all(p.module for p in pieces)
    titles = [p.title for p in pieces]
    assert len(titles) == len(set(titles))
    chibi = next(p for p in pieces if "赤壁赋" in p.title)
    assert "共适" in chibi.text and "共食" not in chibi.text


def test_context_dictation_bank_uses_gaokao_scenarios(client):
    questions = parse_dictation_context(
        DEFAULT_DATA_DIR / "chinese" / "dictation-context.json",
        _pieces(),
    )
    assert len(questions) == 24
    assert all("________" in question.prompt for question in questions)
    assert all(question.prompt != question.answer for question in questions)

    async def seed():
        async with SessionLocal() as db:
            return await import_dictation_context(db, questions)

    assert _run(seed()) == 24
    assert _run(seed()) == 0

    response = client.get("/api/v1/chinese/dictation/queue?kind=context", headers=auth_headers())
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 20
    assert all("________" in item["hint"] for item in items)
    assert all(item["source"] and item["answer"] for item in items)
    assert all(len(item["answer"]) < 80 for item in items)
    assert any(item["source"] == "《论语》十二章孔子及其弟子" for item in items)


def test_outline_parse_structure():
    modules = _modules()
    assert len(modules) == 5
    assert sum(len(m.chapters) for m in modules) == 18
    assert sum(len(c.points) for m in modules for c in m.chapters) == 109
    first = modules[0].chapters[0].points[0]
    assert first.section == "1.1"
    assert first.name == "集合的概念"
    assert first.description.startswith("理解集合与元素")
    for module in modules:
        for chapter in module.chapters:
            assert all(p.section and p.name for p in chapter.points)


def test_vocab_parse_entries():
    entries = _entries()
    assert len(entries) == 3874
    words = [e.word for e in entries]
    assert len(words) == len(set(words))
    bacterium = next(e for e in entries if e.word == "bacterium")
    assert bacterium.pos == "n."
    assert bacterium.meaning == "细菌"
    phrase = next(e for e in entries if e.word == "a can opener")
    assert phrase.pos is None
    assert phrase.meaning == "开罐器"


def test_import_chinese_serves_dictation_queue(client):
    async def seed():
        async with SessionLocal() as db:
            return await import_chinese(db, _pieces())

    assert _run(seed()) == 72
    async def reseed():
        async with SessionLocal() as db:
            return await import_chinese(db, _pieces())

    assert _run(reseed()) == 0

    response = client.get("/api/v1/chinese/dictation/queue", headers=auth_headers())
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 20
    assert all(item["source"] and item["answer"] for item in items)

    async def fetch_chibi():
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(ContentItem).where(
                        ContentItem.subject == "chinese", ContentItem.kind == "dictation"
                    )
                )
            ).scalars().all()
        chibi = next(r for r in rows if "赤壁赋" in (r.stem or {}).get("title", ""))
        return chibi

    chibi = _run(fetch_chibi())
    assert chibi.source_type == "bank"
    assert chibi.verification_status == "verified"
    assert "共适" in chibi.answer["text"]


def test_import_math_builds_knowledge_tree():
    async def seed_and_check():
        async with SessionLocal() as db:
            created = await import_math(db, _modules())
            again = await import_math(db, _modules())
            rows = (
                await db.execute(select(KnowledgePoint).where(KnowledgePoint.subject == "math"))
            ).scalars().all()
        return created, again, rows

    created, again, rows = _run(seed_and_check())
    assert created == 5 + 18 + 109
    assert again == 0
    assert len(rows) == 132

    by_code = {row.code: row for row in rows}
    modules = [row for row in rows if row.parent_id is None and row.code.startswith("math-bk")]
    assert len(modules) == 5
    chapters = [row for row in rows if row.code.count("-") == 2]
    assert len(chapters) == 18
    points = [row for row in rows if row.code.count("-") >= 3]
    assert len(points) == 109
    assert all(p.description for p in points)
    assert all(by_code[c.code.rsplit("-", 1)[0]] for c in chapters)
    first = by_code["math-bk1-1-1.1-01"]
    assert first.name == "集合的概念"
    assert first.parent_id == by_code["math-bk1-1"].id
    assert by_code["math-bk1-1"].parent_id == by_code["math-bk1"].id


def test_composition_topics_and_writing_tasks_parse_and_import(client):
    topics = parse_composition_topics(DEFAULT_DATA_DIR / "chinese" / "composition-topics.md")
    assert len(topics) == 12
    assert all(t["material"] and t["requirements"] and t["angle_hints"] for t in topics)
    titles = [t["title"] for t in topics]
    assert len(titles) == len(set(titles))

    tasks = parse_writing_tasks(DEFAULT_DATA_DIR / "english" / "writing-tasks.md")
    assert len(tasks) == 6
    assert {t["type"] for t in tasks} == {"continuation", "application"}
    assert all((t["material"] or t["introZh"]) and t["framework"] for t in tasks)
    assert all(t["material"] for t in tasks if t["type"] == "continuation")
    assert all(s["label"] and s["answer"] for t in tasks for s in t["framework"])

    async def seed_all():
        async with SessionLocal() as db:
            topics_first = await import_composition_topics(db, topics)
            topics_again = await import_composition_topics(db, topics)
            tasks_first = await import_writing_tasks(db, tasks)
            tasks_again = await import_writing_tasks(db, tasks)
            topic_rows = list(
                (
                    await db.execute(
                        select(ContentItem).where(
                            ContentItem.subject == "chinese",
                            ContentItem.kind == "writing_prompt",
                        )
                    )
                ).scalars().all()
            )
            task_rows = list(
                (
                    await db.execute(
                        select(ContentItem).where(
                            ContentItem.subject == "english",
                            ContentItem.kind == "writing_prompt",
                        )
                    )
                ).scalars().all()
            )
        return (
            topics_first,
            topics_again,
            tasks_first,
            tasks_again,
            topic_rows,
            task_rows,
        )

    t_first, t_again, k_first, k_again, topic_rows, task_rows = _run(seed_all())
    assert t_first == 12 and t_again == 0
    assert k_first == 6 and k_again == 0
    assert all(r.source_type == "bank" and r.verification_status == "verified" for r in topic_rows)
    assert all((r.stem or {}).get("framework") for r in task_rows)

    listed = client.get("/api/v1/chinese/composition/topics", headers=auth_headers())
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 12
    assert all(item["material"] and item["requirements"] and item["angleHints"] for item in items)


def test_import_english_repairs_blank_levels_and_serves_varied_first_batch(client):
    entries = _entries()

    async def seed_all():
        async with SessionLocal() as db:
            db.add_all([
                Word(headword="achieve", definitions=[{"meaning": "达到"}]),
                Word(headword="volunteer", level="  "),
                Word(headword="benefit", level="cet4"),
                Word(headword="non-seed-word"),
            ])
            await db.commit()
            first = await import_english(db, [*entries, entries[0]])
            second = await import_english(db, entries)
            words = {word.headword: word for word in await db.scalars(select(Word))}
        return first, second, words

    first, second, words = _run(seed_all())
    assert first == len(entries) - 3
    assert second == 0
    assert len(words) == len(entries) + 1
    assert words["achieve"].level == words["volunteer"].level == "gaokao-3500"
    assert words["achieve"].definitions == [{"meaning": "达到"}]
    assert words["benefit"].level == "cet4"
    assert words["non-seed-word"].level is None

    response = client.get("/api/v1/english/words/queue", headers=auth_headers())
    assert response.status_code == 200
    queue = response.json()
    assert len(queue) == 20
    assert all(item["word"] and item["meaning"] for item in queue)
    assert all(item["isNew"] for item in queue)
    assert len({item["word"][0] for item in queue}) > 5
    original_batch = {entry.word for entry in entries[:20]}
    assert any(item["word"] not in original_batch for item in queue)
    assert all(words[item["word"]].level == "gaokao-3500" for item in queue)

    again = client.get("/api/v1/english/words/queue", headers=auth_headers())
    assert again.json() == queue
