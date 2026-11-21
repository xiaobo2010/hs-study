from __future__ import annotations

import argparse
import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.models import ContentItem, KnowledgePoint, Word
from app.schemas.english import DEFAULT_WORD_BOOK
from app.services.math_daily import DAILY_QUESTION_FORMAT

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1].parent / "data" / "seeds"

_PIECE_HEADER_RE = re.compile(r"^## (.+?)（([^·）]+)·([^）]*)）\s*$")
_POS_RE = re.compile(r"^(?:\([^)]*\)\s*)?([a-z]{1,4}\.)\s+(.+)$")


@dataclass
class ClassicPiece:
    title: str
    author: str
    dynasty: str
    genre: str = ""
    module: str = ""
    note: str = ""
    text: str = ""


@dataclass
class ContextDictationQuestion:
    id: str
    piece: str
    prompt: str
    answer: str
    common_errors: list[str]
    difficulty: int
    source: str
    module: str


@dataclass
class OutlinePoint:
    section: str
    name: str
    description: str


@dataclass
class OutlineChapter:
    name: str
    points: list[OutlinePoint] = field(default_factory=list)


@dataclass
class OutlineModule:
    name: str
    chapters: list[OutlineChapter] = field(default_factory=list)


@dataclass
class VocabEntry:
    word: str
    pos: str | None
    meaning: str


def _table_row(line: str) -> dict[str, str] | None:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    if len(cells) != 6 or not cells[0].isdigit():
        return None
    return {"title": cells[1], "author": cells[2], "genre": cells[3], "module": cells[4], "note": cells[5]}


def _field_lines(path: Path, keys: tuple[str, ...]) -> list[dict[str, list[str]]]:
    sections: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current = {"title": [line[3:].strip()], **{key: [] for key in keys}}
            sections.append(current)
            continue
        if current is None or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        if key in current:
            if value.strip():
                current[key].append(value.strip())
    return sections


def parse_gushiwen(path: Path) -> list[ClassicPiece]:
    catalog: dict[str, dict[str, str]] = {}
    pieces: list[ClassicPiece] = []
    current: ClassicPiece | None = None
    body: list[str] = []

    def _close() -> None:
        if current is not None:
            current.text = "\n".join(body).strip()

    for line in path.read_text(encoding="utf-8").splitlines():
        header = _PIECE_HEADER_RE.match(line)
        if header:
            _close()
            title, author, dynasty = header.group(1).strip(), header.group(2).strip(), header.group(3).strip()
            current = ClassicPiece(title=title, author=author, dynasty=dynasty or "不详")
            body = []
            meta = catalog.get(title) or catalog.get(title.strip("《》"))
            if meta is None:
                for catalog_title, candidate in catalog.items():
                    if title.strip("《》") in catalog_title or catalog_title.strip("《》") in title:
                        meta = candidate
                        break
            if meta is not None:
                current.genre = meta["genre"]
                current.module = meta["module"]
                current.note = meta["note"]
            pieces.append(current)
            continue
        if current is None:
            row = _table_row(line)
            if row is not None:
                catalog[row["title"]] = row
            continue
        body.append(line)
    _close()
    return pieces


