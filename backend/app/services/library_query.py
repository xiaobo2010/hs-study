from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    LargeBinary,
    String,
    and_,
    case,
    cast,
    func,
    literal,
    or_,
    select,
    true,
    union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.coach import CoachMessage, CoachSession
from app.models.library import LibraryResource
from app.models.memory import MemoryItem
from app.models.note import MathNote
from app.models.writing import WritingMaterial, WritingVersion, WritingWork

RESOURCE_KINDS = (
    "courseware",
    "function_plot",
    "calculation",
    "web_capture",
    "math_bank_draft",
)
ALL_RESOURCE_KINDS = RESOURCE_KINDS + ("writing_practice",)
PREVIEW_CHARS = 180
COLUMNS = (
    "sort_ts",
    "kind",
    "id_text",
    "row_id",
    "title",
    "summary",
    "status",
    "size_bytes",
    "created_at",
    "updated_at",
    "purpose",
)


def _dialect(db: AsyncSession) -> str:
    return db.get_bind().dialect.name


def _text_length(column: object, dialect: str) -> object:
    if dialect == "postgresql":
        return func.octet_length(column)
    return func.length(func.cast(column, LargeBinary))


def _preview(column: object) -> object:
    return func.substr(column, 1, PREVIEW_CHARS)


def _json_text(column: object, key: str, dialect: str) -> object:
    if dialect == "postgresql":
        return column.op("->>")(key)
    return func.json_extract(column, f"$.{key}")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _needle_clause(needle: str | None, kind: str, title: object, summary: object | None):
    if needle is None:
        return None
    if needle in kind.casefold():
        return true()
    pattern = "%" + _escape_like(needle) + "%"
    clauses = [func.lower(title).like(pattern, escape="\\")]
    if summary is not None:
        clauses.append(func.lower(summary).like(pattern, escape="\\"))
    return or_(*clauses)


def _sort_value(dialect: str, sort_ts: object):
    if dialect != "sqlite":
        return sort_ts
    raw = cast(sort_ts, String)
    return case(
        (raw.like("%.%"), raw),
        else_=raw + literal(".000000"),
    )


def _cursor_bound(dialect: str, cursor: tuple[float, str, str]):
    moment = datetime.fromtimestamp(cursor[0], tz=timezone.utc)
    if dialect == "sqlite":
        return moment.strftime("%Y-%m-%d %H:%M:%S.%f")
    return moment


def _cursor_clause(
    dialect: str,
    sort_value: object,
    kind: str,
    id_text: object,
    cursor: tuple[float, str, str] | None,
):
    if cursor is None:
        return None
    bound = _cursor_bound(dialect, cursor)
    if kind < cursor[1]:
        return sort_value <= bound
    if kind > cursor[1]:
        return sort_value < bound
    return or_(sort_value < bound, and_(sort_value == bound, id_text < cursor[2]))


def _projection(
    kind: str,
    sort_ts: object,
    id_text: object,
    row_id: object,
    title: object,
    summary: object,
    status: object,
    size_bytes: object,
    created_at: object,
    updated_at: object,
    purpose: object,
):
    return (
        sort_ts.label("sort_ts"),
        literal(kind).label("kind"),
        id_text.label("id_text"),
        row_id.label("row_id"),
        title.label("title"),
        summary.label("summary"),
        status.label("status"),
        size_bytes.label("size_bytes"),
        created_at.label("created_at"),
        updated_at.label("updated_at"),
        purpose.label("purpose"),
    )


def _bounded(stmt):
    sub = stmt.subquery()
    return select(*[sub.c[name] for name in COLUMNS])


