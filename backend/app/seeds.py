from __future__ import annotations

import argparse
import asyncio
import hashlib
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

WENSHU_COLLECTIONS = (
    "materials",
    "passages",
    "questions",
    "frames",
    "mothers",
    "units",
    "lexicon",
    "lexcats",
    "langup",
    "daily",
    "essays",
    "cognition",
    "material",
)
WENSHU_KINDS = {"questions": "writing_prompt", "materials": "material"}
WENSHU_LANGUP_ARGUMENTATIVE_EDITION = "langup-argumentative.json"
WENSHU_LANGUP_ARGUMENTATIVE_REVISION = "argumentative-langup-2026-11-27"
WENSHU_LANGUP_ARGUMENTATIVE_GENRE = "argumentative"
WENSHU_LANGUP_ARGUMENTATIVE_COUNT = 22
WENSHU_LANGUP_ARGUMENTATIVE_IDS = tuple(f"u{index:02d}" for index in range(1, 23))
WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS = frozenset(
    f"wenshu:langup:{item_id}" for item_id in WENSHU_LANGUP_ARGUMENTATIVE_IDS
)
WENSHU_LANGUP_WORD_COUNT = 3
WENSHU_LANGUP_DEMO_MIN = 120
WENSHU_LANGUP_DEMO_MAX = 240
WENSHU_LANGUP_FIELD_TYPES = {
    "id": str,
    "plain": str,
    "words": list,
    "skill": str,
    "cards": list,
    "demo": str,
    "why": str,
    "miss": str,
    "genre": str,
    "editorialRevision": str,
}
WENSHU_LANGUP_FIELDS = frozenset(WENSHU_LANGUP_FIELD_TYPES)
WENSHU_LANGUP_CLAIM_KIND = "discussion-claim"
WENSHU_LANGUP_PLAIN_MIN = 25
WENSHU_LANGUP_PLAIN_MAX = 80
_LANGUP_SCENE_OPENERS = (
    "现在",
    "如今",
    "最近",
    "昨天",
    "那天",
    "有一次",
    "小时候",
    "我们班",
    "班里",
    "上周",
    "今年",
)
_LANGUP_SCENE_MARKERS = ("越来越", "大家都", "了。", "着，", "过后", "那时", "这时")
_LANGUP_CLAIM_RELATIONS = (
    re.compile(r"把[^。]{1,24}(当作|当成|看成|视为|变成|等同于)"),
    re.compile(r"不是[^。]{1,24}(而是|只是)"),
    re.compile(r"不是[^。]{1,24}(问题|关键|全部|终点)"),
    re.compile(r"未必[^。]{1,24}(更|而)"),
    re.compile(r"越[^。]{1,20}越"),
    re.compile(r"(只有|只要|除非)[^。]{1,28}"),
    re.compile(r"(若|如果|一旦|当)[^。]{1,28}(就|便|才)"),
    re.compile(r"要[^。]{1,26}(必须|就得|才)"),
    re.compile(r"可以[^。]{1,28}(但|却)[^。]{1,28}不"),
    re.compile(r"(是否|能不能)[^。]{0,20}(要看|取决于)"),
    re.compile(r"不看[^。]{1,24}(而看|只看)"),
    re.compile(r"[^。]{1,20}(取决于|意味着|源于|构成|来自)[^。]{1,28}"),
    re.compile(r"[^。]{1,20}比[^。]{1,20}(更|重要|接近|值得)"),
    re.compile(r"[^。]{1,24}(反而|反倒)"),
)
WENSHU_ARGUMENTATIVE_EDITION = "argumentative-passages.json"
WENSHU_ARGUMENTATIVE_REVISION = "argumentative-2026-11-25"
WENSHU_ARGUMENTATIVE_COLLECTIONS = {"passages": 32, "frames": 25, "lexicon": 55}
WENSHU_ARGUMENTATIVE_IDENTITY = {"passages": "id", "frames": "id", "lexicon": "w"}
WENSHU_ARGUMENTATIVE_KEYS = {
    "passages": frozenset(("id", "text", "themes", "skill", "frame", "hint", "source")),
    "frames": frozenset(("id", "cat", "name", "template", "example", "use")),
    "lexicon": frozenset(("w", "cat", "gloss", "bad", "good", "note")),
}
WENSHU_ARGUMENTATIVE_FIELD_TYPES = {
    "passages": {
        "id": str,
        "text": str,
        "themes": list,
        "skill": list,
        "frame": str,
        "hint": str,
        "source": str,
    },
    "frames": {
        "id": str,
        "cat": str,
        "name": str,
        "template": str,
        "example": str,
        "use": str,
    },
    "lexicon": {
        "w": str,
        "cat": str,
        "gloss": str,
        "bad": str,
        "good": str,
        "note": str,
    },
}
WENSHU_EDITORIAL_META_KEYS = frozenset(("collection", "editorialRevision", "revision"))
WENSHU_ARGUMENTATIVE_LEXICON_EDITION = "argumentative-lexicon.json"
WENSHU_ARGUMENTATIVE_LEXICON_REVISION = "argumentative-lexicon-2026-11-26"
WENSHU_ARGUMENTATIVE_LEXICON_IDENTITY = "w"
WENSHU_ARGUMENTATIVE_LEXICON_KEYS = frozenset(("w", "next", "cat", "gloss", "bad", "good", "note"))
WENSHU_ARGUMENTATIVE_LEXICON_REQUIRED_KEYS = frozenset(("w", "cat", "gloss", "bad", "good", "note"))
WENSHU_ARGUMENTATIVE_LEXICON_META_KEYS = frozenset(("revision", "collection", "identity", "items"))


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