def parse_dictation_context(path: Path, pieces: list[ClassicPiece]) -> list[ContextDictationQuestion]:
    pieces_by_title = {piece.title: piece for piece in pieces}
    raw_items = json.loads(path.read_text(encoding="utf-8"))
    questions: list[ContextDictationQuestion] = []
    seen_ids: set[str] = set()
    for raw in raw_items:
        question_id = str(raw["id"])
        piece_title = str(raw["piece"])
        prompt = str(raw["prompt"]).strip()
        answer = str(raw["answer"]).strip()
        difficulty = int(raw["difficulty"])
        if question_id in seen_ids:
            raise ValueError(f"duplicate dictation question id: {question_id}")
        seen_ids.add(question_id)
        piece = pieces_by_title.get(piece_title)
        if piece is None:
            raise ValueError(f"unknown dictation source: {piece_title}")
        normalized_answer = re.sub(r"[\W_]+", "", answer)
        normalized_piece = re.sub(r"[\W_]+", "", piece.text)
        if not normalized_answer or normalized_answer not in normalized_piece:
            raise ValueError(f"dictation answer does not match source: {question_id}")
        core_title = piece.title.split("·", 1)[0]
        short_title = re.sub(r"[（(].*?[)）]", "", core_title)
        if core_title not in prompt and short_title not in prompt:
            raise ValueError(f"dictation prompt is missing its source title: {question_id}")
        if "________" not in prompt:
            raise ValueError(f"dictation prompt is missing answer blanks: {question_id}")
        if difficulty not in (1, 2, 3):
            raise ValueError(f"invalid dictation difficulty: {question_id}")
        source_title = piece.title if piece.title.startswith("《") else f"《{piece.title}》"
        questions.append(
            ContextDictationQuestion(
                id=question_id,
                piece=piece.title,
                prompt=prompt,
                answer=answer,
                common_errors=[str(error) for error in raw.get("common_errors", raw.get("commonErrors", []))],
                difficulty=difficulty,
                source=f"{source_title}{piece.author}",
                module=piece.module,
            )
        )
    return questions


def parse_outline(path: Path) -> list[OutlineModule]:
    modules: list[OutlineModule] = []
    module: OutlineModule | None = None
    chapter: OutlineChapter | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            chapter = None
            module = OutlineModule(name=line[3:].strip())
            modules.append(module)
        elif line.startswith("### ") and module is not None:
            chapter = OutlineChapter(name=line[4:].strip())
            module.chapters.append(chapter)
        elif line.startswith("- ") and chapter is not None:
            rest = line[2:].strip()
            section, _, rest = rest.partition(" ")
            name, sep, description = rest.partition("：")
            if not sep:
                name, description = rest, ""
            chapter.points.append(
                OutlinePoint(section=section.strip(), name=name.strip(), description=description.strip())
            )
    return modules


def parse_vocab(path: Path) -> list[VocabEntry]:
    entries: list[VocabEntry] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        word, _, definition = line.partition("\t")
        word = word.strip()
        if not word:
            continue
        definition = definition.strip()
        match = _POS_RE.match(definition)
        if match:
            entry = VocabEntry(word=word, pos=match.group(1), meaning=match.group(2).strip())
        else:
            entry = VocabEntry(word=word, pos=None, meaning=definition)
        entries.append(entry)
    return entries


def parse_composition_topics(path: Path) -> list[dict]:
    topics = []
    for section in _field_lines(path, ("material", "requirement", "hint")):
        material = section["material"][0] if section["material"] else ""
        if not material:
            continue
        topics.append(
            {
                "title": section["title"][0],
                "material": material,
                "requirements": section["requirement"],
                "angle_hints": section["hint"],
            }
        )
    return topics


def parse_writing_tasks(path: Path) -> list[dict]:
    tasks = []
    for section in _field_lines(path, ("type", "intro", "material", "slot")):
        material = section["material"][0] if section["material"] else ""
        intro = section["intro"][0] if section["intro"] else ""
        framework = []
        for slot in section["slot"]:
            label, sep, answer = slot.partition("->")
            if sep:
                framework.append({"label": label.strip(), "answer": answer.strip()})
        if not framework or not (material or intro):
            continue
        tasks.append(
            {
                "title": section["title"][0],
                "type": section["type"][0] if section["type"] else "continuation",
                "introZh": intro,
                "material": material,
                "framework": framework,
            }
        )
    return tasks


async def import_composition_topics(db: AsyncSession, topics: list[dict]) -> int:
    rows = (
        await db.execute(
            select(ContentItem).where(
                ContentItem.subject == "chinese",
                ContentItem.kind == "writing_prompt",
                ContentItem.source_type == "bank",
            )
        )
    ).scalars().all()
    known = {(row.stem or {}).get("title") for row in rows}
    created = 0
    for topic in topics:
        if topic["title"] in known:
            continue
        db.add(
            ContentItem(
                subject="chinese",
                kind="writing_prompt",
                stem={
                    "title": topic["title"],
                    "material": topic["material"],
                    "requirements": topic["requirements"],
                    "angle_hints": topic["angle_hints"],
                },
                source_type="bank",
                verification_status="verified",
            )
        )
        created += 1
    await db.commit()
    return created