def _branch(
    kind: str,
    where,
    sort_ts: object,
    id_text: object,
    row_id: object,
    title: object,
    summary: object,
    status: object,
    size_bytes: object,
    created_at: object,
    updated_at: object,
    purpose: object,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    conditions = [where]
    search = _needle_clause(needle, kind, title, summary)
    if search is not None:
        conditions.append(search)
    sort_value = _sort_value(dialect, sort_ts)
    cursor_clause = _cursor_clause(dialect, sort_value, kind, id_text, cursor)
    if cursor_clause is not None:
        conditions.append(cursor_clause)
    stmt = (
        select(
            *_projection(
                kind,
                sort_value,
                id_text,
                row_id,
                title,
                summary,
                status,
                size_bytes,
                created_at,
                updated_at,
                purpose,
            )
        )
        .where(*conditions)
        .order_by(sort_value.desc(), id_text.desc())
        .limit(limit)
    )
    return _bounded(stmt)


def _resource_branch(
    kind: str,
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = func.coalesce(LibraryResource.updated_at, LibraryResource.created_at)
    id_text = cast(LibraryResource.id, String)
    purpose = (
        _json_text(LibraryResource.payload, "kind", dialect)
        if kind == "writing_practice"
        else cast(literal(None), String)
    )
    return _branch(
        kind,
        and_(
            LibraryResource.user_id == user_id,
            LibraryResource.kind == kind,
        ),
        sort_ts,
        id_text,
        LibraryResource.id,
        LibraryResource.title,
        _preview(LibraryResource.summary),
        LibraryResource.status,
        LibraryResource.size_bytes,
        LibraryResource.created_at,
        sort_ts,
        purpose,
        needle,
        cursor,
        dialect,
        limit,
    )


def _asset_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = Asset.created_at
    id_text = cast(Asset.id, String)
    title = func.coalesce(Asset.original_name, literal("图片 ") + id_text)
    summary = (
        Asset.mime
        + literal(" · ")
        + cast(Asset.size_bytes, String)
        + literal(" 字节")
    )
    return _branch(
        "asset",
        Asset.user_id == user_id,
        sort_ts,
        id_text,
        Asset.id,
        title,
        summary,
        Asset.ocr_status,
        Asset.size_bytes,
        Asset.created_at,
        Asset.created_at,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


def _material_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = WritingMaterial.created_at
    id_text = cast(WritingMaterial.id, String)
    return _branch(
        "writing_material",
        and_(WritingMaterial.user_id == user_id, WritingMaterial.uncollected_at.is_(None)),
        sort_ts,
        id_text,
        WritingMaterial.id,
        WritingMaterial.title,
        _preview(WritingMaterial.content),
        WritingMaterial.verification,
        _text_length(WritingMaterial.content, dialect),
        WritingMaterial.created_at,
        WritingMaterial.created_at,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


def _work_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = WritingWork.created_at
    id_text = cast(WritingWork.id, String)
    size_bytes = (
        select(func.coalesce(func.sum(_text_length(WritingVersion.text, dialect)), 0))
        .where(WritingVersion.work_id == WritingWork.id)
        .correlate(WritingWork)
        .scalar_subquery()
    )
    summary = WritingWork.subject + literal(" · ") + WritingWork.work_type
    return _branch(
        "writing_work",
        WritingWork.user_id == user_id,
        sort_ts,
        id_text,
        WritingWork.id,
        WritingWork.title,
        summary,
        literal("ready"),
        size_bytes,
        WritingWork.created_at,
        WritingWork.created_at,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


def _note_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = func.coalesce(MathNote.updated_at, MathNote.created_at)
    id_text = cast(MathNote.id, String)
    return _branch(
        "math_note",
        MathNote.user_id == user_id,
        sort_ts,
        id_text,
        MathNote.id,
        MathNote.title,
        _preview(MathNote.content),
        literal("saved"),
        _text_length(MathNote.content, dialect),
        MathNote.created_at,
        sort_ts,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


def _memory_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = func.coalesce(MemoryItem.updated_at, MemoryItem.created_at)
    id_text = cast(MemoryItem.id, String)
    return _branch(
        "memory",
        MemoryItem.user_id == user_id,
        sort_ts,
        id_text,
        MemoryItem.id,
        MemoryItem.title,
        _preview(MemoryItem.content),
        MemoryItem.status,
        _text_length(MemoryItem.content, dialect),
        MemoryItem.created_at,
        sort_ts,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


def _coach_branch(
    user_id: int,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    dialect: str,
    limit: int,
):
    sort_ts = func.coalesce(CoachSession.updated_at, CoachSession.created_at)
    id_text = cast(CoachSession.id, String)
    size_bytes = (
        select(func.coalesce(func.sum(_text_length(CoachMessage.content, dialect)), 0))
        .where(
            CoachMessage.session_id == CoachSession.id,
            CoachMessage.user_id == user_id,
        )
        .correlate(CoachSession)
        .scalar_subquery()
    )
    return _branch(
        "coach_session",
        CoachSession.user_id == user_id,
        sort_ts,
        id_text,
        CoachSession.id,
        CoachSession.title,
        cast(literal(None), String),
        literal("active"),
        size_bytes,
        CoachSession.created_at,
        sort_ts,
        cast(literal(None), String),
        needle,
        cursor,
        dialect,
        limit,
    )


async def list_entries(
    db: AsyncSession,
    user_id: int,
    kind: str | None,
    needle: str | None,
    cursor: tuple[float, str, str] | None,
    limit: int,
) -> list[dict[str, Any]]:
    dialect = _dialect(db)
    fetch = limit + 1
    branches = []
    if kind is None or kind in RESOURCE_KINDS or kind == "writing_practice":
        for resource_kind in (ALL_RESOURCE_KINDS if kind is None else (kind,)):
            branches.append(
                _resource_branch(resource_kind, user_id, needle, cursor, dialect, fetch)
            )
    if kind is None or kind == "asset":
        branches.append(_asset_branch(user_id, needle, cursor, dialect, fetch))
    if kind is None or kind == "writing_material":
        branches.append(_material_branch(user_id, needle, cursor, dialect, fetch))
    if kind is None or kind == "writing_work":
        branches.append(_work_branch(user_id, needle, cursor, dialect, fetch))
    if kind is None or kind == "math_note":
        branches.append(_note_branch(user_id, needle, cursor, dialect, fetch))
    if kind is None or kind == "memory":
        branches.append(_memory_branch(user_id, needle, cursor, dialect, fetch))
    if kind is None or kind == "coach_session":
        branches.append(_coach_branch(user_id, needle, cursor, dialect, fetch))
    if not branches:
        return []
    combined = union_all(*branches).subquery()
    stmt = (
        select(*[combined.c[name] for name in COLUMNS])
        .order_by(
            combined.c.sort_ts.desc(),
            combined.c.kind.desc(),
            combined.c.id_text.desc(),
        )
        .limit(fetch)
    )
    rows = (await db.execute(stmt)).all()
    return [{name: getattr(row, name) for name in COLUMNS} for row in rows]