def _normalize_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "".join(str(item) for item in value)
    return re.sub(r"[\s\W_]+", "", str(value)).lower()


def _text_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


def _stable_hash(value: object) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def _first_text(value: object, keys: tuple[str, ...]) -> str:
    if not isinstance(value, dict):
        return ""
    for key in keys:
        candidate = value.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


def _payload_body(payload: object) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, list):
        return "\n".join(str(item) for item in payload)
    if isinstance(payload, dict):
        for key in ("text", "template", "demo", "gloss", "desc", "t", "paras", "plain", "good", "note", "material"):
            candidate = payload.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
            if isinstance(candidate, list) and candidate:
                return "\n".join(str(item) for item in candidate)
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return ""


def _dedupe_fingerprint(kind: str, stem: dict) -> str:
    if kind == "writing_prompt":
        requirements = "|".join(sorted(_normalize_text(item) for item in _text_list(stem.get("requirements"))))
        hints = "|".join(sorted(_normalize_text(item) for item in _text_list(stem.get("angle_hints"))))
        return "|".join((kind, _normalize_text(stem.get("material")), requirements, hints))
    payload = stem.get("payload") if isinstance(stem.get("payload"), dict) else stem
    title = _first_text(payload, ("title", "name", "w", "id")) or _first_text(stem, ("title", "name"))
    if isinstance(payload, str) and not title:
        title = payload
    return "|".join((kind, _normalize_text(title), _normalize_text(_payload_body(payload))))


def _dictation_answer_matches(piece: ClassicPiece, answer: str) -> bool:
    normalized_answer = re.sub(r"[\W_]+", "", answer)
    normalized_piece = re.sub(r"[\W_]+", "", piece.text)
    return bool(normalized_answer) and normalized_answer in normalized_piece


def _dictation_prompt_matches(piece: ClassicPiece, prompt: str) -> bool:
    core_title = piece.title.split("·", 1)[0]
    short_title = re.sub(r"[（(].*?[)）]", "", core_title)
    return core_title in prompt or short_title in prompt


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
        if not _dictation_answer_matches(piece, answer):
            raise ValueError(f"dictation answer does not match source: {question_id}")
        if not _dictation_prompt_matches(piece, prompt):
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


def _question_title(payload: dict) -> str:
    parts = [_first_text(payload, (key,)) for key in ("year", "region", "type")]
    title = "·".join(part for part in parts if part)
    return title or _first_text(payload, ("material",))[:40]


def _question_fields(payload: dict) -> dict:
    tips = _first_text(payload, ("tips",))
    return {
        "title": _question_title(payload),
        "material": payload.get("material") if isinstance(payload.get("material"), str) else "",
        "requirements": [tips] if tips else [],
        "angle_hints": _text_list(payload.get("angles")),
    }