async def import_writing_tasks(db: AsyncSession, tasks: list[dict]) -> int:
    rows = (
        await db.execute(
            select(ContentItem).where(
                ContentItem.subject == "english",
                ContentItem.kind == "writing_prompt",
                ContentItem.source_type == "bank",
            )
        )
    ).scalars().all()
    known = {(row.stem or {}).get("title") for row in rows}
    created = 0
    for task in tasks:
        if task["title"] in known:
            continue
        db.add(
            ContentItem(
                subject="english",
                kind="writing_prompt",
                stem={
                    "title": task["title"],
                    "introZh": task["introZh"],
                    "material": task["material"],
                    "type": task["type"],
                    "framework": task["framework"],
                },
                source_type="bank",
                verification_status="verified",
            )
        )
        created += 1
    await db.commit()
    return created


async def import_chinese(db: AsyncSession, pieces: list[ClassicPiece]) -> int:
    rows = (
        await db.execute(
            select(ContentItem).where(
                ContentItem.subject == "chinese",
                ContentItem.kind == "dictation",
                ContentItem.source_type == "bank",
            )
        )
    ).scalars().all()
    known = {(row.stem or {}).get("title") for row in rows}
    created = 0
    for piece in pieces:
        if piece.title in known or not piece.text:
            continue
        core_title = piece.title.strip("《》")
        stem = {
            "title": piece.title,
            "author": piece.author,
            "dynasty": piece.dynasty,
            "genre": piece.genre,
            "module": piece.module,
            "note": piece.note,
            "source": f"《{core_title}》{piece.author}",
            "hint": piece.text.splitlines()[0][:40] if piece.text else "",
        }
        db.add(
            ContentItem(
                subject="chinese",
                kind="dictation",
                stem=stem,
                answer={"text": piece.text, "common_errors": []},
                source_type="bank",
                verification_status="verified",
            )
        )
        created += 1
    await db.commit()
    return created


async def import_dictation_context(db: AsyncSession, questions: list[ContextDictationQuestion]) -> int:
    rows = (
        await db.execute(
            select(ContentItem).where(
                ContentItem.subject == "chinese",
                ContentItem.kind == "context",
                ContentItem.source_type == "bank",
            )
        )
    ).scalars().all()
    known = {(row.stem or {}).get("question_id"): row for row in rows}
    created = 0
    for question in questions:
        stem = {
            "question_id": question.id,
            "title": question.piece,
            "source": question.source,
            "hint": question.prompt,
            "module": question.module,
            "question_format": "gaokao_context",
        }
        answer = {"text": question.answer, "common_errors": question.common_errors}
        existing = known.get(question.id)
        if existing is not None:
            existing.stem = stem
            existing.answer = answer
            existing.difficulty = question.difficulty
            existing.verification_status = "verified"
            continue
        db.add(
            ContentItem(
                subject="chinese",
                kind="context",
                stem=stem,
                answer=answer,
                difficulty=question.difficulty,
                source_type="bank",
                verification_status="verified",
            )
        )
        created += 1
    await db.commit()
    return created


async def import_math(db: AsyncSession, modules: list[OutlineModule]) -> int:
    rows = (await db.execute(select(KnowledgePoint).where(KnowledgePoint.subject == "math"))).scalars().all()
    by_code = {row.code: row for row in rows}
    created = 0

    async def _ensure(code: str, name: str, description: str | None, parent_id: int | None) -> KnowledgePoint:
        nonlocal created
        existing = by_code.get(code)
        if existing is not None:
            return existing
        kp = KnowledgePoint(
            subject="math", code=code, name=name, description=description or None, parent_id=parent_id
        )
        db.add(kp)
        await db.flush()
        by_code[code] = kp
        created += 1
        return kp

    for m_idx, module in enumerate(modules, 1):
        m_code = f"math-bk{m_idx}"
        m_kp = await _ensure(m_code, module.name, None, None)
        for c_idx, chapter in enumerate(module.chapters, 1):
            c_code = f"{m_code}-{c_idx}"
            c_kp = await _ensure(c_code, chapter.name, None, m_kp.id)
            counters: dict[str, int] = {}
            for point in chapter.points:
                counters[point.section] = counters.get(point.section, 0) + 1
                p_code = f"{c_code}-{point.section}-{counters[point.section]:02d}"
                await _ensure(p_code, point.name, point.description, c_kp.id)
    await db.commit()
    return created


