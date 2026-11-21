import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from unicodedata import normalize

from sqlalchemy import false, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ContentItem
from app.schemas.admin_library import LibraryImportItem

_FIELDS = (
    "subject", "kind", "source_type", "source_key", "stem", "answer", "explanation",
    "difficulty", "knowledge_point_ids", "verification_status", "created_by", "version",
)
_RELATED_KINDS = {"context", "dictation"}
_EXPORT_METADATA = {"id", "version", "source_type", "created_by", "created_at", "updated_at"}


def iso_utc(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


def item_view(row: ContentItem, *, full: bool = True) -> dict:
    view = {
        "id": row.id,
        "subject": row.subject,
        "kind": row.kind,
        "sourceType": row.source_type,
        "sourceKey": row.source_key,
        "stem": row.stem,
        "difficulty": row.difficulty,
        "knowledgePointIds": row.knowledge_point_ids or [],
        "verificationStatus": row.verification_status,
        "createdBy": row.created_by,
        "version": row.version,
        "createdAt": iso_utc(row.created_at),
        "updatedAt": iso_utc(row.updated_at),
    }
    if full:
        view.update(answer=row.answer, explanation=row.explanation)
    return view


def field_diff(row: ContentItem, values: dict) -> dict:
    def canonical(value):
        return json.dumps(value, sort_keys=True)

    return {key: value for key, value in values.items() if canonical(getattr(row, key)) != canonical(value)}


async def lock_resource_write(db: AsyncSession, model, lock_id: int) -> None:
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(1213416276, :resource)"), {"resource": lock_id})
    elif db.get_bind().dialect.name == "sqlite":
        await db.execute(update(model).where(false()).values(id=model.id))


async def lock_library_write(db: AsyncSession) -> None:
    await lock_resource_write(db, ContentItem, 1)


@dataclass
class LibraryChange:
    existing: ContentItem | None
    values: dict
    index: int | None = None

    def candidate(self) -> ContentItem:
        state = {key: getattr(self.existing, key) for key in _FIELDS} if self.existing else {}
        return ContentItem(id=self.existing.id if self.existing else None, **(state | self.values))


def _identity_field(kind: str) -> str:
    return "question_id" if kind == "context" else "title"


def _stem_value(stem, key: str) -> str:
    value = stem.get(key) if isinstance(stem, dict) else None
    return value.strip() if isinstance(value, str) else ""


def export_source_key(row: ContentItem) -> str:
    if row.source_key is not None:
        return row.source_key
    payload = json.dumps([row.subject, row.kind, row.id, iso_utc(row.created_at)]).encode()
    return f"legacy:{row.id}:{sha256(payload).hexdigest()[:24]}"


async def plan_import(
    db: AsyncSession, indexed_items: list[tuple[int, LibraryImportItem]], actor_id: int
) -> tuple[list[LibraryChange], list[LibraryChange], list[dict]]:
    groups = defaultdict(list)
    for index, item in indexed_items:
        groups[item.subject, item.kind].append((index, item))

    changes, errors = [], []
    unchanged = []
    for (subject, kind), entries in groups.items():
        field = _identity_field(kind)
        source_keys = {item.source_key for _, item in entries}
        legacy_ids = {
            int(match[1]) for key in source_keys
            if (match := re.fullmatch(r"legacy:([0-9]{1,10}):[a-f0-9]{24}", key)) and int(match[1]) <= 2_147_483_647
        }
        identities = source_keys | {value for _, item in entries if (value := _stem_value(item.stem, field))}
        rows = (await db.scalars(select(ContentItem).where(
            ContentItem.subject == subject, ContentItem.kind == kind,
            or_(ContentItem.source_key.in_(source_keys), (
                ContentItem.source_key.is_(None) & or_(ContentItem.stem[field].as_string().in_(identities), ContentItem.id.in_(legacy_ids))
            )),
        ))).all()
        by_key = {row.source_key: row for row in rows if row.source_key is not None}
        by_export_key = {export_source_key(row): row for row in rows if row.source_key is None and row.id in legacy_ids}
        by_identity = defaultdict(list)
        for row in rows:
            if row.source_key is None and (value := _stem_value(row.stem, field)):
                by_identity[value].append(row)

        seen_keys, seen_rows = set(), set()
        for index, item in entries:
            key = item.source_key
            identity = _stem_value(item.stem, field)
            row = by_key.get(key) or by_export_key.get(key)
            if row is None:
                matches = {match.id: match for name in {identity, key} for match in by_identity[name]}
                if len(matches) > 1:
                    errors.append({"index": index, "code": "ambiguous_legacy_match"})
                    continue
                row = next(iter(matches.values()), None)
            if key in seen_keys or (row and row.id in seen_rows):
                errors.append({"index": index, "code": "duplicate_import_item"})
                continue
            seen_keys.add(key)
            if row:
                seen_rows.add(row.id)
            values = item.model_dump(exclude_unset=row is not None, exclude=_EXPORT_METADATA)
            if row:
                values = field_diff(row, values)
            else:
                values.update(source_type="bank", created_by=actor_id)
            (changes if values else unchanged).append(LibraryChange(row, values, index))
    return changes, unchanged, errors


def _normalized_text(value) -> str:
    return re.sub(r"[\W_]+", "", normalize("NFKC", value)) if isinstance(value, str) else ""


def _piece_title(stem) -> str:
    return normalize("NFKC", _stem_value(stem, "title")).strip("《》")


def _answer_text(row: ContentItem) -> str:
    return _normalized_text(row.answer.get("text")) if isinstance(row.answer, dict) else ""


def _context_error(row: ContentItem, sources: list[str]) -> str | None:
    title = _piece_title(row.stem)
    prompt = normalize("NFKC", _stem_value(row.stem, "hint"))
    core_title = title.split("·", 1)[0]
    short_title = re.sub(r"\([^)]*\)", "", core_title).strip()
    if not title or "________" not in prompt or not any(name and name in prompt for name in (core_title, short_title)):
        return "invalid_context_prompt"
    answer = _answer_text(row)
    if len(sources) != 1 or not answer or answer not in sources[0]:
        return "context_answer_mismatch"
    return None


async def integrity_errors(db: AsyncSession, changes: list[LibraryChange]) -> list[dict]:
    affected_titles = defaultdict(set)
    checked_contexts = []
    replaced = set()
    candidates = []
    errors = []

    def add_error(change: LibraryChange, code: str, row: ContentItem | None = None) -> None:
        entry = {"code": code}
        if change.index is not None:
            entry["index"] = change.index
        if row is not None and row.id is not None:
            entry["itemId"] = row.id
        errors.append(entry)

    for change in changes:
        row = change.candidate()
        if row.kind not in _RELATED_KINDS:
            continue
        if row.id is not None:
            replaced.add(row.id)
        candidates.append((row, change))
        if row.kind == "context":
            checked_contexts.append((row, [change]))
        elif change.existing is None or {"stem", "answer"}.intersection(change.values):
            title = _piece_title(row.stem)
            if not title or not _answer_text(row):
                add_error(change, "invalid_dictation_source", row)
            else:
                affected_titles[row.subject, title].add(len(candidates) - 1)
            if change.existing:
                affected_titles[row.subject, _piece_title(change.existing.stem)].add(len(candidates) - 1)

    subjects = {row.subject for row, _ in checked_contexts} | {subject for subject, _ in affected_titles}
    if not subjects:
        return errors
    existing = (await db.scalars(select(ContentItem).where(
        ContentItem.subject.in_(subjects), ContentItem.kind.in_(_RELATED_KINDS),
    ).order_by(ContentItem.id))).all()
    sources = defaultdict(list)
    for row in [*(row for row in existing if row.id not in replaced), *(row for row, _ in candidates)]:
        key = (row.subject, _piece_title(row.stem))
        if row.kind == "dictation":
            sources[key].append(_answer_text(row))
    for row in existing:
        key = (row.subject, _piece_title(row.stem))
        if row.kind == "context" and row.id not in replaced and key in affected_titles:
            checked_contexts.append((row, [candidates[i][1] for i in sorted(affected_titles[key])]))
    for row, related_changes in checked_contexts:
        if code := _context_error(row, sources[row.subject, _piece_title(row.stem)]):
            for change in related_changes:
                add_error(change, code, row)
    return errors