def _wenshu_source(manifest: dict) -> dict:
    source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
    return {
        "corpus": "wenshu",
        "manifest": "manifest.json",
        "source_path": source.get("path", ""),
        "source_bytes": source.get("bytes", 0),
        "source_sha256": source.get("sha256", ""),
        "seed_meta": manifest.get("seed_meta") or {},
    }


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_lexicon_source_items(data_dir: Path) -> dict[str, dict]:
    path = data_dir / "lexicon.json"
    if not path.is_file():
        raise ValueError(f"missing wenshu lexicon for langup edition: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError(f"invalid wenshu lexicon for langup edition: {path}")
    items: dict[str, dict] = {}
    for item in payload:
        if not isinstance(item, dict) or not isinstance(item.get("w"), str) or not item["w"].strip():
            raise ValueError(f"invalid wenshu lexicon item for langup edition: {path}")
        word = item["w"].strip()
        if word in items:
            raise ValueError(f"duplicate wenshu lexicon word for langup edition: {word}")
        items[word] = item
    return items


def _lexicon_final_word(item: dict) -> str:
    next_word = item.get("next")
    return next_word.strip() if isinstance(next_word, str) else str(item["w"]).strip()


def _load_lexicon_words(data_dir: Path) -> set[str]:
    source_items = _load_lexicon_source_items(data_dir)
    edition = _load_argumentative_lexicon_edition(data_dir)
    if edition is None:
        return set(source_items)
    return {_lexicon_final_word(item) for item in edition["items"].values()}


def _langup_argumentative_type_error(item: dict) -> str:
    missing = WENSHU_LANGUP_FIELDS - set(item)
    extra = set(item) - WENSHU_LANGUP_FIELDS
    if missing or extra:
        return f"missing={sorted(missing)} extra={sorted(extra)}"
    for key, expected in WENSHU_LANGUP_FIELD_TYPES.items():
        value = item.get(key)
        if expected is str:
            if not isinstance(value, str):
                return f"{key} must be a string"
        elif not isinstance(value, list):
            return f"{key} must be a list of strings"
        elif not all(isinstance(entry, str) for entry in value):
            return f"{key} must be a list of strings"
    return ""


def classify_langup_claim(plain: str) -> str:
    text = (plain or "").strip()
    if not text or not text.endswith("。") or text.count("。") != 1:
        return "narrative-scene"
    if not WENSHU_LANGUP_PLAIN_MIN <= len(text) <= WENSHU_LANGUP_PLAIN_MAX:
        return "statement"
    if text.startswith(_LANGUP_SCENE_OPENERS):
        return "narrative-scene"
    if sum(marker in text for marker in _LANGUP_SCENE_MARKERS) >= 2:
        return "narrative-scene"
    if not any(pattern.search(text) for pattern in _LANGUP_CLAIM_RELATIONS):
        return "statement"
    return WENSHU_LANGUP_CLAIM_KIND


def _load_langup_argumentative_edition(data_dir: Path) -> dict:
    path = data_dir / WENSHU_LANGUP_ARGUMENTATIVE_EDITION
    if not path.is_file():
        raise ValueError(f"missing wenshu langup edition: {path}")
    raw = path.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid wenshu langup edition: {path}") from error
    if not isinstance(payload, list):
        raise ValueError(f"invalid wenshu langup edition: {path}")
    if len(payload) != WENSHU_LANGUP_ARGUMENTATIVE_COUNT:
        raise ValueError(
            f"wenshu langup edition must contain {WENSHU_LANGUP_ARGUMENTATIVE_COUNT} items,"
            f" got {len(payload)}"
        )

    lexicon_words = _load_lexicon_words(data_dir)
    items: dict[str, dict] = {}
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError(f"invalid wenshu langup edition item: {path}")
        type_error = _langup_argumentative_type_error(item)
        if type_error:
            raise ValueError(f"wenshu langup edition item is not field-compatible: {type_error}")
        item_id = item["id"].strip()
        if not item_id or item_id in items:
            raise ValueError(f"invalid wenshu langup edition id: {item_id or path}")
        if item["genre"] != WENSHU_LANGUP_ARGUMENTATIVE_GENRE:
            raise ValueError(f"wenshu langup edition item is not argumentative: {item_id}")
        if item["editorialRevision"] != WENSHU_LANGUP_ARGUMENTATIVE_REVISION:
            raise ValueError(
                f"wenshu langup edition item revision must be {WENSHU_LANGUP_ARGUMENTATIVE_REVISION},"
                f" got {item['editorialRevision'] or 'missing'}: {item_id}"
            )
        words = item["words"]
        if len(words) != WENSHU_LANGUP_WORD_COUNT:
            raise ValueError(
                f"wenshu langup edition item must contain {WENSHU_LANGUP_WORD_COUNT} words: {item_id}"
            )
        if len(set(words)) != len(words):
            raise ValueError(f"wenshu langup edition item words must be unique: {item_id}")
        short = [word for word in words if len(word.strip()) < 2]
        if short:
            raise ValueError(
                f"wenshu langup edition item words must be at least 2 characters: {item_id} {short}"
            )
        unknown = [word for word in words if word not in lexicon_words]
        if unknown:
            raise ValueError(f"wenshu langup edition item uses words outside the lexicon: {item_id} {unknown}")
        demo = item["demo"]
        if not WENSHU_LANGUP_DEMO_MIN <= len(demo) <= WENSHU_LANGUP_DEMO_MAX:
            raise ValueError(
                f"wenshu langup edition demo must be {WENSHU_LANGUP_DEMO_MIN}-"
                f"{WENSHU_LANGUP_DEMO_MAX} characters: {item_id} {len(demo)}"
            )
        missing_in_demo = [word for word in words if word not in demo]
        if missing_in_demo:
            raise ValueError(
                f"wenshu langup edition item words must appear in demo: {item_id} {missing_in_demo}"
            )
        for key in ("plain", "skill", "why", "miss"):
            if not item[key].strip():
                raise ValueError(f"wenshu langup edition item field must not be empty: {item_id} {key}")
        items[item_id] = item

    if set(items) != set(WENSHU_LANGUP_ARGUMENTATIVE_IDS):
        missing = sorted(set(WENSHU_LANGUP_ARGUMENTATIVE_IDS) - set(items))
        extra = sorted(set(items) - set(WENSHU_LANGUP_ARGUMENTATIVE_IDS))
        raise ValueError(f"wenshu langup edition ids must be u01-u22: missing={missing} extra={extra}")

    return {
        "file": WENSHU_LANGUP_ARGUMENTATIVE_EDITION,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "ids": list(items),
        "items": items,
        "revision": WENSHU_LANGUP_ARGUMENTATIVE_REVISION,
        "genre": WENSHU_LANGUP_ARGUMENTATIVE_GENRE,
    }


def _overlay_identity(collection: str, payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    key = WENSHU_ARGUMENTATIVE_IDENTITY[collection]
    value = payload.get(key)
    return str(value).strip() if value not in (None, "") else ""


def _argumentative_field_type_error(collection: str, item: dict) -> str:
    for key, expected in WENSHU_ARGUMENTATIVE_FIELD_TYPES[collection].items():
        value = item.get(key)
        if expected is str:
            if not isinstance(value, str):
                return f"{key} must be a string"
        elif not isinstance(value, list):
            return f"{key} must be a list of strings"
        elif not all(isinstance(entry, str) for entry in value):
            return f"{key} must be a list of strings"
    return ""


def _load_argumentative_edition(data_dir: Path) -> dict | None:
    path = data_dir / WENSHU_ARGUMENTATIVE_EDITION
    if not path.is_file():
        return None
    raw = path.read_bytes()
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid wenshu argumentative edition: {path}") from error

    revision = ""
    groups: dict[str, list] = {}
    if isinstance(document, dict):
        revision = str(document.get("revision") or document.get("editorialRevision") or "").strip()
        container = document.get("collections") if isinstance(document.get("collections"), dict) else document
        for collection in WENSHU_ARGUMENTATIVE_COLLECTIONS:
            value = container.get(collection)
            if not isinstance(value, list):
                raise ValueError(f"wenshu argumentative edition is missing {collection}: {path}")
            groups[collection] = value
    elif isinstance(document, list):
        groups = {collection: [] for collection in WENSHU_ARGUMENTATIVE_COLLECTIONS}
        revisions: set[str] = set()
        for item in document:
            if not isinstance(item, dict):
                raise ValueError(f"invalid wenshu argumentative edition item: {path}")
            collection = str(item.get("collection") or "").strip()
            if collection not in groups:
                raise ValueError(f"invalid wenshu argumentative edition collection: {collection or path}")
            item_revision = str(item.get("editorialRevision") or item.get("revision") or "").strip()
            if item_revision:
                revisions.add(item_revision)
            groups[collection].append(item)
        if len(revisions) > 1:
            raise ValueError(f"wenshu argumentative edition mixes revisions: {sorted(revisions)}")
        revision = revisions.pop() if revisions else ""
    else:
        raise ValueError(f"invalid wenshu argumentative edition: {path}")

    if revision != WENSHU_ARGUMENTATIVE_REVISION:
        raise ValueError(
            f"wenshu argumentative edition revision must be {WENSHU_ARGUMENTATIVE_REVISION}, got {revision or 'missing'}"
        )

    items: dict[str, dict[str, dict]] = {}
    for collection, expected_count in WENSHU_ARGUMENTATIVE_COLLECTIONS.items():
        values = groups[collection]
        if len(values) != expected_count:
            raise ValueError(
                f"wenshu argumentative edition {collection} must contain {expected_count} items, got {len(values)}"
            )
        required = WENSHU_ARGUMENTATIVE_KEYS[collection]
        by_identity: dict[str, dict] = {}
        for item in values:
            identity = _overlay_identity(collection, item)
            if not identity:
                raise ValueError(f"wenshu argumentative edition {collection} item is missing its id")
            if identity in by_identity:
                raise ValueError(f"duplicate wenshu argumentative edition id: {collection}:{identity}")
            keys = set(item)
            missing = required - keys
            extra = keys - required - WENSHU_EDITORIAL_META_KEYS
            if missing or extra:
                raise ValueError(
                    f"wenshu argumentative edition {collection}:{identity} is not field-compatible:"
                    f" missing={sorted(missing)} extra={sorted(extra)}"
                )
            type_error = _argumentative_field_type_error(collection, item)
            if type_error:
                raise ValueError(
                    f"wenshu argumentative edition {collection}:{identity} has invalid field type:"
                    f" {type_error}"
                )
            by_identity[identity] = item
        items[collection] = by_identity

    return {
        "file": WENSHU_ARGUMENTATIVE_EDITION,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "revision": revision,
        "items": items,
    }


def _load_argumentative_lexicon_edition(data_dir: Path) -> dict | None:
    path = data_dir / WENSHU_ARGUMENTATIVE_LEXICON_EDITION
    if not path.is_file():
        return None
    raw = path.read_bytes()
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid wenshu argumentative lexicon edition: {path}") from error
    if not isinstance(document, dict):
        raise ValueError(f"invalid wenshu argumentative lexicon edition: {path}")
    unknown = set(document) - WENSHU_ARGUMENTATIVE_LEXICON_META_KEYS
    if unknown:
        raise ValueError(f"wenshu argumentative lexicon edition has unknown keys: {sorted(unknown)}")
    revision = str(document.get("revision") or "").strip()
    if revision != WENSHU_ARGUMENTATIVE_LEXICON_REVISION:
        raise ValueError(
            f"wenshu argumentative lexicon edition revision must be {WENSHU_ARGUMENTATIVE_LEXICON_REVISION},"
            f" got {revision or 'missing'}"
        )
    if document.get("collection") != "lexicon":
        raise ValueError(f"wenshu argumentative lexicon edition collection must be lexicon: {path}")
    if document.get("identity") != WENSHU_ARGUMENTATIVE_LEXICON_IDENTITY:
        raise ValueError(
            f"wenshu argumentative lexicon edition identity must be {WENSHU_ARGUMENTATIVE_LEXICON_IDENTITY}: {path}"
        )
    values = document.get("items")
    if not isinstance(values, list) or len(values) != WENSHU_ARGUMENTATIVE_COLLECTIONS["lexicon"]:
        raise ValueError(
            f"wenshu argumentative lexicon edition must contain"
            f" {WENSHU_ARGUMENTATIVE_COLLECTIONS['lexicon']} items: {path}"
        )
    source_items = _load_lexicon_source_items(data_dir)
    items: dict[str, dict] = {}
    finals: dict[str, str] = {}
    for item in values:
        if not isinstance(item, dict):
            raise ValueError(f"invalid wenshu argumentative lexicon edition item: {path}")
        keys = set(item)
        missing = WENSHU_ARGUMENTATIVE_LEXICON_REQUIRED_KEYS - keys
        extra = keys - WENSHU_ARGUMENTATIVE_LEXICON_KEYS
        if missing or extra:
            raise ValueError(
                f"wenshu argumentative lexicon edition item is not field-compatible:"
                f" missing={sorted(missing)} extra={sorted(extra)}"
            )
        empty = [key for key in keys if not isinstance(item[key], str) or not item[key].strip()]
        if empty:
            raise ValueError(f"wenshu argumentative lexicon edition item has invalid fields: {sorted(empty)}")
        word = item["w"].strip()
        if word in items:
            raise ValueError(f"duplicate wenshu argumentative lexicon source key: {word}")
        if word not in source_items:
            raise ValueError(f"wenshu argumentative lexicon edition word is not in the source lexicon: {word}")
        if "next" in item and item["next"].strip() == word:
            raise ValueError(f"wenshu argumentative lexicon edition next must differ from w: {word}")
        final = _lexicon_final_word(item)
        if len(final) < 2:
            raise ValueError(f"wenshu argumentative lexicon edition words must be at least 2 characters: {final}")
        if final in finals:
            raise ValueError(f"duplicate wenshu argumentative lexicon word: {final}")
        finals[final] = word
        items[word] = item
    missing = sorted(set(source_items) - set(items))
    extra = sorted(set(items) - set(source_items))
    if missing or extra:
        raise ValueError(
            f"wenshu argumentative lexicon edition does not cover the source lexicon:"
            f" missing={missing} extra={extra}"
        )
    replaced = {word for word, item in items.items() if "next" in item}
    leftover = sorted(replaced & set(finals))
    if leftover:
        raise ValueError(f"wenshu argumentative lexicon edition keeps replaced words: {leftover}")
    return {
        "file": WENSHU_ARGUMENTATIVE_LEXICON_EDITION,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "revision": revision,
        "items": items,
        "words": [_lexicon_final_word(item) for item in items.values()],
    }


def _stem_update_allowed(record: dict) -> bool:
    edition = record.get("editorial_edition")
    if edition == WENSHU_LANGUP_ARGUMENTATIVE_EDITION:
        return (
            record.get("collection") == "langup"
            and record.get("editorial_revision") == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
            and record.get("source_key") in WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS
        )
    if edition == WENSHU_ARGUMENTATIVE_LEXICON_EDITION:
        return (
            record.get("collection") == "lexicon"
            and record.get("editorial_revision") == WENSHU_ARGUMENTATIVE_LEXICON_REVISION
            and str(record.get("source_key") or "").startswith("wenshu:lexicon:")
        )
    return (
        edition == WENSHU_ARGUMENTATIVE_EDITION
        and record.get("collection") in WENSHU_ARGUMENTATIVE_COLLECTIONS
        and record.get("editorial_revision") == WENSHU_ARGUMENTATIVE_REVISION
    )


def load_wenshu(data_dir: Path) -> list[dict]:
    manifest_path = data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    source = _wenshu_source(manifest)
    langup_argumentative_edition = _load_langup_argumentative_edition(data_dir)
    argumentative_edition = _load_argumentative_edition(data_dir)
    argumentative_lexicon_edition = _load_argumentative_lexicon_edition(data_dir)
    derived = {
        "file": "langup.json",
        "bytes": (data_dir / "langup.json").stat().st_size if (data_dir / "langup.json").is_file() else 0,
        "sha256": _file_sha256(data_dir / "langup.json") if (data_dir / "langup.json").is_file() else "",
    }
    records: list[dict] = []
    seen_keys: set[str] = set()
    original_langup_ids: list[str] = []
    original_ids: dict[str, set[str]] = {collection: set() for collection in WENSHU_ARGUMENTATIVE_COLLECTIONS}
    for collection in WENSHU_COLLECTIONS:
        path = data_dir / f"{collection}.json"
        if not path.is_file():
            raise ValueError(f"missing wenshu seed file: {path}")
        value = json.loads(path.read_text(encoding="utf-8"))
        if collection in ("cognition", "material"):
            items = [value]
        elif isinstance(value, list):
            items = value
        else:
            raise ValueError(f"invalid wenshu collection {collection}: expected list")
        kind = WENSHU_KINDS.get(collection, "writing_reference")
        for original_payload in items:
            original_id = original_payload.get("id") if isinstance(original_payload, dict) else None
            identity = str(original_id).strip() if original_id not in (None, "") else f"h:{_stable_hash(original_payload)}"
            source_key = f"wenshu:{collection}:{identity}"
            if source_key in seen_keys:
                raise ValueError(f"duplicate wenshu source key: {source_key}")
            seen_keys.add(source_key)
            payload = original_payload
            revised = False
            editorial_edition: str | None = None
            editorial_revision: str | None = None
            if collection == "langup":
                original_langup_ids.append(identity)
                payload = langup_argumentative_edition["items"].get(identity)
                if payload is None:
                    raise ValueError(f"wenshu langup edition is missing langup:{identity}")
                revised = True
                editorial_edition = langup_argumentative_edition["file"]
                editorial_revision = langup_argumentative_edition["revision"]
            elif collection in WENSHU_ARGUMENTATIVE_COLLECTIONS:
                overlay_identity = _overlay_identity(collection, original_payload)
                if not overlay_identity:
                    raise ValueError(f"wenshu {collection} item is missing its overlay id")
                original_ids[collection].add(overlay_identity)
                if collection == "lexicon" and argumentative_lexicon_edition is not None:
                    overlay_item = argumentative_lexicon_edition["items"].get(overlay_identity)
                    if overlay_item is None:
                        raise ValueError(
                            f"wenshu argumentative lexicon edition is missing lexicon:{overlay_identity}"
                        )
                    payload = {
                        "w": _lexicon_final_word(overlay_item),
                        "cat": overlay_item["cat"],
                        "gloss": overlay_item["gloss"],
                        "bad": overlay_item["bad"],
                        "good": overlay_item["good"],
                        "note": overlay_item["note"],
                    }
                    revised = True
                    editorial_edition = argumentative_lexicon_edition["file"]
                    editorial_revision = argumentative_lexicon_edition["revision"]
                    editorial_bytes = argumentative_lexicon_edition["bytes"]
                    editorial_sha256 = argumentative_lexicon_edition["sha256"]
                elif argumentative_edition is not None:
                    overlay_item = argumentative_edition["items"][collection].get(overlay_identity)
                    if overlay_item is None:
                        raise ValueError(
                            f"wenshu argumentative edition is missing {collection}:{overlay_identity}"
                        )
                    payload = {
                        key: item
                        for key, item in overlay_item.items()
                        if key not in ("collection", "revision", "editorialRevision")
                    }
                    revised = True
                    editorial_edition = argumentative_edition["file"]
                    editorial_revision = argumentative_edition["revision"]
                    editorial_bytes = argumentative_edition["bytes"]
                    editorial_sha256 = argumentative_edition["sha256"]
            record_source = dict(source)
            if revised:
                if collection == "langup":
                    record_source["editorial"] = {
                        "revision": editorial_revision,
                        "genre": langup_argumentative_edition["genre"],
                        "source_file": editorial_edition,
                        "source_bytes": langup_argumentative_edition["bytes"],
                        "source_sha256": langup_argumentative_edition["sha256"],
                        "derived_from": derived,
                    }
                else:
                    record_source["editorial"] = {
                        "revision": editorial_revision,
                        "collection": collection,
                        "source_file": editorial_edition,
                        "source_bytes": editorial_bytes,
                        "source_sha256": editorial_sha256,
                        "derived_from": {
                            "file": f"{collection}.json",
                            "bytes": path.stat().st_size,
                            "sha256": _file_sha256(path),
                        },
                    }
            stem = {"collection": collection, "payload": payload, "source": record_source}
            if kind == "writing_prompt":
                stem.update(_question_fields(payload))
            records.append(
                {
                    "collection": collection,
                    "kind": kind,
                    "payload": payload,
                    "source_key": source_key,
                    "stem": stem,
                    "revised": revised,
                    "editorial_edition": editorial_edition,
                    "editorial_revision": editorial_revision,
                }
            )
    missing = sorted(set(original_langup_ids) - set(langup_argumentative_edition["ids"]))
    extra = sorted(set(langup_argumentative_edition["ids"]) - set(original_langup_ids))
    if missing or extra:
        raise ValueError(f"wenshu langup edition does not match source ids: missing={missing} extra={extra}")
    if argumentative_edition is not None:
        for collection, expected in WENSHU_ARGUMENTATIVE_COLLECTIONS.items():
            overlay_ids = set(argumentative_edition["items"][collection])
            missing = sorted(original_ids[collection] - overlay_ids)
            extra = sorted(overlay_ids - original_ids[collection])
            if missing or extra:
                raise ValueError(
                    f"wenshu argumentative edition {collection} does not match source ids:"
                    f" missing={missing} extra={extra}"
                )
            if len(original_ids[collection]) != expected:
                raise ValueError(
                    f"wenshu argumentative edition {collection} covers {len(original_ids[collection])} items,"
                    f" expected {expected}"
                )
    if argumentative_lexicon_edition is not None:
        overlay_ids = set(argumentative_lexicon_edition["items"])
        missing = sorted(original_ids["lexicon"] - overlay_ids)
        extra = sorted(overlay_ids - original_ids["lexicon"])
        if missing or extra:
            raise ValueError(
                f"wenshu argumentative lexicon edition does not match source ids:"
                f" missing={missing} extra={extra}"
            )
        if len(original_ids["lexicon"]) != WENSHU_ARGUMENTATIVE_COLLECTIONS["lexicon"]:
            raise ValueError(
                f"wenshu argumentative lexicon edition covers {len(original_ids['lexicon'])} items,"
                f" expected {WENSHU_ARGUMENTATIVE_COLLECTIONS['lexicon']}"
            )
    return records


async def import_wenshu_records_with_stats(db: AsyncSession, records: list[dict]) -> dict[str, int]:
    rows = (await db.execute(select(ContentItem).where(ContentItem.subject == "chinese"))).scalars().all()
    known_keys = {row.source_key for row in rows if row.source_key}
    known_fingerprints = {_dedupe_fingerprint(row.kind, row.stem or {}) for row in rows if not row.source_key}
    by_key = {row.source_key: row for row in rows if row.source_key}
    stats = {"total": len(records), "created": 0, "updated": 0, "skipped": 0}
    for record in records:
        source_key = record["source_key"]
        existing = by_key.get(source_key)
        if existing is not None:
            if record.get("revised") and _stem_update_allowed(record) and existing.stem != record["stem"]:
                existing.stem = record["stem"]
                stats["updated"] += 1
            else:
                stats["skipped"] += 1
            continue
        fingerprint = _dedupe_fingerprint(record["kind"], record["stem"])
        if fingerprint in known_fingerprints:
            stats["skipped"] += 1
            continue
        db.add(
            ContentItem(
                subject="chinese",
                kind=record["kind"],
                stem=record["stem"],
                source_type="bank",
                verification_status="pending",
                source_key=source_key,
            )
        )
        known_keys.add(source_key)
        known_fingerprints.add(fingerprint)
        stats["created"] += 1
    await db.commit()
    return stats


async def import_wenshu_records(db: AsyncSession, records: list[dict]) -> int:
    stats = await import_wenshu_records_with_stats(db, records)
    return stats["created"]


async def import_wenshu(db: AsyncSession, data_dir: Path) -> int:
    return await import_wenshu_records(db, load_wenshu(data_dir))


def _match_piece(pieces: list[ClassicPiece], title: str) -> ClassicPiece | None:
    for piece in pieces:
        if piece.title == title:
            return piece
    core = title.strip("《》").split("（", 1)[0].split("(", 1)[0]
    for piece in pieces:
        if piece.title.strip("《》") == core or piece.title.split("·", 1)[0] == core:
            return piece
    return None


async def import_context_supplement(db: AsyncSession, path: Path, pieces: list[ClassicPiece]) -> dict[str, int]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("questions", raw.get("items", [])) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("invalid dictation supplement: expected list")
    rows = (
        await db.execute(
            select(ContentItem).where(ContentItem.subject == "chinese", ContentItem.kind == "context")
        )
    ).scalars().all()
    known_keys = {row.source_key for row in rows if row.source_key}
    known_fingerprints = {
        "|".join(
            (
                _normalize_text((row.stem or {}).get("title") or (row.stem or {}).get("source")),
                _normalize_text((row.stem or {}).get("hint")),
                _normalize_text((row.answer or {}).get("text")),
            )
        )
        for row in rows
    }
    stats = {"total": len(items), "created": 0, "skipped": 0, "needs_review": 0, "invalid": 0}
    for item in items:
        if not isinstance(item, dict):
            stats["invalid"] += 1
            continue
        if item.get("needs_review") or item.get("needsReview"):
            stats["needs_review"] += 1
            continue
        title = str(item.get("piece") or item.get("source") or "").strip()
        piece = _match_piece(pieces, title)
        if piece is None:
            stats["invalid"] += 1
            continue
        prompt = str(item.get("prompt") or "").strip()
        answer = str(item.get("answer") or "").strip()
        try:
            difficulty = int(item.get("difficulty", 1))
        except (TypeError, ValueError):
            difficulty = 0
        if (
            not _dictation_answer_matches(piece, answer)
            or not _dictation_prompt_matches(piece, prompt)
            or "________" not in prompt
            or difficulty not in (1, 2, 3)
        ):
            stats["invalid"] += 1
            continue
        original_id = str(item.get("id") or "").strip()
        source_key = f"wenshu:dictation-wechat:{original_id or 'h:' + _stable_hash(item)}"
        fingerprint = "|".join(
            (_normalize_text(piece.title), _normalize_text(prompt), _normalize_text(answer))
        )
        if source_key in known_keys or fingerprint in known_fingerprints:
            stats["skipped"] += 1
            continue
        source_ref = item.get("source_ref") or item.get("sourceRef") or ""
        source_locator = item.get("source_locator") or item.get("sourceLocator") or ""
        source_locs = (
            item.get("source_locs")
            or item.get("sourceLocs")
            or source_locator
            or []
        )
        stem = {
            "question_id": original_id or source_key,
            "title": piece.title,
            "source": f"{piece.title}{piece.author}",
            "hint": prompt,
            "module": piece.module,
            "question_format": "gaokao_context",
            "source_ref": source_ref,
            "source_locs": source_locs,
            "source_locator": source_locator,
        }
        db.add(
            ContentItem(
                subject="chinese",
                kind="context",
                stem=stem,
                answer={
                    "text": answer,
                    "common_errors": [
                        str(error) for error in item.get("common_errors", item.get("commonErrors", []))
                    ],
                },
                difficulty=difficulty,
                source_type="bank",
                verification_status="pending",
                source_key=source_key,
            )
        )
        known_keys.add(source_key)
        known_fingerprints.add(fingerprint)
        stats["created"] += 1
    await db.commit()
    return stats


async def _import_subjects(
    db: AsyncSession,
    data_dir: Path,
    subjects: set[str],
    context_supplement: Path | None,
    summary: dict[str, int],
) -> None:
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
        wenshu_dir = data_dir / "chinese" / "wenshu"
        if wenshu_dir.is_dir():
            wenshu_records = load_wenshu(wenshu_dir)
            summary["chinese_wenshu_total"] = len(wenshu_records)
            for collection in WENSHU_COLLECTIONS:
                summary[f"chinese_wenshu_{collection}"] = sum(
                    1 for record in wenshu_records if record["collection"] == collection
                )
            wenshu_stats = await import_wenshu_records_with_stats(db, wenshu_records)
            summary["chinese_wenshu_created"] = wenshu_stats["created"]
            summary["chinese_wenshu_updated"] = wenshu_stats["updated"]
            summary["chinese_wenshu_skipped"] = wenshu_stats["skipped"]
        supplement_path = context_supplement or (data_dir / "chinese" / "dictation-wechat.json")
        if context_supplement is not None and not supplement_path.is_file():
            raise FileNotFoundError(supplement_path)
        if supplement_path.is_file():
            for key, value in (
                await import_context_supplement(db, supplement_path, pieces)
            ).items():
                summary[f"chinese_context_supplement_{key}"] = value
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


async def run_import(
    data_dir: Path,
    subjects: set[str],
    context_supplement: Path | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    summary: dict[str, int] = {}
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    if dry_run:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                await _import_subjects(db, data_dir, subjects, context_supplement, summary)
            await transaction.rollback()
        return summary
    async with SessionLocal() as db:
        await _import_subjects(db, data_dir, subjects, context_supplement, summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="import seed study data")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--subject", action="append", choices=["chinese", "math", "english"])
    parser.add_argument("--context-supplement", type=Path)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run imports inside a rolled-back transaction and only report counts",
    )
    args = parser.parse_args()
    subjects = set(args.subject) if args.subject else {"chinese", "math", "english"}
    summary = asyncio.run(
        run_import(args.data_dir.resolve(), subjects, args.context_supplement, args.dry_run)
    )
    if args.dry_run:
        summary["dry_run"] = 1
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