async def import_math_daily(db: AsyncSession, problems: list[dict]) -> int:
    known = set(
        await db.scalars(select(ContentItem.source_key).where(
            ContentItem.subject == "math", ContentItem.kind == "exercise"
        ))
    )
    created = 0
    for problem in problems:
        source_key = f"math-daily:{problem['id']}"
        if source_key in known:
            continue
        db.add(
            ContentItem(
                subject="math",
                kind="exercise",
                source_type="bank",
                source_key=source_key,
                verification_status="verified",
                stem={
                    "question_format": DAILY_QUESTION_FORMAT,
                    "title": problem["title"],
                    "text": problem["stem"],
                },
                answer={"text": problem["answer"]},
                explanation={"text": problem["explanation"]},
            )
        )
        known.add(source_key)
        created += 1
    await db.commit()
    return created


async def import_english(db: AsyncSession, entries: list[VocabEntry]) -> int:
    known = {word.headword: word for word in await db.scalars(select(Word))}
    created = 0
    for entry in entries:
        existing = known.get(entry.word)
        if existing is not None:
            if not (existing.level or "").strip():
                existing.level = DEFAULT_WORD_BOOK
            continue
        definition = {"pos": entry.pos, "meaning": entry.meaning} if entry.pos else {"meaning": entry.meaning}
        word = Word(headword=entry.word, definitions=[definition], level=DEFAULT_WORD_BOOK)
        known[entry.word] = word
        db.add(word)
        created += 1
    await db.commit()
    return created


async def run_import(data_dir: Path, subjects: set[str]) -> dict[str, int]:
    summary: dict[str, int] = {}
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        if "chinese" in subjects:
            pieces = parse_gushiwen(data_dir / "chinese" / "gushiwen.md")
            missing_meta = sum(1 for p in pieces if not p.module)
            summary["chinese_pieces"] = len(pieces)
            summary["chinese_no_catalog_meta"] = missing_meta
            summary["chinese_created"] = await import_chinese(db, pieces)
            context_questions = parse_dictation_context(data_dir / "chinese" / "dictation-context.json", pieces)
            summary["chinese_context_questions"] = len(context_questions)
            summary["chinese_context_created"] = await import_dictation_context(db, context_questions)
            topics = parse_composition_topics(data_dir / "chinese" / "composition-topics.md")
            summary["chinese_topics"] = len(topics)
            summary["chinese_topics_created"] = await import_composition_topics(db, topics)
        if "math" in subjects:
            modules = parse_outline(data_dir / "math" / "knowledge-outline.md")
            summary["math_modules"] = len(modules)
            summary["math_chapters"] = sum(len(m.chapters) for m in modules)
            summary["math_points"] = sum(len(c.points) for m in modules for c in m.chapters)
            summary["math_created"] = await import_math(db, modules)
            daily_path = data_dir / "math" / "daily-problems.json"
            if daily_path.is_file():
                daily_problems = json.loads(daily_path.read_text(encoding="utf-8"))
                summary["math_daily_created"] = await import_math_daily(db, daily_problems)
        if "english" in subjects:
            entries = parse_vocab(data_dir / "english" / "vocab-3500.txt")
            summary["english_entries"] = len(entries)
            summary["english_created"] = await import_english(db, entries)
            tasks = parse_writing_tasks(data_dir / "english" / "writing-tasks.md")
            summary["english_writing_tasks"] = len(tasks)
            summary["english_writing_tasks_created"] = await import_writing_tasks(db, tasks)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="import seed study data")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--subject", action="append", choices=["chinese", "math", "english"])
    args = parser.parse_args()
    subjects = set(args.subject) if args.subject else {"chinese", "math", "english"}
    summary = asyncio.run(run_import(args.data_dir.resolve(), subjects))
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
